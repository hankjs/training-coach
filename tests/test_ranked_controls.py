"""Offline controls derivation fixtures. No native-ID or damage promotion."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from tools.archive_io import digest
from tools.ranked_controls import (ArchiveEvidence, classify_event, classic_matches, index_evidence, load_catalog,
                                   materialize, modern_paths, normalize_classic)
from tools.normal_control_evidence import trace
from tools.ranked_store import RankedStore
from tools.ranked_tracks import materialize as materialize_tracks
from tests.test_ranked_store import match, player, report, URL


def catalog_row(classic, modern=None, support='classic_modern'):
    return {'classic': classic, 'modern': modern, 'support': support}


def command_catalog():
    # IDs deliberately differ from SFStats IDs. Names are the source join key.
    return {'schema': 'footwork-coach.command-candidates.v1', 'characters': {
        '99': {'name': 'Ingrid', 'actions': {
            '904': catalog_row('236+LP', 'SP'), '906': catalog_row('236+HP', '4 + SP'),
            '986': catalog_row('214+MP+HP', '2 + SP'),
            '612': catalog_row('LK'), '613': catalog_row('HK', support='classic_only'),
            '614': catalog_row('2+LP', '2 + 弱', 'modern_only'),
            '1003': catalog_row('214+PP', '2 + AUTO + SP'),
        }},
        '88': {'name': 'Ken', 'actions': {'600': catalog_row('LP', '弱')}},
        '77': {'name': 'Yasmine', 'actions': {'600': catalog_row('LP', '弱')}},
    }}


def event(action=904, label='236LP', *, side=1, related=None, confidence='high', mechanic='special'):
    return {'actionId': action, 'actionIds': [action] if related is None else related,
            'label': label, 'labelConfidence': confidence, 'confidence': 'medium',
            'player': side, 'round': 0, 'frame': 7, 'endFrame': 12, 'seconds': .15,
            'id': f'event-{side}-{action}', 'mechanic': mechanic}


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.catalog, _ = load_catalog(command_catalog())

    def classify(self, source, mode='classic', evidence=None):
        return classify_event(source, 'ingrid', mode, self.catalog, evidence or {})

    def test_normalization_preserves_motion_strength_charge_and_followup(self):
        cases = {'5MK': 'MK', 'MK': 'MK', '2MK': '2+MK', '236LP': '236+LP',
                 'j.236LP': 'j.236+LP', '>j.2MK': '>j.2+MK', '[4]6HP': '[4]6+HP',
                 '214+HP+MP': '214+MP+HP', '>8': '>8', '4Throw': '4+THROW'}
        for value, expected in cases.items():
            self.assertEqual(normalize_classic(value), expected)
        self.assertIsNone(normalize_classic('unsupported nonsense'))
        self.assertTrue(classic_matches('214+MP+HP', '214+PP'))
        self.assertFalse(classic_matches('214+PP', '214+MP+HP'))
        self.assertFalse(classic_matches('214+MP', '236+MP'))
        self.assertEqual(modern_paths('空中 AUTO + 弱 或 4 + SP + 强'), ('j.AUTO+L', '4+SP+H'))

    def test_id_and_high_source_label_must_agree(self):
        row = self.classify(event(904, '236LP', related=[904, 900]))
        self.assertEqual(row['classification'], 'dual_mode_candidate')
        self.assertEqual(row['catalog_character_id'], '99')
        self.assertIn('related_action_id_unmapped', row['caveats'])
        self.assertIn('simplified_input_strength_and_scaling_unverified', row['caveats'])
        self.assertEqual(self.classify(event(904, '236HP'))['classification'], 'pending')
        self.assertEqual(self.classify(event(904, '236LP', confidence='low'))['classification'], 'pending')
        self.assertEqual(self.classify(event(999, '236LP'))['classification'], 'pending')
        self.assertEqual(self.classify(event(904, '236LP', related=[904, 906]))['classification'], 'pending')
        self.assertEqual(self.classify(event(904, '236LP', related=[]))['classification'], 'pending')

    def test_missing_path_classic_only_modern_only_and_state(self):
        self.assertEqual(self.classify(event(612, '5LK'))['reason'], 'catalog_lists_both_modes_but_modern_input_path_missing')
        self.assertEqual(self.classify(event(613, '5HK'))['classification'], 'classic_only_candidate')
        self.assertEqual(self.classify(event(613, '5HK'), 'modern')['classification'], 'pending')
        self.assertEqual(self.classify(event(614, '2LP'), 'modern')['classification'], 'modern_only_candidate')
        self.assertEqual(self.classify(event(614, '2LP'))['classification'], 'pending')
        state = self.classify(event(10, None, mechanic='hitstun'))
        self.assertEqual(state['classification'], 'shared_state_observation')
        self.assertEqual(state['modern_candidates'], [])

    def test_conditions_need_verified_evidence_and_exact_label(self):
        positive = {'character': 'ingrid', 'classic': 'LK', 'action_id': 612, 'modern': 'H'}
        unverified = index_evidence([positive])
        self.assertEqual(self.classify(event(612, '5LK'), evidence=unverified)['classification'], 'pending')
        verified = index_evidence([positive], verifier=lambda _: True)
        self.assertEqual(self.classify(event(612, '5LK'), evidence=verified)['classification'], 'dual_mode_candidate')
        clipped = {**positive, 'observations': [{'complete': False}]}
        verified = index_evidence([clipped, clipped], verifier=lambda _: True)
        result = self.classify(event(612, '5LK'), evidence=verified)
        self.assertIn('measured_actor_segment_incomplete', result['caveats'])
        self.assertEqual(len(result['condition_evidence']), 1)
        self.assertEqual(self.classify(event(612, '5HK'), evidence=verified)['classification'], 'pending')
        # An independent observed route can fill an explicitly classic-only catalog entry.
        alternative = {'character': 'ingrid', 'classic': 'HK', 'action_id': 613, 'modern': 'H'}
        verified = index_evidence([alternative], verifier=lambda _: True)
        self.assertEqual(self.classify(event(613, '5HK'), evidence=verified)['classification'], 'dual_mode_candidate')
        conflict = {'character': 'ingrid', 'classic': '214+MP+HP', 'action_id': 986,
                    'modern': None, 'evidence_kind': 'observed_conflict', 'observed_action_ids': [1003]}
        verified = index_evidence([conflict], verifier=lambda _: True)
        result = self.classify(event(986, '214MP+HP'), evidence=verified)
        self.assertEqual(result['reason'], 'measured_classic_command_action_id_conflict')
        self.assertEqual(result['classification'], 'pending')
        self.assertEqual(result['modern_candidates'], [])
        self.assertEqual(self.classify(event(986, '214MP+HP'), evidence=index_evidence([conflict]))['reason'],
                         'unverified_condition_conflict_requires_review')


class ArchiveEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'raw').mkdir()
        catalog, _ = load_catalog(command_catalog())
        self.verifier = ArchiveEvidence(self.root, catalog)
        self.verifier.build = 'B'

    def native_measure(self, origin, *, bad_walk=False, complete=True, kind='measure'):
        start = 5
        mask = 256
        action = 612
        boxes = dict(complete=True, errors=0, source='collision_infos', hurt=[],
                     strike=[dict(left=0, right=1, bottom=0, top=1, type_flag=0)])
        data = {'trial': {'walk': 1, 'wait': 3, 'mask': mask}, 'frames': []}
        for i in range(35):
            attack = i >= start and (i < 15 or not complete)
            key = mask if start <= i < start+2 else 4 if i == 1 and not bad_walk else 0
            actor = dict(character=32, style='modern', action_id=action if attack else 11,
                         action_frame=i-start if attack else 0, state_name='ATCK' if attack else 'FOOTWORK',
                         input_relative=key, input_absolute=8 if key == 4 else key,
                         x=0, y=0, hp=1000, drive=60000, super=0, hitstop=0, hitstun=0, blockstun=0,
                         facing_right=True, boxes=boxes)
            target = dict(actor, character=10, style='classic', facing_right=False, x=2,
                          input_relative=0, input_absolute=0, state_name='FOOTWORK', action_id=11)
            data['frames'].append(dict(players=[actor, target], source_frame=100+i, frame=10+i,
                                       build_label='B', battle_instance=origin, segment_key='segment', round=1,
                                       paused=i == 0, recording_playing=False, objects={'known': True, 'count': 0},
                                       context=dict(mode=2, training_verified=True, network_checked=True,
                                                    network_battle=False)))
        payload = json.dumps(data).encode()
        sha = digest(payload)
        filename = origin + '.json'
        (self.root / 'raw' / filename).write_bytes(payload)
        self.verifier.files[sha] = (filename, kind)
        return trace(data, 1, start, action, mask, 'H', sha)

    def observation(self, traces, complete=True):
        return {'style': 'modern', 'command': 'H', 'slot': 1, 'actions': [612],
                'complete': complete, 'sources': [t['sha'] for t in traces], 'traces': traces}

    def test_rechecks_raw_input_plan_and_clipped_segment(self):
        one = self.native_measure('good1')
        two = self.native_measure('good2')
        invalid = self.native_measure('bad-walk', bad_walk=True)
        wrong_kind = self.native_measure('wrong-kind', kind='block')
        clipped = self.native_measure('clipped', complete=False)
        self.assertTrue(self.verifier.normal_observation(self.observation([one, two]), 32, 612))
        self.assertFalse(self.verifier.normal_observation(self.observation([one, invalid]), 32, 612))
        self.assertFalse(self.verifier.normal_observation(self.observation([one, wrong_kind]), 32, 612))
        self.assertFalse(self.verifier.normal_observation(self.observation([one, clipped]), 32, 612))
        self.assertTrue(self.verifier.normal_observation(self.observation([one, clipped], complete=False), 32, 612))


class MaterializeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'ranked.sqlite3'
        self.output = self.root / 'controls.sqlite3'
        self.store = RankedStore(self.source)
        self.addCleanup(self.store.close)

    def add(self, replay, first, second, events):
        page = self.root / (replay + '-page.json')
        raw = self.root / (replay + '-report.json')
        page.write_text(json.dumps(match(replay, first, second)))
        value = report(replay, (first['characterId'], second['characterId']))
        value['actions']['controls'] = {'1': 'classic', '2': 'modern'}
        value['actions']['events'] = events
        raw.write_text(json.dumps(value))
        self.store.ingest_page(page, URL)
        self.store.ingest_report(raw, URL)

    def test_shared_track_both_purchased_sides_and_unpurchased_filter(self):
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10),
                 [event(), event(600, '5LP', side=2), event(904, '236LP')])
        self.add('SECOND', player('1000000001', 32, 1), player('1000000003', 33),
                 [event(), event(600, '5LP', side=2)])
        materialize_tracks(self.store, ['ingrid', 'ken'])
        before = digest(self.source.read_bytes())
        result = materialize(self.source, self.output, catalog=command_catalog(), characters=['ingrid', 'ken'])
        self.assertEqual(digest(self.source.read_bytes()), before)
        self.assertEqual(result['unique_tracks'], 2)
        self.assertEqual(result['source_sides'], 3)
        self.assertEqual(result['source_events'], 4)
        self.assertEqual(result['source_events_by_cohort'], {'qualified': 3, 'unqualified': 1})
        with closing(sqlite3.connect(self.output)) as db:
            rows = db.execute('''SELECT replay_id,source_event_index,side,character,source_mode,qualified,
                cohort_side_verified,eligible_fighter_ids_json,source_action_id,source_round,source_frame,
                source_clock_domain,native_action_verified,damage_transfer_allowed,frame_transfer_allowed,
                auto_execution_allowed FROM ranked_control_events ORDER BY replay_id, source_event_index''').fetchall()
            self.assertEqual(rows[0][:11], ('FIRST', 0, 1, 'ingrid', 'classic', 1, 1, '["1000000001"]', 904, 0, 7))
            self.assertEqual(rows[1][:11], ('FIRST', 1, 2, 'ken', 'modern', 0, 0, '[]', 600, 0, 7))
            self.assertEqual(rows[0][11:], ('source_round_frame_unverified', 0, 0, 0, 0))
            self.assertEqual(db.execute('SELECT count(*) FROM control_mappings').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT count(*) FROM control_events').fetchone()[0], 4)
        # Rebuild in place rather than append repeated events.
        self.assertEqual(materialize(self.source, self.output, catalog=command_catalog(),
                                     characters=['ingrid', 'ken'])['source_events'], 4)

    def test_unknown_mirror_slot_never_credits_either_side(self):
        self.add('MIRROR', player('1000000001', 32, 1), player('1000000002', 32),
                 [event(), event(side=2)])
        materialize_tracks(self.store, ['ingrid'])
        result = materialize(self.source, self.output, catalog=command_catalog(), characters=[32])
        self.assertEqual(result['source_events_by_cohort'], {'unknown_side': 2})
        with closing(sqlite3.connect(self.output)) as db:
            self.assertEqual(db.execute('''SELECT side,qualified,cohort_side_verified,eligible_fighter_ids_json
                FROM ranked_control_events ORDER BY side''').fetchall(),
                             [(1, None, 0, '["1000000001"]'), (2, None, 0, '["1000000001"]')])

    def test_evidence_storage_and_unverified_map_cannot_bypass(self):
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10),
                 [event(612, '5LK')])
        materialize_tracks(self.store, ['ingrid'])
        evidence = {'character': 'ingrid', 'classic': 'LK', 'action_id': 612, 'modern': 'H',
                    'condition_source_verified': True}
        # User-provided flags do not grant verification. Only the explicit test
        # verifier or archived native recheck can promote the route.
        result = materialize(self.source, self.output, catalog=command_catalog(),
                             condition_evidence={('ingrid', 'LK', 612): [evidence]}, characters=[32])
        self.assertEqual(result['classifications'], {'pending': 1})
        self.assertEqual(result['verified_condition_evidence'], 0)
        result = materialize(self.source, self.output, catalog=command_catalog(),
                             condition_evidence=[evidence], characters=[32], evidence_verifier=lambda _: True)
        self.assertEqual(result['classifications'], {'dual_mode_candidate': 1})
        self.assertEqual(result['verified_condition_evidence'], 1)
        with closing(sqlite3.connect(self.output)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM mapping_evidence').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT source_verified FROM condition_evidence').fetchone()[0], 1)

    def test_invalid_track_keeps_existing_derived_db_intact(self):
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10), [event()])
        materialize_tracks(self.store, ['ingrid'])
        materialize(self.source, self.output, catalog=command_catalog(), characters=[32])
        initial = self.output.read_bytes()
        with self.store.db:
            self.store.db.execute("UPDATE ranked_tracks SET observations_zlib=x'00'")
        with self.assertRaisesRegex(ValueError, 'Invalid ranked track payload hash'):
            materialize(self.source, self.output, catalog=command_catalog(), characters=[32])
        self.assertEqual(self.output.read_bytes(), initial)
        with self.assertRaises(ValueError):
            materialize(self.source, self.source, catalog=command_catalog())

    def test_cli_evidence_json_and_output(self):
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10), [event(612, '5LK')])
        materialize_tracks(self.store, ['ingrid'])
        catalog = self.root / 'commands.json'
        catalog.write_text(json.dumps(command_catalog()))
        evidence = self.root / 'evidence.json'
        evidence.write_text(json.dumps([{'character': 'ingrid', 'classic': 'LK', 'action_id': 612, 'modern': 'H'}]))
        run = subprocess.run([sys.executable, '-m', 'tools.ranked_controls', str(self.root), '--catalog', str(catalog),
                              '--evidence', str(evidence), '--evidence', str(evidence), '--output', str(self.output)],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout)['source_events'], 1)
        self.assertEqual(json.loads(run.stdout)['verified_condition_evidence'], 0)
        self.assertEqual(json.loads(run.stdout)['used_condition_evidence'], 1)
        self.assertTrue(self.output.is_file())


if __name__ == '__main__':
    unittest.main()
