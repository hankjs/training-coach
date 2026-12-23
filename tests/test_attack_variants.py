import unittest

from tools.attack_variants import Index


class VariantTests(unittest.TestCase):
    def test_parallel_keys_and_separate_hit_windows(self):
        def key(hit,index,lo,hi,condition=0):
            return dict(type='AttackCollisionKey',start_frame=lo,end_frame=hi,
                        fields_raw=dict(HitID=hit,AttackDataListIndex=index,CollisionType=0,Condition=condition))
        data=dict(fab_style_id=0,actions=[dict(action_id=618,keys=[
            key(0,31,8,13),key(0,32,9,13),key(1,33,14,17),key(1,33,14,17),key(2,34,14,17,1)])])
        index=Index()
        index.add('32','raw',data)
        self.assertEqual(len(index.rows),5)
        self.assertEqual(index.candidates(32,0,618,8),[(0,31)])
        self.assertEqual(index.candidates(32,0,618,12.5),[(0,31),(0,32)])
        self.assertEqual(index.candidates(32,0,618,13),[])
        self.assertEqual(index.candidates(32,0,618,14),[(1,33)])
        self.assertEqual(index.candidates(32,1,618,14),[])
        self.assertEqual(index.candidates(10,0,618,14),[])

    def test_review_uses_shape_and_preserves_conditions(self):
        import csv
        import io
        def key(i,rect,x,start=1):
            return dict(type='AttackCollisionKey',start_frame=start,end_frame=4 if start==1 else 6,
                        fields_raw=dict(HitID=0,AttackDataListIndex=i,CollisionType=0,Condition=i,
                                        RootOffset=dict(X=x,Y=0),BoxList=[rect,rect]))
        rects=[dict(rect_list_id=0,rect_id=i,OffsetX=i,OffsetY=1,SizeX=2,SizeY=1) for i in [1,2]]
        keys=[key(1,1,1),key(2,2,0),key(3,2,1),key(3,2,1),key(4,1,0,4),key(5,1,None)]
        index=Index()
        index.add(32,'raw',dict(fab_style_id=0,rects=rects,actions=[dict(action_id=653,keys=keys)]))
        roster=dict(build='test',characters={'32':dict(name='Ingrid')})
        commands=dict(characters={'32':dict(actions={'653':dict(classic='j.LK')})})
        rows=list(csv.DictReader(io.StringIO(index.review(roster,commands).decode('utf-8-sig'))))
        self.assertEqual(len(rows),6)
        self.assertEqual(rows[0]['矩形对比'],'框相同')
        self.assertEqual(rows[0]['条件B'],'2')
        self.assertEqual(rows[0]['经典（候选）'],'j.LK')
        self.assertEqual(rows[1]['矩形对比'],'框不同，待实测')
        self.assertEqual(rows[2]['矩形对比'],'缺框')
