import csv
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from tools.archive_io import digest
from tools.collection_queue import inventory, planned_recipes
from tools.motion_index import SCALE, schema
from tools.side_motion_audit import run as side_motion_audit


AUDIT_FIELDS = ['试验', '操作侧', '等待', '首选候选', '首次按键', '候选首次出现帧', '该帧实测动作',
                '动作序列', '物件首次出现', '己方斗气最大净减少', '己方超必杀槽最大净减少',
                '对方累计掉血', '接触记录', '原始文件', 'SHA256']
BUILD = 'steam-build:test'


class CollectionQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ('raw', 'derived', 'ranked', 'spool'):
            (self.root/name).mkdir()
        self.roster = {'build': BUILD, 'characters': {'10': {'name': 'ken'}, '32': {'name': 'ingrid'},
                                                     'common': {'name': 'common'}}}
        (self.root/'derived'/'roster.json').write_text(json.dumps(self.roster))
        self.plans = planned_recipes(self.roster)

    def audit(self, rows):
        with (self.root/'derived'/'special-audit.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(AUDIT_FIELDS)
            writer.writerows(rows)

    def audited(self, name, wait, file, *, found=True, damage=700, missing=False):
        plan = self.plans[name]['plan']
        action = plan.get('target')
        if not missing:
            (self.root/'raw'/file).write_text('indexed raw payload')
        masks = [0] + [mask for mask, n in [[0, wait], *plan['command'], [0, plan['tail']]] for _ in range(n)]
        press = next(i for i, mask in enumerate(masks) if mask >= 16)
        final_press = max(i for i in range(1, len(masks)) if masks[i] & ~masks[i-1] & ~15)
        return [name, plan['slot'], wait, action, press, final_press if found else '', action if found else '',
                json.dumps([action, 1]), '', 0, 0, damage, '[]', file,
                (file.replace('special-', '').replace('-', '').replace('.json', '') + 'a'*64)[:64]]

    def raw(self, name, wait, file, *, folder='raw', build=BUILD, changed=False):
        recipe = self.plans[name]
        plan = recipe['plan']
        steps = [[0, wait], *plan['command'], [0, plan['tail']]]
        total = sum(n for _, n in steps)
        frame = {'build_label': build, 'paused': True, 'recording_playing': False,
                 'context': {'mode': 2, 'training_verified': True, 'network_checked': True, 'network_battle': False},
                 'players': [{'character': 32, 'style': 'modern', 'x': -1.5},
                             {'character': 10 if plan['slot'] == 1 else recipe['character_id'],
                              'style': 'classic', 'x': 1.5}]}
        trial = {**plan, 'wait': wait, 'total': total,
                 'steps': [{'relative_mask': mask, 'frames': n} for mask, n in steps]}
        if changed:
            trial['steps'][1]['relative_mask'] = 0
        source = {'frames': [frame], 'summary': {'status': 'completed', 'trial': 1, 'total': total}, 'trial': trial}
        path = self.root/folder/file
        path.write_text(json.dumps(source))
        return path

    def test_wait_states_deduplicate_and_preserve_unindexed_sources(self):
        self.audit([self.audited('ingrid-904', 16, 'special-11-1.json'),
                    self.audited('ingrid-904', 33, 'special-11-2.json'),
                    self.audited('ingrid-906', 16, 'special-12-1.json'),
                    self.audited('ingrid-944', 16, 'special-13-1.json', found=False)])
        spool = self.raw('ingrid-906', 33, 'special-12-2.json', folder='spool')
        os.link(spool, self.root/'raw'/spool.name)
        result = inventory(self.root)
        by_name = {r['recipe']: r for r in result['special_probes']}
        self.assertEqual(by_name['ingrid-904']['state'], 'complete')
        pending = by_name['ingrid-906']
        self.assertEqual([w['state'] for w in pending['waits']], ['complete', 'offline_existing'])
        self.assertEqual(len(pending['waits'][1]['unindexed']), 1)
        self.assertEqual(len(pending['waits'][1]['unindexed'][0]['paths']), 2)
        self.assertEqual(pending['waits'][1]['unindexed'][0]['source_validation'],
                         'bounded_metadata_only_payload_and_sha_pending')
        self.assertEqual([w['state'] for w in by_name['ingrid-944']['waits']], ['review_conditions']*2)
        self.assertEqual(by_name['ingrid-969']['state'], 'training_pending')
        self.assertTrue(result['readonly'])
        self.assertEqual(result['native_action_gaps']['status'], 'source_missing')

    def test_missing_source_changed_plan_and_conflicts_are_not_recapture_approval(self):
        self.audit([self.audited('ingrid-904', 16, 'special-11-1.json', missing=True),
                    self.audited('ingrid-906', 16, 'special-12-1.json'),
                    self.audited('ingrid-906', 33, 'special-12-2.json', damage=999)])
        self.raw('ingrid-944', 16, 'special-13-1.json', changed=True)
        self.raw('ingrid-969', 16, 'special-13-2.json', build='wrong')
        (self.root/'spool'/'special-14-1.json').write_text('broken')
        result = inventory(self.root)
        by_name = {r['recipe']: r for r in result['special_probes']}
        for name in ('ingrid-904', 'ingrid-906', 'ingrid-944', 'ingrid-969'):
            self.assertEqual(by_name[name]['state'], 'review_conditions')
        self.assertEqual(len(result['unassigned_raw_captures']), 1)
        self.assertIn('missing', by_name['ingrid-904']['issues'][0]['error'])

    def test_audited_spool_copy_and_conflicting_file_identity(self):
        restored = self.audited('ingrid-904', 16, 'special-11-1.json', missing=True)
        self.raw('ingrid-904', 16, 'special-11-1.json', folder='spool')
        one = self.audited('ingrid-906', 16, 'special-12-1.json')
        two = self.audited('ingrid-906', 33, 'special-12-1.json')
        two[-1] = 'f'*64
        self.audit([restored, one, two])
        result = inventory(self.root)
        by_name = {r['recipe']: r for r in result['special_probes']}
        self.assertEqual(by_name['ingrid-904']['waits'][0]['state'], 'offline_existing')
        self.assertEqual(by_name['ingrid-906']['state'], 'review_conditions')

    def test_same_name_different_inode_and_invalid_audit_timing(self):
        original = self.raw('ingrid-904', 16, 'special-11-1.json')
        shutil.copyfile(original, self.root/'spool'/original.name)
        early = self.audited('ingrid-906', 16, 'special-12-1.json')
        early[5] = 1
        wrong_action = self.audited('ingrid-944', 16, 'special-12-2.json')
        wrong_action[7] = '[1]'
        reference = next(name for name in self.plans if name.startswith('reference-'))
        fake = self.audited(reference, 16, 'special-12-3.json', found=False)
        fake[5] = fake[4]
        fake[6] = 900
        fake[7] = '[900]'
        self.audit([early, wrong_action, fake])
        by_name = {r['recipe']: r for r in inventory(self.root)['special_probes']}
        for name in ('ingrid-904', 'ingrid-906', 'ingrid-944', reference):
            self.assertEqual(by_name[name]['state'], 'review_conditions')

    def test_native_and_ranked_gaps_are_separate_from_executable_probes(self):
        (self.root/'derived'/'motion-index.json').write_text(json.dumps({'build': BUILD, 'file': 'motion.sqlite3'}))
        db = sqlite3.connect(self.root/'motion.sqlite3')
        db.execute('CREATE TABLE samples(character,action,side)')
        db.execute('INSERT INTO samples VALUES(32,612,1)')
        db.commit()
        db.close()
        fields = ['版本', '角色编号', '动作', '已读到的动作帧数', '原生形态候选', '原生来源 SHA256']
        with (self.root/'derived'/'hurt-audit.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(fields)
            writer.writerows([[BUILD, '32', 612, 0, 0, 'a'*64], [BUILD, '32', 945, 0, 0, 'a'*64],
                              [BUILD, 'common', 1, 0, 0, 'b'*64], [BUILD, '32', 631, 5, 0, 'a'*64]])
        db = sqlite3.connect(self.root/'ranked'/'controls.sqlite3')
        db.execute('''CREATE TABLE ranked_control_events(character,source_mode,source_action_id,source_action_ids_json,
                   source_label,source_classic_normalized,mechanic,label_confidence,reason,classification,qualified)''')
        db.executemany('INSERT INTO ranked_control_events VALUES(?,?,?,?,?,?,?,?,?,?,?)', [
            ('ingrid', 'classic', 945, '[945,953]', '236MK', '236+MK', 'special', 'high', 'missing', 'pending', 1),
            ('ingrid', 'classic', 715, '[715]', None, None, 'throw', None, 'missing', 'pending', 0),
            ('yasmine', 'classic', 945, '[945]', None, None, 'normal', None, 'missing', 'pending', 1)])
        db.commit()
        db.close()
        result = inventory(self.root)
        self.assertEqual(result['native_action_gaps']['counts'], {'other_side_observed': 1,
                          'no_native_observed_action_id': 1, 'common_definitions_unassigned': 1})
        self.assertEqual(result['ranked_control_gaps']['events'], 2)
        self.assertEqual(result['ranked_control_gaps']['events_by_cohort'], {'qualified': 1, 'background': 1})
        self.assertTrue(all(row['next_action'].startswith('offline_') for row in result['ranked_control_gaps']['groups']))
        run = subprocess.run([sys.executable, '-m', 'tools.collection_queue', str(self.root)],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout)['wait_counts'], result['wait_counts'])
        destination = self.root/'derived'/'collection-queue.json'
        self.assertFalse(destination.exists())
        run = subprocess.run([sys.executable, '-m', 'tools.collection_queue', str(self.root), '--save'],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout)['file'], str(destination.resolve()))
        self.assertEqual(json.loads(destination.read_text())['wait_counts'], result['wait_counts'])

    def side_fixture(self):
        path = self.root/'motion.sqlite3'
        with sqlite3.connect(path) as db:
            schema(db)
            db.execute("INSERT INTO shapes VALUES (1,'[]')")
            db.execute('INSERT INTO captures VALUES (?,?,?,?,?,?,?,?)',
                       (1, 'f'*64, 'capture.json', 'normals', BUILD, 32, 16, 3))
            db.execute('INSERT INTO captures VALUES (?,?,?,?,?,?,?,?)',
                       (2, 'e'*64, 'another-capture.json', 'normals', BUILD, 32, 16, 1))
            for idx, side, action in ((0, 1, 612), (0, 2, 613), (1, 1, 612)):
                sample = (1, idx, side, 100+idx, None, None, 32, action, idx, 'ATCK',
                          int(side == 1), 0, 0, 0, 0, 0, 0, 0, 1000, 0, 60000, 0, 0, 0, 0, 1, 1)
                db.execute('INSERT INTO samples VALUES ('+','.join('?'*27)+')', sample)
            db.execute('INSERT INTO samples VALUES ('+','.join('?'*27)+')', (2, *sample[1:7], 614, *sample[8:]))
        db.close()
        meta = {'build': BUILD, 'file': path.name, 'version': 'snapshot-v1', 'scale': SCALE,
                'captures': 2, 'observations': 4}
        (self.root/'derived'/'motion-index.json').write_text(json.dumps(meta))
        fields = ['版本', '角色编号', '动作', '已读到的动作帧数', '原生形态候选', '原生来源 SHA256', '受击时间段',
                  '证据', '框形差异样本', '同帧不同框形的帧数']
        with (self.root/'derived'/'hurt-audit.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(fields)
            writer.writerows([[BUILD, '32', 612, 0, 0, 'a'*64, 1, '无实测动作帧', 0, 0],
                              [BUILD, '32', 612, 0, 3, 'b'*64, 1, '无实测动作帧', 0, 0],
                              [BUILD, '32', 613, 1, 0, 'a'*64, 1, '有差异', 1, 0],
                              [BUILD, '32', 631, 5, 0, 'a'*64, 1, '部分匹配', 0, 0],
                              [BUILD, '32', 969, 0, 0, 'a'*64, 1, '无实测动作帧', 0, 0],
                              [BUILD, '10', 900, 0, 0, 'c'*64, 1, '无实测动作帧', 0, 0],
                              [BUILD, 'common', 1, 0, 0, 'd'*64, 1, '共享定义，未推断归属', 0, 0]])
        audit_path = self.root/'derived'/'side-motion-audit.json'
        audit_path.write_text(json.dumps(side_motion_audit(self.root)))
        self.raw('ingrid-969', 16, 'special-90-1.json', folder='spool')
        return path, audit_path

    def side_states(self, tasks):
        result = {}
        for bucket in ('offline_review', 'training_gaps'):
            for group in tasks[bucket]:
                self.assertFalse(group['execution_ready'])
                for actions in group['actions_by_command_category'].values():
                    for action in actions:
                        key = group['character_id'], action, group['native_style'], group['side']
                        self.assertNotIn(key, result)
                        result[key] = group['state']
        for row in tasks['offline_reuse_p1']:
            key = row['character_id'], row['action_id'], row['native_style'], row['side']
            self.assertNotIn(key, result)
            result[key] = 'offline_reuse_p1'
        return result

    def test_current_side_audit_keeps_p1_reuse_and_p2_training_separate(self):
        self.side_fixture()
        gaps = inventory(self.root)['native_action_gaps']
        self.assertEqual(gaps['side_audit']['status'], 'current')
        self.assertTrue(gaps['side_audit']['usable_for_p1_reuse'])
        self.assertEqual(gaps['motion_index']['file'], 'motion.sqlite3')
        self.assertEqual(gaps['motion_index']['version'], 'snapshot-v1')
        self.assertEqual(gaps['motion_index']['snapshot_captures'], 2)
        self.assertEqual(gaps['motion_index']['snapshot_observations'], 4)
        self.assertEqual(gaps['hurt_audit_sha256'], digest((self.root/'derived'/'hurt-audit.csv').read_bytes()))
        tasks = gaps['side_tasks']
        self.assertEqual(len(tasks['offline_reuse_p1']), 2)
        for row in tasks['offline_reuse_p1']:
            self.assertEqual(row['runtime_form'], 'unresolved')
            self.assertEqual(row['control'], 'modern')
            self.assertEqual(row['observed_scope']['action_frame_count'], 2)
            self.assertEqual(row['observed_scope']['example_capture_ids'], [1])
        states = self.side_states(tasks)
        self.assertEqual(len(states), 12)
        for form in (0, 3):
            self.assertEqual(states[32, 612, form, 1], 'offline_reuse_p1')
            self.assertEqual(states[32, 612, form, 2], 'training_observation_gap')
        self.assertEqual(states[32, 613, 0, 1], 'training_observation_gap')
        self.assertEqual(states[32, 613, 0, 2], 'review_rectangle_difference')
        anomaly, = tasks['rectangle_anomalies']
        self.assertEqual((anomaly['action_id'], anomaly['native_style'], anomaly['audit_differing_samples']), (613, 0, 1))
        self.assertEqual(states[32, 631, 0, 2], 'review_hurt_audit_mismatch')
        self.assertEqual(states[32, 969, 0, 1], 'review_archived_probe_candidates')
        self.assertEqual(states[32, 969, 0, 2], 'training_observation_gap')
        self.assertEqual(states[10, 900, 0, 1], 'training_observation_gap')
        self.assertEqual(states[10, 900, 0, 2], 'training_observation_gap')
        self.assertEqual(tasks['counts_by_side']['1']['offline_reuse_p1'], 2)
        self.assertEqual(tasks['counts_by_side']['2']['training_observation_gap'], 4)

    def test_stale_or_missing_side_audit_never_promotes_reuse(self):
        _, audit_path = self.side_fixture()
        old = json.loads(audit_path.read_text())
        self.assertIn('2', old['sources'])
        for mode in ('wrong_version', 'changed_source', 'wrong_action_source', 'forged_shape_count',
                     'forged_facing', 'invalid_form', 'old_timestamp', 'missing'):
            with self.subTest(mode=mode):
                doc = json.loads(json.dumps(old))
                if mode == 'wrong_version':
                    doc['motion_index']['version'] = 'old'
                if mode == 'changed_source':
                    doc['sources']['1']['sha256'] = '0'*64
                if mode == 'wrong_action_source':
                    doc['p1_native_gaps']['items'][0]['example_capture_ids'] = [2]
                if mode == 'forged_shape_count':
                    doc['p1_native_gaps']['items'][0]['known_hurt_action_frames'] = 1
                if mode == 'forged_facing':
                    doc['p1_native_gaps']['items'][0]['facings'] = ['left']
                if mode == 'invalid_form':
                    doc['p1_native_gaps']['items'][0]['native_definition_candidates'][0]['native_form_candidate'] = 9
                audit_path.write_text(json.dumps(doc))
                if mode == 'old_timestamp':
                    os.utime(audit_path, (1, 1))
                if mode == 'missing':
                    audit_path.unlink()
                gaps = inventory(self.root)['native_action_gaps']
                self.assertIn(gaps['side_audit']['status'], ('stale', 'invalid', 'missing'))
                self.assertFalse(gaps['side_audit']['usable_for_p1_reuse'])
                tasks = gaps['side_tasks']
                self.assertEqual(tasks['offline_reuse_p1'], [])
                states = self.side_states(tasks)
                self.assertEqual(states[32, 612, 0, 1], 'refresh_side_audit')
                self.assertEqual(states[32, 612, 0, 2], 'training_observation_gap')


if __name__ == '__main__':
    unittest.main()
