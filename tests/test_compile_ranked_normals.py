import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from copy import deepcopy

from tools import compile_ranked_normals as ranked


class RankedNormals(unittest.TestCase):
    def setUp(self):
        self.tables = ({10: {16: 600, 32: 604, 256: 612, 18: 630}},
                       {10: {128: 604, 18: 630}})
        self.roster = {10: 'Ken', 32: 'Ingrid'}
        self.replays = {name: dict(replay_id=name, source_sha256=name+'-file', track_sha256=name+'-track',
                                   source_first_round_capture_frame=5,
                                   assignments=[dict(side=1, character='ken')]) for name in ('replay-a', 'replay-b')}
        self.players = {('replay-a', 1): (10, 'classic'), ('replay-b', 1): (10, 'modern')}
        self.index = 0

    def action(self, tick=20, label='5MP', action=604, replay='replay-a', own_air=False,
               foe_air=False, own_stun=None, foe_stun=None):
        self.index += 1
        return dict(replay_id=replay, source_sha256=replay+'-file', track_sha256=replay+'-track',
                    kind='action_normal', source_index=self.index, round=1, actor_side=1, anchor_capture_frame=tick,
                    source=dict(player=1, round=1, mechanic='normal', actionId=action, frame=tick-5,
                                confidence='high', labelConfidence='high', label=label,
                                detail='crouch' if label.startswith('2') else 'stand'),
                    states_at_capture_frames={
                        '1': {str(tick): dict(actions=[tick, action], airborne=[[tick-2, tick+2]] if own_air else [],
                                             stun=own_stun or [])},
                        '2': {str(tick): dict(actions=[tick-1, 5], airborne=[[tick-2, tick+2]] if foe_air else [],
                                             stun=foe_stun or [])}})

    def hit(self, tick=20, action=604, delay=0, replay='replay-a', contact_end=None):
        self.index += 1
        end = tick+3 if contact_end is None else contact_end
        return dict(replay_id=replay, source_sha256=replay+'-file', track_sha256=replay+'-track',
                    kind='scenario_hit', source_index=self.index, round=1, anchor_capture_frame=tick-delay,
                    source=dict(origin='hit', attacker=1, defender=2, round=1, frame=tick-delay, contactFrame=tick-8,
                                attackerOption=dict(option='strike', moveClass='normal', stance='stand',
                                                    button='MP', move=action, delay=delay),
                                outcome=dict(outcome='attackerHit'), pattern='unrelated'),
                    states_at_capture_frames={'2': {str(tick-8): dict(stun=[[tick-8, end, 'hit']])}})

    def compile(self, clips):
        return ranked.compile_clips(clips, self.replays, self.players, self.tables)[0]

    def test_measured_action_and_label_both_required(self):
        mask = ranked.measured_mask
        self.assertEqual(mask(self.tables, 10, 'modern', '5MP', 604), 128)
        self.assertEqual(mask(self.tables, 10, 'classic', '5MP', 604), 32)
        self.assertIsNone(mask(self.tables, 10, 'modern', '5MK', 604))
        self.assertIsNone(mask(self.tables, 10, 'modern', '5LP', 600))
        ambiguous = deepcopy(self.tables)
        ambiguous[1][10][16] = 604
        self.assertIsNone(mask(ambiguous, 10, 'modern', '5MP', 604))
        wrong_stance = ({10: {18: 604}}, {10: {128: 604}})
        self.assertIsNone(mask(wrong_stance, 10, 'modern', '2LP', 604))

    def test_counts_distinct_replays_and_modes_for_same_scene(self):
        clips = [self.action(20), self.action(30), self.action(40, replay='replay-b'),
                 self.action(50, foe_air=True), self.action(60, foe_air=True), self.action(70, own_air=True)]
        self.assertEqual(self.compile(clips), {(10, 'classic', 'ground', 32): 1,
                                              (10, 'modern', 'ground', 128): 1,
                                              (10, 'classic', 'air', 32): 1})
        self.players['replay-b', 1] = (10, 'classic')
        self.assertEqual(self.compile(clips)[10, 'classic', 'ground', 32], 2)

    def test_unknown_low_confidence_and_unmeasured_actions_are_excluded(self):
        mismatch = self.action(20, label='5MK')
        low = self.action(30)
        low['source']['labelConfidence'] = 'low'
        later = self.action(40)
        later['states_at_capture_frames']['1']['40']['actions'][0] = 39
        missing = self.action(50)
        missing['states_at_capture_frames']['2']['50'].pop('airborne')
        bad_span = self.action(60)
        bad_span['states_at_capture_frames']['2']['60']['airborne'] = [[10, 12]]
        command = self.action(70)
        command['source']['detail'] = 'command'
        unmeasured = self.action(80, replay='replay-b', label='5LP', action=600)
        blocked = self.action(90, foe_stun=[[88, 91, 'block']])
        own_stun = self.action(100, own_stun=[[98, 101, 'block']])
        self.assertEqual(self.compile([mismatch, low, later, missing, bad_span, command, unmeasured, blocked, own_stun]), {})

    def test_confirm_requires_independent_hit_option_and_same_stun_state(self):
        hit = self.hit(delay=1)
        action = self.action(foe_stun=[[12, 23, 'hit']])
        self.assertEqual(self.compile([hit, action]), {(10, 'classic', 'confirm', 32): 1})
        self.assertEqual(self.compile([action]), {})
        self.assertEqual(self.compile([self.hit(action=612), action]), {})
        self.assertEqual(self.compile([self.hit(tick=21), action]), {})
        self.assertEqual(self.compile([self.hit(contact_end=19), action]), {})
        self.assertEqual(self.compile([hit, self.action()]), {})
        self.assertEqual(self.compile([hit, self.action(foe_air=True, foe_stun=[[12, 23, 'hit']])]), {})
        hit['source']['outcome'] = dict(outcome='defenderHit')
        self.assertEqual(self.compile([hit, action]), {(10, 'classic', 'confirm', 32): 1})
        hit['source']['attackerOption']['option'] = 'delayStrike'
        self.assertEqual(self.compile([hit, action]), {})

    def test_duplicate_or_conflicting_source_bindings_fail_closed(self):
        clip = self.action()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.compile([clip, clip])
        self.assertEqual(self.compile([clip, self.action()]), {})
        wrong = deepcopy(clip)
        wrong['source_sha256'] = 'another-source'
        with self.assertRaisesRegex(ValueError, 'clip source mismatch'):
            self.compile([wrong])

    def test_snapshot_validates_hashes_assignments_and_emits_all_empty_modes(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            with closing(sqlite3.connect(root / 'controls.sqlite3')) as db, db:
                db.executescript('''CREATE TABLE control_replays(replay_id,source_sha,payload_sha);
                    CREATE TABLE control_sides(replay_id,side,character,source_character_id,source_mode,qualified,cohort_side_verified);''')
                for ident, replay in self.replays.items():
                    db.execute('INSERT INTO control_replays VALUES (?,?,?)', (ident, replay['source_sha256'], replay['track_sha256']))
                    db.execute('INSERT INTO control_sides VALUES (?,1,\'ken\',10,?,1,1)', (ident, self.players[ident, 1][1]))
            clips = [self.action()]
            raw = gzip.compress(b''.join(json.dumps(c).encode()+b'\n' for c in clips))
            sha = hashlib.sha256(raw).hexdigest()
            name = 'decision-clips-'+sha[:16]+'.jsonl.gz'
            (root / name).write_bytes(raw)
            (root / 'decision-audit.json').write_text(json.dumps(dict(schema='footwork-coach.ranked-decisions.v1',
                track_count=2, replays=list(self.replays.values()), clip_file=name, clip_sha256=sha,
                counts=dict(Counter('clips_'+c['kind'] for c in clips)))))
            weights, metadata = ranked.compile_snapshot(root, self.roster, self.tables)
            result = ranked.render(self.roster, weights, metadata, 'table-digest')
            self.assertIn("return {build='steam-build:26450656'", result)
            self.assertIn('classic={ground={[32]=1},air={},confirm={}}', result)
            self.assertIn('[32]={ -- Ingrid', result)
            self.assertEqual(result.count('modern={ground={},air={},confirm={}}'), 2)
            self.assertNotIn('replay-a', result)
            with closing(sqlite3.connect(root / 'controls.sqlite3')) as db, db:
                db.execute("UPDATE control_replays SET payload_sha='changed' WHERE replay_id='replay-a'")
            with self.assertRaisesRegex(ValueError, 'ranked sources differ'):
                ranked.compile_snapshot(root, self.roster, self.tables)
            (root / name).write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError, 'clip digest mismatch'):
                ranked.compile_snapshot(root, self.roster, self.tables)

    @unittest.skipUnless(shutil.which('luajit'), 'LuaJIT unavailable')
    def test_actual_normal_table_modern_onset_differs_from_reference_candidate(self):
        tables = ranked.read_normals(ranked.NORMALS)
        self.assertEqual(ranked.measured_mask(tables, 10, 'modern', '5MP', 604), 128)
        self.assertIsNone(ranked.measured_mask(tables, 32, 'classic', '5LP', 600))


if __name__ == '__main__':
    unittest.main()
