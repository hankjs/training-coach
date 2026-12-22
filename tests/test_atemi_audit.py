import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import closing

from tools.archive_io import digest, encode
from tools.atemi_audit import audit, compare, damage_layer, layers, read_db

BUILD = 'steam-build:1'
UNIT = 65536
HURT = (-20*UNIT, 20*UNIT, 0, 100*UNIT, 3)
SPECIAL = (40*UNIT, 60*UNIT, 40*UNIT, 80*UNIT, 1)


def key(index, lo, end, **overrides):
    fields = dict(CollisionType=0, BodyList=[1], TypeFlag=3, Condition=0,
                  Immune=0, RootOffset=dict(X=0, Y=0), AtemiDataListIndex=-1)
    fields.update(overrides)
    return dict(type='DamageCollisionKey', start_frame=lo, end_frame=end,
                fields_raw=fields, group_index=13, source_index=index)


def box(coords, facing):
    left, right, bottom, top, flag = coords
    if not facing:
        left, right = -right, -left
    return dict(left=1.5+left/(100*UNIT), right=1.5+right/(100*UNIT),
                bottom=.25+bottom/(100*UNIT), top=.25+top/(100*UNIT), type_flag=flag)


class LayerTests(unittest.TestCase):
    def test_do_not_infer_class_from_index_or_flag(self):
        self.assertEqual(damage_layer(dict(CollisionType=0, AtemiDataListIndex=5)), 'hurt')
        self.assertEqual(damage_layer(dict(CollisionType=1, AtemiDataListIndex=0)), 'atemi')
        for index in (None, -1, False, '1'):
            self.assertEqual(damage_layer(dict(CollisionType=1, AtemiDataListIndex=index)), 'special')
        self.assertEqual(damage_layer(dict(CollisionType=2, AtemiDataListIndex=1)), 'special')
        for kind, expected in [(0.0, 'hurt'), (1.0, 'atemi'), (2.0, 'special')]:
            self.assertEqual(damage_layer(dict(CollisionType=kind, AtemiDataListIndex=1.0)), expected)
        for kind in (None, True, False, '0', 3, 1.1, float('nan'), float('inf')):
            self.assertEqual(damage_layer(dict(CollisionType=kind, TypeFlag=1)), 'unknown')

    def test_unclassified_or_incomplete_is_never_atemi(self):
        rects = {1: (0, 50, 20, 50), 2: (50, 60, 10, 20)}
        for override, status in [
            (dict(CollisionType=2), 'unclassified_special'),
            (dict(CollisionType=1), 'unclassified_special'),
            (dict(CollisionType=5), 'unknown_native'),
            (dict(Immune=1), 'unknown_native'),
            (dict(Condition=1), 'unknown_native'),
            (dict(TypeFlag=True), 'unknown_native'),
            (dict(BodyList=[999]), 'unknown_native'),
            (dict(RootOffset=None), 'unknown_native'),
        ]:
            f = dict(BodyList=[2])
            f.update(override)
            active = layers([key(0, 0, 4), key(1, 1, 3, **f)], rects)
            self.assertEqual(compare(active, (HURT,), UNIT), (status, None))
        self.assertEqual(compare([], None, UNIT)[0], 'unknown_live')
        self.assertEqual(compare([], (), UNIT)[0], 'empty_live')
        self.assertEqual(compare([], (HURT,), UNIT)[0], 'outside')


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.create_archive()

    def create_archive(self, overlap=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = self.root/'raw'
        self.out = self.root/'derived'
        self.raw.mkdir()
        self.out.mkdir()
        self.native = self.root/'evidence.sqlite3'
        self.motion = self.root/'motion.sqlite3'
        self.geometry = self.root/'geometry.sqlite3'
        self.csv = self.out/'hurt-audit.csv'
        keys = [key(0, 0, 4), key(1, 1, 3, CollisionType=1, BodyList=[2], TypeFlag=1,
                                RootOffset=dict(X=5, Y=25), AtemiDataListIndex=5)]
        if overlap:
            keys[1]['fields_raw'].update(BodyList=[1], RootOffset=dict(X=0, Y=0))
        rects = [dict(rect_id=i, rect_list_id=8, OffsetX=x, OffsetY=y, SizeX=w, SizeY=h)
                 for i, x, y, w, h in [(1, 0, 50, 20, 50), (2, 45, 35, 10, 20)]]
        native = dict(schema='footwork.move_geometry.v1', exporter_version=2, mode=2,
                      build_label=BUILD, complete=True, errors=[], native_capture_observed=True,
                      evidence_level='reference', counter_verified=False, runtime_verified=False,
                      side=2, common=False, resource_index=1, players=[{}, dict(character=2)],
                      first=0, last=1000000, style_ids=[0], style_count=1, fab_style_id=0,
                      selected_count=1, action_count=1, rect_count=2, rect_list_count=9, unread_keys=[],
                      rects=rects, actions=[dict(action_id=977, keys=keys, action_frame=dict(MainFrame=4))])
        self.native_sha = self.write(self.raw/'native.json', native)
        group = dict(name='luke', sources={'native.json': self.native_sha}, style_actions={'0': 1})
        self.write(self.out/'roster.json', dict(build=BUILD, action_entries=1, characters={'2': group}))
        self.write(self.out/'motion-index.json', dict(build=BUILD, scale=100*UNIT, version='v1',
                                                      file=self.motion.name))
        self.write(self.out/'geometry.json', dict(build=BUILD, version='geo1', file=self.geometry.name))
        self.csv.write_text('版本,角色编号,原生形态候选,动作,框形差异样本,原生来源 SHA256\n'
                            f'{BUILD},2,0,977,2,{self.native_sha}\n', encoding='utf-8-sig')
        with closing(sqlite3.connect(self.native)) as db, db:
            db.executescript('''
                CREATE TABLE native_current(build,fighter,style,sha);
                CREATE TABLE native_actions(sha,action,keys_json);
                CREATE TABLE native_rects(sha,list_id,rect_id,x,y,half_width,half_height);
                CREATE VIEW actions AS SELECT * FROM native_current JOIN native_actions USING (sha);
            ''')
            db.execute("INSERT INTO native_current VALUES(?,'2',0,?)", (BUILD, self.native_sha))
            db.execute('INSERT INTO native_actions VALUES(?,977,?)', (self.native_sha, encode(keys)))
            db.execute('INSERT INTO native_rects VALUES(?,8,1,0,50,20,50),(?,8,2,45,35,10,20)',
                       (self.native_sha, self.native_sha))
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.executescript('''
                CREATE TABLE shapes(id,boxes);
                CREATE TABLE frames(sha,action,lo,end_exclusive,shape,role);
            ''')
            ordinary = [-20, 20, 0, 100]
            merged = [ordinary, [-60, -40, 40, 80]]
            db.execute('INSERT INTO shapes VALUES(1,?),(2,?)', (encode([ordinary]), encode(merged)))
            db.executemany("INSERT INTO frames VALUES(?,977,?,?,?,'hurt')",
                           [(self.native_sha, 0, 1, 1), (self.native_sha, 1, 3, 1 if overlap else 2),
                            (self.native_sha, 3, 4, 1)])
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.executescript('''
                CREATE TABLE captures(id,file,sha,build);
                CREATE TABLE samples(capture,idx,side,source_frame,action_frame,hurt,character,action);
                CREATE TABLE shapes(id,rects);
            ''')
            db.execute('INSERT INTO shapes VALUES(1,?)', (encode([HURT]),))
            db.execute("INSERT INTO captures VALUES(1,'trial.json',NULL,?)", (BUILD,))
            # The second source is not available. Its ordinary-only sample needs no raw read.
            db.execute("INSERT INTO captures VALUES(2,'ordinary.json','unread',?)", (BUILD,))
            db.execute('INSERT INTO samples VALUES(2,0,2,1,0,1,2,977)')
        self.trial(special=(*HURT[:4], 1) if overlap else SPECIAL)

    @staticmethod
    def write(path, data):
        payload = encode(data).encode()
        path.write_bytes(payload)
        return digest(payload)

    def trial(self, special=SPECIAL, hurt=HURT):
        frames = []
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('DELETE FROM samples WHERE capture=1')
            db.execute('INSERT OR REPLACE INTO shapes(rowid,id,rects) VALUES(2,2,?)', (encode([hurt]),))
            for i in range(4):
                actors = []
                for side in (1, 2):
                    facing = side == 1
                    other = [box((*HURT[:4], 0), facing)]
                    if 1 <= i < 3:
                        other.append(box(special, facing))
                    actor = dict(character=2, action_id=977, action_frame=i,
                                 x=1.5, y=.25, facing_right=facing,
                                 boxes=dict(source='collision_infos', complete=True, errors=0,
                                            hurt=[box(hurt, facing)], other=other))
                    actors.append(actor)
                    db.execute('INSERT INTO samples VALUES(1,?,?,?,?,2,2,977)', (i, side, 100+i, i))
                frames.append(dict(source_frame=100+i, build_label=BUILD, players=actors))
            sha = self.write(self.raw/'trial.json', dict(frames=frames))
            db.execute('UPDATE captures SET sha=? WHERE id=1', (sha,))
        return sha

    def test_reproducible_cli_mirror_both_slots_and_save_only_when_requested(self):
        def cli(*flags):
            return json.loads(subprocess.check_output([sys.executable, '-B', '-m', 'tools.atemi_audit',
                                                       str(self.root), *flags]))
        summary = cli()
        target = self.out/'atemi-audit.json'
        self.assertFalse(target.exists())
        self.assertEqual(cli('--save'), summary)
        result = json.loads(target.read_bytes())
        self.assertEqual(result['version'], summary['version'])
        self.assertEqual(result['motion_version'], 'v1')
        self.assertEqual(result['geometry_version'], 'geo1')
        self.assertEqual(result['geometry_file'], 'geometry.sqlite3')
        self.assertEqual(summary['counts'], dict(atemi_verified=4, same=5))
        self.assertEqual(summary['reported_differences'], 2)
        self.assertEqual(summary['reported_unresolved'], 0)
        self.assertEqual(summary['checked_captures'], 1)
        self.assertTrue(result['captures']['1']['original_checked'])
        self.assertEqual(result['captures']['1']['sha256'], digest((self.raw/'trial.json').read_bytes()))
        self.assertFalse(result['captures']['2']['original_checked'])
        action, = result['actions']
        self.assertEqual(action['native_sha256'], self.native_sha)
        self.assertTrue(action['native_original_checked'])
        self.assertEqual([k['layer'] for k in action['layers']], ['hurt', 'atemi'])
        k = action['layers'][1]
        self.assertEqual((k['start'], k['end_exclusive'], k['atemi_index'], k['source_index']), (1, 3, 5, 1))
        self.assertEqual(k['boxes'], [[40, 60, 40, 80, 1]])
        self.assertEqual([(s['side'], s['action_frame']) for s in action['samples']],
                         [(1, 1), (1, 2), (2, 1), (2, 2)])
        for s in action['samples']:
            self.assertEqual(s['other_fixed'], [list(SPECIAL)])
            self.assertEqual(s['hurt_fixed'], [list(HURT)])
            self.assertEqual(s['p2_geometry_difference'], s['side'] == 2)
            self.assertEqual(s['geometry_is_merged'], s['side'] == 2)
        before = target.stat().st_mtime_ns
        self.assertEqual(cli('--save'), summary)
        self.assertEqual(target.stat().st_mtime_ns, before)

    def test_geometry_or_flag_difference_is_not_explained(self):
        version = audit(self.root)['version']
        for special in ((*SPECIAL[:4], 3), (41*UNIT, *SPECIAL[1:])):
            self.trial(special=special)
            changed = audit(self.root)
            self.assertNotEqual(changed['version'], version)
            self.assertEqual(changed['summary']['counts']['other_mismatch'], 4)
            self.assertEqual(changed['summary']['reported_unresolved'], 2)
        self.trial(hurt=(*HURT[:4], 1))
        self.assertEqual(audit(self.root)['summary']['counts']['hurt_flag_mismatch'], 4)
        self.trial(hurt=(-19*UNIT, *HURT[1:]))
        summary = audit(self.root)['summary']
        self.assertEqual(summary['counts']['ordinary_mismatch'], 8)
        self.assertEqual(summary['reported_unresolved'], 2)

    def test_stale_counts_and_p1_cannot_clear_a_p2_discrepancy(self):
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('DELETE FROM samples WHERE capture=1 AND side=2 AND idx=1')
        summary = audit(self.root)['summary']
        self.assertEqual(summary['counts']['atemi_verified'], 3)
        self.assertEqual(summary['reported_unresolved'], 2)

    def test_raw_sha_must_match_both_sources(self):
        for name in ('native.json', 'trial.json'):
            path = self.raw/name
            data = path.read_bytes()
            path.write_bytes(data+b' ')
            with self.assertRaisesRegex(ValueError, 'Source SHA differs'):
                audit(self.root)
            path.write_bytes(data)

    def test_native_rect_or_motion_index_drift_fails_closed(self):
        with closing(sqlite3.connect(self.native)) as db, db:
            db.execute('UPDATE native_rects SET x=x+1 WHERE rect_id=2')
        with self.assertRaisesRegex(ValueError, 'Native index and original'):
            audit(self.root)
        with closing(sqlite3.connect(self.native)) as db, db:
            db.execute('UPDATE native_rects SET x=x-1 WHERE rect_id=2')
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('UPDATE samples SET source_frame=3 WHERE idx=2')
        with self.assertRaisesRegex(ValueError, 'Motion index and raw frame'):
            audit(self.root)

    def test_negative_frame_indices_cannot_alias_an_existing_frame(self):
        with closing(sqlite3.connect(self.motion)) as db, db:
            db.execute('UPDATE samples SET idx=-2 WHERE idx=2')
        with self.assertRaisesRegex(ValueError, 'Invalid motion frame index'):
            audit(self.root)

    def test_stale_or_duplicate_hurt_report_rejected(self):
        csv = self.csv.read_text(encoding='utf-8-sig')
        for bad in (csv.replace(self.native_sha, 'other'), csv.replace(BUILD, 'old'),
                    csv+csv.splitlines()[-1], csv.splitlines()[0]):
            self.csv.write_text(bad)
            with self.assertRaises(ValueError):
                audit(self.root)

    def test_previously_fixed_report_still_audits_layers(self):
        self.csv.write_text(self.csv.read_text().replace('977,2,', '977,0,'))
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.execute('UPDATE frames SET shape=1')
        result = audit(self.root)['summary']
        self.assertEqual(result['reported_actions'], 0)
        self.assertEqual(result['count_mismatches'], 0)
        self.assertEqual(result['counts']['atemi_verified'], 4)

    def test_equal_counts_on_disjoint_frames_do_not_clear_differences(self):
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.execute("INSERT INTO shapes VALUES(3,'[[-21,20,0,100]]')")
            db.execute('UPDATE frames SET shape=CASE WHEN lo=0 THEN 3 ELSE 1 END')
        result = audit(self.root)
        self.assertEqual(result['summary']['count_mismatches'], 0)
        self.assertEqual(result['summary']['reported_unresolved'], 2)
        rows = result['actions'][0]['samples']
        self.assertEqual([s['idx'] for s in rows if s['p2_geometry_difference']], [0, 0])
        self.assertEqual([s['idx'] for s in rows if s['status'] == 'atemi_verified'], [1, 2, 1, 2])

    def test_same_frame_with_unrelated_geometry_drift_is_not_cleared(self):
        with closing(sqlite3.connect(self.geometry)) as db, db:
            db.execute("UPDATE shapes SET boxes='[[-21,20,0,100]]' WHERE id=2")
        summary = audit(self.root)['summary']
        self.assertEqual(summary['count_mismatches'], 0)
        self.assertEqual(summary['counts']['atemi_verified'], 4)
        self.assertEqual(summary['reported_unresolved'], 2)

    def test_overlapping_special_requires_other_even_when_union_equals_ordinary(self):
        self.create_archive(overlap=True)
        self.csv.write_text(self.csv.read_text().replace('977,2,', '977,0,'))
        result = audit(self.root)
        self.assertEqual(result['summary']['count_mismatches'], 0)
        self.assertEqual(result['summary']['counts']['atemi_verified'], 4)
        self.assertEqual(result['summary']['checked_captures'], 1)
        self.trial(special=HURT)
        self.assertEqual(audit(self.root)['summary']['counts']['other_mismatch'], 4)

    def test_private_snapshot_default_in_memory_and_oversize_cleaned(self):
        with read_db(self.motion) as db:
            self.assertEqual(db.execute('PRAGMA database_list').fetchone()[2], '')
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('DELETE FROM captures')
        with patch('tools.atemi_audit.MEMORY_SNAPSHOT_LIMIT', 0), read_db(self.motion) as db:
            snapshot = Path(db.execute('PRAGMA database_list').fetchone()[2])
            self.assertTrue(snapshot.is_file())
            self.assertEqual(snapshot.parent.parent.resolve(), self.root.resolve())
        self.assertFalse(snapshot.exists())
