import sqlite3
import unittest
from tools.index_matchups import init, ingest, fill_pairs, query


class Matchups(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        init(self.db)
        root = dict(X=0,Y=0)
        attack = dict(Condition=0, RootOffset=root, CollisionType=0, AttackDataListIndex=0, BoxList=[1])
        hurt = dict(Condition=0, CollisionType=0, RootOffset=root, TypeFlag=3, Immune=0, HeadList=[1])
        self.rect = dict(rect_id=1,OffsetX=30,OffsetY=80,SizeX=20,SizeY=15)
        keys = [dict(type='AttackCollisionKey',fields_raw=attack,start_frame=3,end_frame=5),
                dict(type='DamageCollisionKey',fields_raw=hurt,start_frame=0,end_frame=9)]
        self.row = dict(fab_style_id=0,actions=[dict(action_id=600,keys=keys)],
                        rects=[dict(self.rect,rect_list_id=n) for n in [0,8]])
        ingest(self.db,'32','own',self.row)

    def test_reuse_shapes_in_both_directions_and_exclude_end(self):
        ingest(self.db,'10','ken',self.row)
        self.assertEqual(fill_pairs(self.db),1)
        self.assertEqual(fill_pairs(self.db),0)
        for a,b in [('32','10'),('10','32'),('32','32')]:
            self.assertEqual(query(self.db,a+'/0/600/4',b+'/0/600/0'),[[.2,1.]])
            self.assertIsNone(query(self.db,a+'/0/600/5',b+'/0/600/0'))
            self.assertIsNone(query(self.db,a+'/1/600/4',b+'/0/600/0'))

    def test_separate_unknown_and_no_overlap_and_replace_source(self):
        self.row['rects'][1]['OffsetY']=150
        ingest(self.db,'10','high',self.row)
        fill_pairs(self.db)
        self.assertEqual(query(self.db,'32/0/600/4','10/0/600/3'),[])
        self.row['actions'][0]['keys'][1]['fields_raw']['Immune']=1
        ingest(self.db,'10','immune',self.row)
        fill_pairs(self.db)
        self.assertIsNone(query(self.db,'32/0/600/4','10/0/600/3'))

    def test_other_damage_keys_leave_normal_hurt_distances_unchanged(self):
        keys = self.row['actions'][0]['keys']
        self.row['rects'].append(dict(self.rect, rect_list_id=8, rect_id=2, OffsetX=300))
        for kind in (1, 2):
            fields = dict(keys[1]['fields_raw'], CollisionType=kind, HeadList=[2], Condition=7)
            keys.append(dict(type='DamageCollisionKey', fields_raw=fields, start_frame=2, end_frame=6))
        ingest(self.db, '10', 'ordinary-and-other', self.row)
        fill_pairs(self.db)
        for frame in (1, 2, 5, 6):
            self.assertEqual(query(self.db, '32/0/600/4', f'10/0/600/{frame}'), [[.2, 1.]])
        del keys[1]
        ingest(self.db, '10', 'other-only', self.row)
        fill_pairs(self.db)
        self.assertIsNone(query(self.db, '32/0/600/4', '10/0/600/3'))

    def test_unknown_damage_type_prevents_partial_hurt_geometry(self):
        keys = self.row['actions'][0]['keys']
        for i, collision_type in enumerate((None, 99, '0', False)):
            with self.subTest(collision_type=collision_type):
                fields = dict(keys[1]['fields_raw'])
                if collision_type is None:
                    del fields['CollisionType']
                else:
                    fields['CollisionType'] = collision_type
                keys[2:] = [dict(type='DamageCollisionKey', fields_raw=fields, start_frame=2, end_frame=6)]
                ingest(self.db, '10', f'unknown-{i}', self.row)
                fill_pairs(self.db)
                self.assertIsNone(query(self.db, '32/0/600/4', '10/0/600/3'))
                self.assertEqual(query(self.db, '32/0/600/4', '10/0/600/6'), [[.2, 1.]])
