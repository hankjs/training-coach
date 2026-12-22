import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing

from tools import motion_index
from tools.archive_io import digest, encode
from tools.rectangle_review import review

BUILD = 'steam-build:1'


class RectangleReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.raw = self.root/'raw'
        self.out = self.root/'derived'
        self.raw.mkdir()
        self.out.mkdir()
        self.motion = self.root/'motion.sqlite3'
        self.geometry = self.root/'geometry.sqlite3'
        self.write(self.out/'motion-index.json', dict(build=BUILD, scale=motion_index.SCALE,
                                                      version='m1', file=self.motion.name))
        self.write(self.out/'geometry.json', dict(build=BUILD, version='g1', file=self.geometry.name))
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.executescript('''
                CREATE TABLE shapes(id INTEGER PRIMARY KEY,boxes);
                CREATE TABLE frames(sha,action,lo,end_exclusive,shape,role);
            ''')
        with closing(sqlite3.connect(self.motion)) as db, db:
            motion_index.schema(db)
        self.group = dict(name='ehonda', sources={}, style_actions={})
        self.report = ['版本,角色编号,原生形态候选,动作,框形差异样本,原生来源 SHA256']

    @staticmethod
    def write(path, obj):
        data = encode(obj).encode()
        path.write_bytes(data)
        return digest(data)

    def native(self, style=0, center=6, differences=2, flag=3):
        key = dict(type='DamageCollisionKey', start_frame=2, end_frame=4, group_index=13, source_index=0,
                   fields_raw=dict(CollisionType=0, TypeFlag=flag, Condition=0, Immune=0, BodyList=[1],
                                   RootOffset=dict(X=0, Y=0), AtemiDataListIndex=-1))
        rect = dict(rect_id=1, rect_list_id=8, OffsetX=center, OffsetY=27, SizeX=46, SizeY=27)
        record = dict(schema='footwork.move_geometry.v1', exporter_version=2, mode=2,
                      build_label=BUILD, complete=True, errors=[], native_capture_observed=True,
                      evidence_level='reference', counter_verified=False, runtime_verified=False,
                      side=2, common=False, resource_index=1, players=[{}, dict(character=20)],
                      first=0, last=1000000, style_ids=[0, 1], style_count=2, fab_style_id=style,
                      selected_count=1, action_count=1, rect_count=1, rect_list_count=9, unread_keys=[],
                      rects=[rect], actions=[dict(action_id=724, keys=[key], action_frame=dict(MainFrame=4))])
        name = f'native-{style}.json'
        sha = self.write(self.raw/name, record)
        self.group['sources'][name] = sha
        self.group['style_actions'][str(style)] = 1
        groups = {'20': self.group, '7': dict(style_actions={'1': 0}, sources={})}
        self.write(self.out/'roster.json', dict(build=BUILD, characters=groups, action_entries=len(self.group['sources'])))
        self.report.append(f'{BUILD},20,{style},724,{differences},{sha}')
        (self.out/'hurt-audit.csv').write_text('\n'.join(self.report)+'\n', encoding='utf-8-sig')
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.execute('INSERT INTO shapes VALUES(?,?)', (style, encode([[-center-46, -center+46, 0, 54]])))
            db.execute("INSERT INTO frames VALUES(?,724,2,4,?,'hurt')", (sha, style))

    def trial(self, cap=1, *, initial=False, turn=True, center=-6, flag=3, clipped=False, gap=False, mask=152):
        frames = []
        for i in range(0 if clipped else -1, 4):
            face = not initial if turn and i >= 1 else initial
            x = center if face else -center
            hurt = [] if i < 2 else [dict(left=1+(x-46)/100, right=1+(x+46)/100, bottom=0, top=.54,
                                         type_flag=flag)]
            p = dict(x=1, y=0, action_id=717 if i < 0 else 724, action_frame=max(i, 0),
                     state_name='FOOTWORK' if i >= 2 else 'CATCH', character=20, style='classic',
                     facing_right=face, input_relative=0, input_absolute=0, hp=10000, drive=60000, super=0,
                     hitstop=0, hitstun=0, blockstun=0,
                     boxes=dict(hurt=hurt, complete=True, source='collision_infos', errors=0))
            a = dict(p, style='modern', character=32, action_id=1)
            frames.append(dict(build_label=BUILD, source_frame=100+i, frame=2+i, battle_instance=1, round=1,
                               segment_key='s', recording_playing=False, players=[a, p],
                               context=dict(mode=2, training_verified=True, network_checked=True, network_battle=False)))
        raw = dict(frames=frames, trial=dict(name='back-throw', wait=cap, slot=2, command=[[mask, 2]]))
        rows = list(motion_index.samples(raw, BUILD, 'special'))
        if gap:
            frames[1]['source_frame'] += 1
        name = f'trial-{cap}.json'
        sha = self.write(self.raw/name, raw)
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('INSERT INTO captures VALUES(?,?,?,?,?,?,?,?)',
                       (cap, sha, name, 'special', BUILD, 20, cap, len(frames)))
            for row in rows:
                payload = encode(row[-2])
                db.execute('INSERT OR IGNORE INTO shapes(rects) VALUES(?)', (payload,))
                shape, = db.execute('SELECT id FROM shapes WHERE rects=?', (payload,)).fetchone()
                db.execute('INSERT INTO samples VALUES('+','.join('?'*27)+')', (cap, *row[:-2], shape, None))

    def test_cli_sha_and_exact_turn_without_clearing_original_audit(self):
        self.native()
        self.trial()
        csv = (self.out/'hurt-audit.csv').read_bytes()
        target = self.out/'rectangle-review.json'
        cmd = [sys.executable, '-B', '-m', 'tools.rectangle_review', str(self.root)]
        summary = json.loads(subprocess.check_output(cmd))
        self.assertFalse(target.exists())
        self.assertEqual(summary, json.loads(subprocess.check_output(cmd+['--save'])))
        self.assertEqual((self.out/'hurt-audit.csv').read_bytes(), csv)
        result = json.loads(target.read_bytes())
        self.assertEqual(result['version'], summary['version'])
        self.assertEqual(result['input_sha256']['hurt-audit.csv'], digest(csv))
        self.assertEqual(result['captures']['1']['sha256'], digest((self.raw/'trial-1.json').read_bytes()))
        self.assertEqual(summary['counts'], {'post_turn_mirror_candidate': 2})
        self.assertEqual(summary['checked_captures'], 1)
        self.assertEqual(summary['needs_slot_swap'], 2)
        self.assertEqual(summary['needs_opposite_facing'], 2)
        self.assertEqual(summary['needs_style_recheck'], 0)
        for row in result['samples']:
            self.assertEqual(row['side'], 2)
            self.assertTrue(row['facing_right'])
            self.assertFalse(row['entry']['facing_right'])
            self.assertEqual(row['entry']['source_frame'], 100)
            self.assertEqual(row['turns'][0]['action_frame'], 1)

    def test_opposite_geometry_does_not_verify_commands(self):
        self.native(differences=6)
        self.trial()
        self.trial(2)
        self.trial(3, initial=True)
        summary = review(self.root)['summary']
        self.assertEqual(summary['opposite_geometry_observed'], 6)
        self.assertEqual(summary['needs_opposite_facing'], 6)
        self.assertEqual(summary['needs_opposite_command_verification'], 6)
        self.assertEqual(summary['needs_slot_swap'], 6)

    def test_same_direction_repeats_still_need_reverse(self):
        self.native(differences=4)
        self.trial()
        self.trial(2)
        self.assertEqual(review(self.root)['summary']['opposite_geometry_observed'], 0)

    def test_other_recipe_does_not_supply_the_reverse_direction(self):
        self.native(differences=4)
        self.trial()
        self.trial(2, initial=True, mask=144)
        self.assertEqual(review(self.root)['summary']['opposite_geometry_observed'], 0)

    def test_alternate_style_requires_both_geometry_and_native_flags(self):
        self.native()
        self.native(1, center=13, differences=0)
        self.trial(turn=False, center=13)
        result = review(self.root)
        self.assertEqual(result['summary']['counts'], {'other_style_candidate': 2})
        self.assertEqual(result['summary']['needs_style_recheck'], 2)
        self.assertEqual(result['samples'][0]['other_style_matches'], [1])
        self.assertEqual(result['summary']['checked_native_sources'], 2)

    def test_style_flag_mismatch_and_stale_geometry_are_undetermined(self):
        self.native()
        self.native(1, center=13, differences=0, flag=1)
        self.trial(turn=False, center=13)
        self.assertEqual(review(self.root)['summary']['counts'], {'undetermined': 2})
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.execute("UPDATE shapes SET boxes='[[-53,40,0,54]]' WHERE id=0")
        self.assertEqual(review(self.root)['samples'][0]['reason'], 'native_shape_unconfirmed')

    def test_ambiguous_post_turn_and_style_is_undetermined(self):
        self.native()
        self.native(1, center=-6, differences=0)
        self.trial()
        row = review(self.root)['samples'][0]
        self.assertEqual(row['reason'], 'both_mirror_and_style_match')
        self.assertEqual(row['status'], 'undetermined')

    def test_mirror_without_observed_turn_or_entry_is_only_a_shape(self):
        self.native(differences=4)
        self.trial(turn=False)
        self.trial(2, clipped=True)
        result = review(self.root)
        self.assertEqual(result['summary']['counts'], {'undetermined': 4})
        self.assertTrue(all(row['horizontal_mirror_exact'] for row in result['samples']))

    def test_stale_index_or_missing_differences_are_rejected(self):
        self.native()
        self.trial()
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('UPDATE samples SET right_facing=0 WHERE idx=3')
        with self.assertRaisesRegex(ValueError, 'Motion index and trial'):
            review(self.root)
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('DELETE FROM samples WHERE idx=3')
        with self.assertRaisesRegex(ValueError, 'differs from indexed'):
            review(self.root)

    def test_both_native_and_motion_sha_and_timeline_are_required(self):
        self.native()
        self.trial(gap=True)
        with self.assertRaisesRegex(ValueError, 'timeline'):
            review(self.root)
        for name in ('native-0.json', 'trial-1.json'):
            path = self.raw/name
            data = path.read_bytes()
            path.write_bytes(data+b' ')
            with self.assertRaisesRegex(ValueError, 'Source SHA differs'):
                review(self.root)
            path.write_bytes(data)

    def test_no_gaps_needs_no_raw_files(self):
        self.native(differences=0)
        self.trial(center=6)
        (self.raw/'native-0.json').unlink()
        (self.raw/'trial-1.json').unlink()
        self.assertEqual(review(self.root)['summary']['reported_differences'], 0)

    def test_stale_zero_cannot_hide_new_differences_even_without_trial_files(self):
        self.native(differences=0)
        self.trial()
        (self.raw/'native-0.json').unlink()
        (self.raw/'trial-1.json').unlink()
        with self.assertRaisesRegex(ValueError, 'CSV 0, snapshot 2'):
            review(self.root)
