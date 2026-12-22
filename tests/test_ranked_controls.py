"""Offline controls derivation fixtures. No native-ID or damage promotion."""
import json
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import ranked_controls
from tools.archive_io import digest
from tools.ranked_controls import (ArchiveEvidence, classify_event, classic_matches, index_evidence, load_catalog,
                                   load_move_reference,
                                   materialize, modern_paths, normalize_classic)
from tools.normal_control_evidence import pair, trace
from tools.motion_index import normal_blocks, schedule
from tools.ranked_store import RankedStore
from tools.ranked_tracks import materialize as materialize_tracks
from tests.test_ranked_store import match, player, report, URL
from tests.test_special_trials import trial as special_trial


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


def fat_row(classic, modern, mechanic='normal', character='Ingrid', key='Standing kick', group='normal'):
    return {'character': character, 'group': group, 'key': key, 'name': key,
            'raw': {'numCmd': classic, 'ezCmd': modern, 'moveType': mechanic},
            'status': 'reference_only', 'runtime_action_id': None, 'game_build_verified': False}


def fat_document(*rows):
    return {'schema': 1, 'source': {'repository': 'https://github.com/D4RKONION/FAT',
                                   'commit': 'a'*40, 'not_verified_against_installed_game': True},
            'moves': list(rows)}


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.catalog, _ = load_catalog(command_catalog())

    def classify(self, source, mode='classic', evidence=None, references=None):
        return classify_event(source, 'ingrid', mode, self.catalog, evidence or {}, references)

    def test_normalization_preserves_motion_strength_charge_and_followup(self):
        cases = {'5MK': 'MK', 'MK': 'MK', '2MK': '2+MK', '236LP': '236+LP',
                 'j.236LP': 'j.236+LP', '>j.2MK': '>j.2+MK', '[4]6HP': '[4]6+HP',
                 '214+HP+MP': '214+MP+HP', '>8': '>8', '4Throw': '4+THROW'}
        for value, expected in cases.items():
            self.assertEqual(normalize_classic(value), expected)
        self.assertEqual(normalize_classic('4KKK'), '4+LK+MK+HK')
        self.assertEqual(normalize_classic('>j.2PPP'), '>j.2+LP+MP+HP')
        self.assertEqual(normalize_classic('22KK'), '22+KK')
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

    def test_reference_fallback_requires_exact_base_command_and_unique_path(self):
        data = fat_document(fat_row('5LK', 'M'), fat_row('5HK', 'H'), fat_row('236LP', 'qcf+L', 'special'),
                            fat_row('2LP', 'd+L'), fat_row('5LP', 'Auto L'), fat_row('2MK', 'd+L (chain)'),
                            fat_row('8HK', 'u+H'), fat_row('214LP', 'SP / qcb+L', 'special'),
                            fat_row('214MP', 'qcb+L', 'special'), fat_row('214HP', 'qcb+H', 'special', key='Stock (2)'),
                            fat_row('2HP', 'd+H'), fat_row('2HP', 'd+H', key='Duplicate'),
                            fat_row('3MK', 'df+M', group='Super Install'))
        references, sha = load_move_reference(data)
        self.assertEqual(set(references), {('ingrid', 'LK'), ('ingrid', 'HK'), ('ingrid', '236+LP'), ('ingrid', '2+LP')})
        source = event(612, '5LK', mechanic='normal')
        result = self.classify(source, references=references)
        self.assertEqual(result['classification'], 'dual_mode_candidate')
        self.assertEqual(result['reason'], 'fat_reference_exact_command_candidate')
        self.assertEqual(result['modern_candidates'], ['M'])
        self.assertEqual(result['reference_candidate']['source_sha256'], sha)
        self.assertEqual(result['reference_candidate']['ezCmd'], 'M')
        self.assertIn('fat_reference_only_current_build_and_action_unverified', result['caveats'])
        self.assertEqual(self.classify(event(613, '5HK', mechanic='normal'), references=references)['classification'],
                         'classic_only_candidate')
        self.assertEqual(self.classify(event(614, '2LP', mechanic='normal'), mode='modern', references=references)['classification'],
                         'modern_only_candidate')
        self.assertEqual(self.classify(event(904, '236LP'), references=references)['modern_candidates'], ['SP'])
        self.assertEqual(self.classify(event(612, '5LK', mechanic='normal', confidence='low'), references=references)['classification'],
                         'pending')
        self.assertEqual(self.classify(event(612, '5LK', mechanic='special'), references=references)['classification'], 'pending')
        self.assertEqual(self.classify(event(612, '5HK', mechanic='normal'), references=references)['classification'], 'pending')
        other, _ = load_move_reference(fat_document(fat_row('5LK', 'M', character='Ken')))
        self.assertEqual(self.classify(source, references=other)['classification'], 'pending')
        evidence = {'character': 'ingrid', 'classic': 'LK', 'action_id': 612, 'modern': 'H'}
        self.assertEqual(self.classify(source, references=references,
                                      evidence=index_evidence([evidence], verifier=lambda _: True))['modern_candidates'], ['H'])
        self.assertEqual(self.classify(source, references=references,
                                      evidence=index_evidence([evidence]))['classification'], 'pending')
        self.catalog['ingrid'][1]['612']['modern'] = 'unrecognized input'
        self.assertEqual(self.classify(source, references=references)['classification'], 'pending')

    def test_reference_reverse_conflict_and_conditional_action_ids(self):
        conditional = fat_row('236LK', 'qcf+L', 'special')
        conditional['raw']['extraInfo'] = ['Cannot be used while SA2 is active on screen']
        refs, _ = load_move_reference(fat_document(fat_row('2HP', 'd+H'), fat_row('2HK', 'd+H'),
                                                   fat_row('5LK', 'L'), conditional))
        self.assertEqual(set(refs), {('ingrid', 'LK')})
        refs, _ = load_move_reference(fat_document(fat_row('2HP', 'd+H'), fat_row('2HK', 'd+H / Auto H')))
        self.assertEqual(refs, {})
        refs, _ = load_move_reference(fat_document(fat_row('236MK', 'qcf+M', 'special'),
                                                   fat_row('236HK', 'qcf+M', 'special')))
        self.assertEqual(refs, {})
        refs, _ = load_move_reference(fat_document(fat_row('5LK', 'L')))
        self.catalog['ingrid'][1].update({'615': catalog_row('LK'), '900': catalog_row('LK')})
        result = self.classify(event(612, '5LK', mechanic='normal', related=[612, 615]), references=refs)
        self.assertIn('fat_same_classic_command_multiple_action_ids_unverified', result['caveats'])
        self.assertIn('fat_reference_preconditions_unverified', result['caveats'])
        for source in (event(900, '5LK', mechanic='normal'),
                       event(612, '5LK', mechanic='normal', related=[612, 900]),
                       event(612, '5LK', mechanic='normal', related=[612, 999])):
            self.assertEqual(self.classify(source, references=refs)['classification'], 'pending')
        conflict = {'character': 'ingrid', 'classic': 'LK', 'action_id': 615, 'modern': None,
                    'evidence_kind': 'observed_conflict', 'observed_action_ids': [700]}
        self.assertEqual(self.classify(event(612, '5LK', mechanic='normal', related=[612, 615]), references=refs,
                                      evidence=index_evidence([conflict]))['classification'], 'pending')


class ArchiveEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'raw').mkdir()
        catalog, _ = load_catalog(command_catalog())
        self.verifier = ArchiveEvidence(self.root, catalog)
        self.verifier.build = 'B'

    def test_unstable_boxes_retain_both_source_hashes(self):
        from tools.control_evidence import summarize_recipe
        records = [dict(recipe='tap', sha=str(i), wait=i, body='box'+str(i),
                        actions=[945,953], clock='a') for i in (16,33)]
        self.verifier.special.update({r['sha']:r for r in records})
        row = summarize_recipe(records)
        self.assertTrue(self.verifier.special_observation(row))
        self.assertFalse(self.verifier.special_observation(dict(row, body='box16')))
        row['body_by_source']['33'] = 'box16'
        self.assertFalse(self.verifier.special_observation(row))
        del row['body_by_source']
        self.assertFalse(self.verifier.special_observation(row))

    def test_recompute_pair_claims_from_both_sets_of_sources(self):
        from tools.control_evidence import paired
        records = [dict(recipe=style, style=style, command=cmd, sha=style+str(i),
                        wait=i, actions=[904,900], body='box'+str(i), clock='a', opponent=10)
                   for i in (16,33) for style, cmd in [('classic','236+LP'), ('modern','SP')]]
        self.verifier.special.update({r['sha']:r for r in records})
        row, = paired(records, 'B')
        self.assertTrue(self.verifier(row))
        self.assertFalse(self.verifier(dict(row, same_actor_motion_and_boxes=True)))
        self.assertFalse(self.verifier(dict(row, damage_transfer_allowed=True)))
        self.assertFalse(self.verifier(dict(row, same_action_clock=False)))

    def native_measure(self, origin, *, bad_walk=False, complete=True, kind='measure',
                       duration=10, total=35, different_body=False):
        start = 5
        mask = 256
        action = 612
        boxes = dict(complete=True, errors=0, source='collision_infos', hurt=[],
                     strike=[dict(left=0, right=1, bottom=0, top=1, type_flag=0)])
        data = {'trial': {'walk': 1, 'wait': 3, 'mask': mask}, 'frames': []}
        for i in range(total):
            attack = i >= start and (i < start + duration or not complete)
            key = mask if start <= i < start+2 else 4 if i == 1 and not bad_walk else 0
            actor = dict(character=32, style='modern', action_id=action if attack else 11,
                         action_frame=i-start if attack else 0, state_name='ATCK' if attack else 'FOOTWORK',
                         input_relative=key, input_absolute=8 if key == 4 else key,
                         x=0, y=0, hp=1000, drive=60000, super=0, hitstop=0, hitstun=0, blockstun=0,
                         facing_right=True, boxes=boxes)
            if different_body and i == start + 1:
                actor['boxes'] = dict(boxes, strike=[dict(left=0, right=2, bottom=0, top=1, type_flag=0)])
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

    def native_classic(self, origin, duration):
        steps = [(0, 16)] + [step for _, block in normal_blocks('stand') for step in block]
        trial = dict(kind='normals', pose='stand', wait=16, total=sum(n for _, n in steps),
                     steps=[dict(relative_mask=mask, frames=n) for mask, n in steps])
        boxes = dict(complete=True, errors=0, source='collision_infos', hurt=[],
                     strike=[dict(left=.5, right=1.5, bottom=0, top=1, type_flag=0)])
        data = dict(trial=trial, summary={'status': 'completed'}, frames=[])
        starts = {}
        for i, (label, offset, mask) in enumerate(schedule(trial)):
            attack = label in ('LP', 'LK') and offset < duration
            if attack and offset == 0:
                starts[label] = (i, mask)
            a = dict(character=32, style='modern', action_id=11, action_frame=0,
                     state_name='FOOTWORK', input_relative=0, input_absolute=0, x=-1.5,
                     y=0, hp=1000, drive=60000, super=0, hitstop=0, hitstun=0, blockstun=0,
                     facing_right=True, boxes=boxes)
            b = dict(a, style='classic', action_id=612 if attack else 11,
                     action_frame=offset if attack else 0, state_name='ATCK' if attack else 'FOOTWORK',
                     x=1.5, facing_right=False, input_relative=mask, input_absolute=mask)
            data['frames'].append(dict(players=[a, b], source_frame=100+i, frame=10+i,
                                       build_label='B', battle_instance=origin, segment_key='segment', round=1,
                                       paused=i == 0, recording_playing=False, objects={'known': True, 'count': 0},
                                       context=dict(mode=2, training_verified=True, network_checked=True,
                                                    network_battle=False)))
        payload = json.dumps(data).encode()
        sha = digest(payload)
        filename = origin + '.json'
        (self.root / 'raw' / filename).write_bytes(payload)
        self.verifier.files[sha] = (filename, 'normals')
        return [trace(data, 2, start, 612, mask, command, sha)
                for command, (start, mask) in starts.items()]

    def native_ground_special(self, origin, name, command):
        data = special_trial(name)
        action = data['trial']['target']
        boxes = dict(complete=True, errors=0, source='collision_infos', hurt=[],
                     strike=[dict(left=0, right=1, bottom=0, top=1, type_flag=0)])
        start = next(i for i, f in enumerate(data['frames'])
                     if f['players'][0]['input_relative'] >= 16)
        for i, frame in enumerate(data['frames']):
            attack = start <= i < start + 10
            a, b = frame['players']
            mask = a['input_relative']
            a.update(style='modern', action_id=action if attack else 1,
                     action_frame=i-start if attack else 0, state_name='ATCK' if attack else 'FOOTWORK',
                     input_absolute=(mask & ~12) | ((mask & 4) << 1) | ((mask & 8) >> 1),
                     y=0, hp=1000, drive=60000, super=0, hitstop=0, hitstun=0, blockstun=0,
                     facing_right=True, boxes=boxes)
            b.update(style='classic', action_frame=0, state_name='FOOTWORK', y=0, hp=1000,
                     drive=60000, super=0, hitstop=0, hitstun=0, blockstun=0,
                     facing_right=False, boxes=boxes)
            frame.update(source_frame=100+i, frame=10+i, build_label='B', battle_instance=origin,
                         segment_key='segment', round=1, recording_playing=False,
                         objects={'known': True, 'count': 0},
                         context=dict(mode=2, training_verified=True, network_checked=True,
                                      network_battle=False))
        payload = json.dumps(data).encode()
        sha = digest(payload)
        filename = origin + '.json'
        (self.root / 'raw' / filename).write_bytes(payload)
        self.verifier.files[sha] = (filename, 'special')
        return trace(data, 1, start, action, data['frames'][start]['players'][0]['input_relative'],
                     command, sha)

    def observation(self, traces, complete=True, command='H', action=612):
        return {'style': 'modern', 'command': command, 'slot': 1, 'actions': [action],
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

    def test_rechecks_5h_and_3h_ground_special_capture(self):
        for name, command, action in (('ingrid-ext-5-618', 'H', 618),
                                      ('ingrid-ext-3-643', '3+H', 643)):
            one = self.native_ground_special(name+'-one', name, command)
            two = self.native_ground_special(name+'-two', name, command)
            evidence = self.observation([one, two], command=command, action=action)
            self.assertTrue(self.verifier.normal_observation(evidence, 32, action))
            evidence['command'] = 'j.H'
            self.assertFalse(self.verifier.normal_observation(evidence, 32, action))

    def test_rechecks_unselected_prefix_root_claims_and_reuses_capture_reads(self):
        self.verifier.catalog['ingrid'] = ('32', {})
        classic, other_classic = self.native_classic('classic', duration=31)
        one = self.native_measure('good1', duration=31, total=37)
        two = self.native_measure('good2', duration=31, total=37)
        prefix = self.native_measure('changed-prefix', complete=False, different_body=True)
        row = pair('ingrid', 'B', [classic], [one, prefix, two])
        modern = row['observations'][1]
        self.assertEqual(modern['sources'], sorted([one['sha'], two['sha']]))
        self.assertTrue(row['same_action_clock'])
        self.assertFalse(row['same_actor_motion_and_boxes'])
        with patch.object(self.verifier, 'read', wraps=self.verifier.read) as read:
            self.assertTrue(self.verifier(row))
            self.assertEqual(read.call_count, 4)
            self.assertTrue(self.verifier(pair('ingrid', 'B', [other_classic], [one, prefix, two])))
            self.assertEqual(read.call_count, 4)
        for field in ('same_action_clock', 'same_actor_motion_and_boxes', 'same_opponent',
                      'damage_transfer_allowed'):
            self.assertFalse(self.verifier(dict(row, **{field: not row[field]})))
        forged = json.loads(json.dumps(row))
        forged['observations'][1]['body'] = one['body']
        self.assertFalse(self.verifier(forged))
        forged = json.loads(json.dumps(row))
        forged['observations'][1]['reviewed_traces'].pop(1)
        self.assertFalse(self.verifier(forged))
        forged = json.loads(json.dumps(row))
        forged['observations'][1]['reviewed_traces'][1]['input_mask'] = 128
        self.assertFalse(self.verifier(forged))
        legacy = json.loads(json.dumps(row))
        for observation in legacy['observations']:
            del observation['reviewed_traces']
        self.assertFalse(self.verifier(legacy))
        legacy['same_action_clock'] = False
        self.assertTrue(self.verifier(legacy))
        legacy['same_actor_motion_and_boxes'] = True
        self.assertFalse(self.verifier(legacy))
        self.verifier.normal.clear()
        (self.root / 'raw' / 'changed-prefix.json').write_text('{}')
        self.assertFalse(self.verifier(row))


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

    def test_exact_mapping_keys_reuse_across_clocks_but_keep_every_event(self):
        base = event(904, related=[904, 906])
        variants = [base, dict(base, actionId=906), dict(base, actionIds=[906, 904]),
                    dict(base, label='236+LP'), dict(base, labelConfidence='low'),
                    dict(base, confidence='high'), dict(base, mechanic='hitstun'),
                    dict(base, actionIds=[904, True]), dict(base, actionIds=[904, 1]),
                    dict(base, actionIds=[904, 1.0]), dict(base, player=2)]
        again = dict(base, id='later', frame=200, endFrame=220, seconds=3.25,
                     round=1, detail={'link': 1}, outcome='hit')
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 32), [*variants, again])
        self.add('SECOND', player('1000000003', 10, 2), player('1000000001', 32, 1),
                 [base, dict(again, player=2)])
        materialize_tracks(self.store, ['ingrid', 'ken'])
        options = dict(catalog=command_catalog(), characters=['ingrid', 'ken'], reference=None)
        with patch.object(ranked_controls, 'classify_event', wraps=classify_event) as classify:
            result = materialize(self.source, self.output, **options)
        # The second replay introduces a new character in classic mode. Its
        # modern Ingrid side has the same mapping as the first replay's P2.
        self.assertEqual(classify.call_count, len(variants)+1)
        self.assertEqual(result['source_events'], len(variants)+3)
        with closing(sqlite3.connect(self.output)) as db:
            first = db.execute('''SELECT mapping_id,source_event_id,source_frame,source_end_frame,
                source_seconds,source_round,source_detail,source_outcome FROM control_events
                WHERE replay_id='FIRST' ORDER BY source_event_index''').fetchall()
            self.assertEqual(first[0][0], first[-1][0])
            self.assertEqual(first[-1][1:], ('later', 200, 220, 3.25, 1, '{"link":1}', 'hit'))
        expected = self.output.read_bytes()
        with patch.object(ranked_controls, 'EVENT_CACHE_LIMIT', 0):
            self.assertEqual(materialize(self.source, self.output, **options), result)
        self.assertEqual(self.output.read_bytes(), expected)

    def test_lru_and_oversize_bypass_preserve_mapping_ids_and_evidence(self):
        a, b, c = event(612, '5LK'), event(613, 'HK'), event()
        oversized = event(label='长'*ranked_controls.EVENT_KEY_BYTES)
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10),
                 [a, b, a, c, a, b, oversized, oversized])
        materialize_tracks(self.store, ['ingrid'])
        evidence = dict(character='ingrid', classic='LK', action_id=612, modern='H')
        options = dict(catalog=command_catalog(), characters=[32], reference=None,
                       condition_evidence=[evidence], evidence_verifier=lambda _: True)
        with (patch.object(ranked_controls, 'EVENT_CACHE_LIMIT', 2),
              patch.object(ranked_controls, 'classify_event', wraps=classify_event) as classify):
            result = materialize(self.source, self.output, **options)
        self.assertEqual([call.args[0] for call in classify.call_args_list], [a, b, c, b, oversized, oversized])
        self.assertEqual(result['unique_mappings'], 4)
        self.assertEqual(result['verified_condition_evidence'], 1)
        before = self.output.read_bytes()
        self.assertEqual(materialize(self.source, self.output, **options), result)
        self.assertEqual(before, self.output.read_bytes())

    def test_rechecks_all_evidence_on_every_build_even_for_unused_commands(self):
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10),
                 [event(612, '5LK'), event(612, '5LK')])
        materialize_tracks(self.store, ['ingrid'])
        used = dict(character='ingrid', classic='LK', action_id=612, modern='H')
        unused = dict(character='ingrid', classic='HK', action_id=613, modern='M')
        checks = []
        for verdict in (True, False):
            def verify(row):
                checks.append(row)
                return verdict

            with patch.object(ranked_controls, 'classify_event', wraps=classify_event) as classify:
                result = materialize(self.source, self.output, catalog=command_catalog(), characters=[32],
                                     condition_evidence=[used, unused], evidence_verifier=verify, reference=None)
            self.assertEqual(classify.call_count, 1)
            self.assertEqual(result['verified_condition_evidence'], int(verdict))
            self.assertEqual(result['classifications'], {'dual_mode_candidate' if verdict else 'pending': 2})
        self.assertEqual(checks, [used, unused, used, unused])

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

    def test_reference_provenance_stored_without_native_evidence(self):
        self.add('FIRST', player('1000000001', 32, 1), player('1000000002', 10),
                 [event(612, '5LK', mechanic='normal')])
        materialize_tracks(self.store, ['ingrid'])
        data = fat_document(fat_row('5LK', 'L'))
        result = materialize(self.source, self.output, catalog=command_catalog(), characters=[32], reference=data)
        self.assertEqual(result['fat_reference_events'], 1)
        self.assertEqual(result['verified_condition_evidence'], 0)
        with closing(sqlite3.connect(self.output)) as db:
            provenance, native, damage, timing, execution = db.execute('''SELECT reference_candidate_json,
                native_action_verified,damage_transfer_allowed,frame_transfer_allowed,auto_execution_allowed
                FROM ranked_control_events''').fetchone()
            self.assertEqual(json.loads(provenance)['source_sha256'], result['fat_reference_sha256'])
            self.assertEqual((native, damage, timing, execution), (0, 0, 0, 0))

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
