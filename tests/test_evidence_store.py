import sqlite3
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import evidence_store as store
from tools.reach_model import consensus, overlap_distances, timeline


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        store.schema(self.db)
        self.rect = dict(rect_list_id=8,rect_id=1,OffsetX=30,OffsetY=50,SizeX=10,SizeY=20)
        fields = dict(Condition=0, CollisionType=0, Immune=0, TypeFlag=3, RootOffset=dict(X=0,Y=0), BodyList=[1])
        self.key = dict(type='DamageCollisionKey',start_frame=4,end_frame=8,fields_raw=fields)
        self.action = dict(action_id=631,keys=[self.key])
        self.raw = dict(build_label='A',fab_style_id=0,rects=[self.rect],actions=[self.action])
        self.move = dict(build='A',action=612,sweep=[[5,[[0,1,0,1]]]])

    def test_missing_vertical_overlap_and_disjoint_windows(self):
        self.assertEqual(overlap_distances([[0,1,0,1],[3,4,0,1]],[[0,.5,0,1]]),[[0,1],[2.5,4]])
        self.assertEqual(overlap_distances([[0,1,0,1]],[[0,1,2,3]]),[])

    def test_actual_displacement_changes_initial_distance(self):
        args = self.action,{(8,1):self.rect},self.move['sweep']
        self.assertTrue(timeline(*args,3)[0]['unknown'])
        self.assertNotIn('initial_distance',timeline(*args,0)[0])
        self.assertAlmostEqual(timeline(*args,0,{5:(.2,0)})[0]['initial_distance'][0][1],1.2)
        self.key['fields_raw']['Immune']=1
        self.assertTrue(timeline(*args,0)[0]['unknown'])

    def test_versioned_job_and_missing_rect(self):
        def run(v='v1',sha='s1'):
            return store.index(self.db,v,'10',sha,self.raw,self.move)
        self.assertTrue(run())
        self.assertFalse(run())
        self.move['samples']=4
        self.assertFalse(run())
        self.move['sweep'][0][1][0][1]=2
        self.assertTrue(run())
        self.assertTrue(run('v2'))
        self.raw['rects']=[]
        self.assertTrue(run('v2','s2'))
        self.assertEqual(self.db.execute('SELECT frame_lo,frame_end_exclusive,intervals FROM windows ORDER BY version').fetchall(),
                         [(4,8,'[[0.19999999999999998,2.4]]'),(4,8,None)])
        self.raw['build_label']='B'
        with self.assertRaises(ValueError):
            run()

    def test_no_reuse_between_parser_versions_or_duplicate_trials(self):
        c = store.Cache(self.db,'v1')
        row = dict(distance=2,contact=None,sweep=((5,((0,1,0,1),)),),instance=1,segment=1,frame=1)
        result = (('A',10,11,1,612,16,'弱'),row)
        c.put('sha',result)
        self.assertEqual(c.get('sha'),result)
        self.assertIsNone(store.Cache(self.db,'v2').get('sha'))
        self.assertIsNone(consensus([row]*3))
        self.assertTrue(consensus([dict(row,frame=n) for n in range(3)]))
        self.assertIsNone(consensus([dict(row,frame=n) for n in range(3)]+[dict(row,sweep=((1,()),))]))

    def test_archive_is_immutable(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'source'
            store.save(path,b'first',True)
            store.save(path,b'first',True)
            with self.assertRaises(ValueError):
                store.save(path,b'different',True)
            self.assertEqual(path.read_bytes(),b'first')

    def test_other_damage_types_are_excluded_and_unknown_overlap_stays_unknown(self):
        rects = {(8,1): self.rect, (8,2): dict(self.rect, rect_id=2, OffsetX=400)}
        args = self.action, rects, self.move['sweep'], 0
        ordinary = timeline(*args)
        for kind in (1, 2):
            fields = dict(self.key['fields_raw'], CollisionType=kind, BodyList=[2], Condition=7)
            self.action['keys'].append(dict(type='DamageCollisionKey', start_frame=4, end_frame=8, fields_raw=fields))
        self.assertEqual(timeline(*args), ordinary)
        self.raw['rects'].append(rects[8,2])
        version = store.window_model_version()
        self.assertTrue(store.index(self.db, version, '10', 'mixed', self.raw, self.move))
        self.assertEqual(self.db.execute('SELECT intervals FROM windows').fetchone(),
                         (store.encode(ordinary[0]['target_x_from_attack_origin_at_contact_if_grounded']),))
        self.action['keys'].remove(self.key)
        self.assertTrue(timeline(*args)[0]['unknown'])
        self.assertTrue(store.index(self.db, version, '10', 'other-only', self.raw, self.move))
        self.assertEqual(self.db.execute('SELECT intervals FROM windows').fetchone(), (None,))
        self.action['keys'].append(self.key)
        for collision_type in (None, 99, '0', False):
            with self.subTest(collision_type=collision_type):
                fields = self.action['keys'][0]['fields_raw']
                if collision_type is None:
                    del fields['CollisionType']
                else:
                    fields['CollisionType'] = collision_type
                self.assertTrue(timeline(*args)[0]['unknown'])

    def test_window_cache_version_tracks_damage_collision_classification(self):
        version = store.window_model_version()

        def changed_classifier(fields):
            return 'unknown'

        with patch.object(store.reach_model, 'damage_collision_kind', changed_classifier):
            self.assertNotEqual(store.window_model_version(), version)
