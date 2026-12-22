import csv
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.archive_io import digest
from tools.motion_index import SCALE, schema
from tools.side_motion_audit import run


class SideMotionAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root/'derived').mkdir()
        self.db = self.root/'motion.sqlite3'
        self.writer = sqlite3.connect(self.db)
        self.addCleanup(self.writer.close)
        self.writer.execute('PRAGMA journal_mode=WAL')
        schema(self.writer)
        self.writer.executemany('INSERT INTO shapes(id,rects) VALUES (?,?)', [
            (1, '[]'), (2, '[[0,1,0,1,0]]'), (3, '[[0,2,0,1,0]]')])
        self.writer.executemany('INSERT INTO captures VALUES (?,?,?,?,?,?,?,?)', [
            (1, 'a'*64, 'one.json', 'motion', 'B', 32, 16, 8),
            (2, 'b'*64, 'two.json', 'normals', 'B', 32, 33, 8),
            (3, 'c'*64, 'three.json', 'special', 'B', 1, 16, 8)])
        self.add(1, 0, 1, 32, 11, 0, 1, 2, 1)
        self.add(1, 0, 2, 32, 11, 0, 0, 2, 1)
        self.add(2, 0, 1, 32, 11, 0, 1, 2, 1)
        self.add(2, 0, 2, 32, 11, 0, 0, 2, 1)
        self.add(2, 1, 1, 32, 11, 0, 0, 3, 2)
        self.add(2, 1, 2, 32, 11, 0, 0, 2, 1)
        self.add(1, 1, 1, 32, 12, 0, 1, None, 1, state='ATCK')
        self.add(1, 1, 2, 32, 11, 0, 0, 3, 1, state='SIT')
        self.add(1, 2, 1, 32, 12, .5, 1, 2, 1, state='ATCK', y=SCALE)
        self.add(1, 2, 2, 32, 11, 0, 0, None, 1, hitstun=2)
        self.add(3, 0, 1, 32, 14, 0, 1, 2, 2)
        self.add(3, 0, 2, 1, 13, 0, 0, 3, 2)
        self.add(2, 2, 1, 32, 14, 0, 1, 2, 2)
        self.add(2, 2, 2, 32, 14, 0, 0, None, 2)
        self.writer.commit()
        self.meta = {'build': 'B', 'file': 'motion.sqlite3', 'version': 'index-version',
                     'scale': SCALE, 'captures': 3, 'observations': 14}
        (self.root/'derived'/'motion-index.json').write_text(json.dumps(self.meta))
        self.audit = self.root/'derived'/'hurt-audit.csv'
        self.write_audit([
            ['B', '32', 0, 11, 1, 1, 'd'*64],
            ['B', '32', 0, 12, 0, 2, 'e'*64],
            ['B', '32', 3, 12, 0, 3, 'f'*64],
            ['B', '32', 0, 14, 0, 1, 'd'*64],
            ['B', 'common', 0, 12, 0, 1, 'a'*64]])

    def add(self, capture, idx, side, character, action, action_frame, facing, hurt, strike,
            *, state='FOOTWORK', y=0, hitstun=0):
        row = (capture, idx, side, 100+idx, None, None, character, action, action_frame, state,
               facing, 0, y, 0, 0, 0, 0, 0, 1000, 0, 60000, 0, 0, hitstun, 0, hurt, strike)
        self.writer.execute('INSERT INTO samples VALUES ('+','.join('?'*27)+')', row)

    def write_audit(self, rows):
        with self.audit.open('w', encoding='utf-8-sig', newline='') as stream:
            w = csv.writer(stream)
            w.writerow(['版本', '角色编号', '原生形态候选', '动作', '已读到的动作帧数', '受击时间段', '原生来源 SHA256'])
            w.writerows(rows)

    def test_keeps_side_facing_condition_and_joint_rectangle_variants(self):
        result = run(self.root)
        neutral = next(f for f in result['frames'] if f['action_id'] == 11
                       and f['condition'] == ['FOOTWORK', 'ground', 1, 0, 0, 0, 0])
        self.assertEqual(neutral['coverage'], 'both_sides_observed')
        self.assertEqual(neutral['unobserved_side_facing'], [[2, 'right']])
        self.assertEqual([(p['side'], p['facing'], p['control']) for p in neutral['players']],
                         [(1, 'left', 'modern'), (1, 'right', 'modern'), (2, 'left', 'classic')])
        left, right, p2 = neutral['players']
        self.assertEqual(left['shape_pairs'][0][:4], [3, 2, 1, 1])
        self.assertEqual(right['shape_pairs'][0][:4], [2, 1, 2, 2])
        self.assertEqual(right['strike']['empty_samples'], 2)
        self.assertEqual(p2['shape_pairs'][0][:4], [2, 1, 3, 2])
        self.assertEqual([v['hurt'] for v in neutral['comparisons']],
                         ['different_observed_sets', 'same_observed_sets'])
        self.assertEqual([v['strike'] for v in neutral['comparisons']],
                         ['different_observed_sets', 'same_observed_sets'])
        for player in neutral['players']:
            for pair in player['shape_pairs']:
                sample = self.writer.execute('SELECT source_frame,hurt,strike FROM samples WHERE capture=? AND idx=? AND side=?',
                                             (pair[6], pair[7], player['side'])).fetchone()
                self.assertEqual(sample, (pair[8], *pair[:2]))
        self.assertEqual(len([f for f in result['frames'] if f['action_id'] == 11]), 3)
        ground = next(f for f in result['frames'] if f['action_id'] == 12 and f['action_frame'] == 0)
        self.assertEqual(ground['coverage'], 'missing_p2')
        self.assertEqual(ground['players'][0]['hurt']['unknown_samples'], 1)
        self.assertEqual(ground['players'][0]['strike']['shape_ids'], [1])
        self.assertEqual(ground['players'][0]['strike']['empty_samples'], 1)
        self.assertTrue(any(f['action_frame'] == .5 and f['condition'][1] == 'above_ground' for f in result['frames']))
        self.assertEqual(next(f for f in result['frames'] if f['character_id'] == 1)['coverage'], 'missing_p1')
        self.assertEqual(next(f for f in result['frames'] if f['action_id'] == 14)['comparisons'][0]['hurt'], 'unknown_on_p2')
        self.assertTrue(result['motion_index']['metadata_counts_match'])

    def test_p1_only_gap_preserves_forms_and_representative_sources(self):
        result = run(self.root)
        gaps = result['p1_native_gaps']
        gap, = gaps['items']
        self.assertEqual(gap['action_id'], 12)
        self.assertEqual(gap['runtime_form'], 'unresolved')
        self.assertEqual([r['native_form_candidate'] for r in gap['native_definition_candidates']], [0, 3])
        self.assertEqual([r['native_source_sha256'] for r in gap['native_definition_candidates']], ['e'*64, 'f'*64])
        self.assertEqual(gap['action_frame_count'], 2)
        self.assertEqual(gap['known_hurt_action_frames'], 1)
        self.assertEqual(gap['known_strike_action_frames'], 2)
        self.assertEqual(gap['nonempty_strike_action_frames'], 0)
        self.assertEqual(gap['example_capture_ids'], [1])
        self.assertEqual(result['sources'][1]['sha256'], 'a'*64)
        self.assertEqual(gaps['hurt_audit_sha256'], digest(self.audit.read_bytes()))
        self.assertEqual([r['action_id'] for r in gaps['audit_mismatches']], [14])
        self.assertEqual(result['summary']['p1_only_native_gap_definitions'], 2)

    def test_keeps_variants_and_does_not_equate_different_joint_pairs(self):
        self.add(3, 1, 1, 32, 11, 0, 1, 3, 2)
        self.add(2, 3, 2, 32, 11, 0, 0, 3, 1)
        self.add(2, 4, 2, 32, 11, 0, 0, 2, 2)
        self.writer.commit()
        result = run(self.root)
        self.assertFalse(result['motion_index']['metadata_counts_match'])
        neutral = next(f for f in result['frames'] if f['action_id'] == 11
                       and f['condition'] == ['FOOTWORK', 'ground', 1, 0, 0, 0, 0])
        p1 = next(p for p in neutral['players'] if p['side'] == 1 and p['facing'] == 'right')
        self.assertTrue(p1['hurt']['multiple_observed_shapes'])
        self.assertTrue(p1['strike']['multiple_observed_shapes'])
        self.assertEqual([p[:2] for p in p1['shape_pairs']], [[2, 1], [3, 2]])
        comparison = next(p for p in neutral['comparisons'] if p['p1_facing'] == 'right')
        self.assertEqual(comparison['hurt'], 'same_observed_sets')
        self.assertEqual(comparison['strike'], 'same_observed_sets')
        self.assertEqual(comparison['joint'], 'different_observed_sets')

    def test_wal_snapshot_read_only_memory_and_fallback_cleanup(self):
        self.assertTrue(Path(str(self.db)+'-wal').exists())
        before = digest(self.db.read_bytes())
        with patch('tools.side_motion_audit.MEMORY_SNAPSHOT_LIMIT', 0):
            fallback = run(self.root)
        self.assertEqual(run(self.root), fallback)
        self.assertEqual(list(self.root.glob('.side-motion-*')), [])
        self.assertEqual(digest(self.db.read_bytes()), before)
        self.assertEqual(self.writer.execute('SELECT count(*) FROM samples').fetchone()[0], 14)

    def test_cli_stdout_and_save_replaces_summary(self):
        args = [sys.executable, '-m', 'tools.side_motion_audit', str(self.root)]
        result = subprocess.run(args, check=True, capture_output=True, text=True)
        payload = json.loads(result.stdout)
        path = self.root/'derived'/'side-motion-audit.json'
        self.assertFalse(path.exists())
        path.write_text('old summary')
        saved = subprocess.run([*args, '--save'], check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(saved.stdout), payload['summary'])
        self.assertEqual(json.loads(path.read_text()), payload)

    def test_missing_or_wrong_build_audit_and_unvalidated_slot(self):
        self.audit.unlink()
        self.assertEqual(run(self.root)['p1_native_gaps']['status'], 'hurt_audit_missing')
        self.write_audit([['wrong', '32', 0, 12, 0, 1, 'e'*64]])
        with self.assertRaises(ValueError):
            run(self.root)
        self.audit.unlink()
        self.writer.execute('UPDATE samples SET character=1 WHERE side=1')
        self.writer.commit()
        with self.assertRaises(ValueError):
            run(self.root)


if __name__ == '__main__':
    unittest.main()
