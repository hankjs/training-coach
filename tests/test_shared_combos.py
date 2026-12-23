from collections import Counter
from unittest import TestCase
from tools import shared_combos as sc


class SharedCombos(TestCase):
    def setUp(self):
        self.book = {'1':dict(name='Test',actions={
            '1':dict(classic='2+MK',motion='2 + 中',modern=None),
            '2':dict(classic='236+MP',motion='236 + 中',modern='SP'),
            '3':dict(classic='>6+LK',motion='>6 + 弱',modern=None)})}
        self.ref = dict(character='Test',ids=[1,2],classic='2MK 236MP',modern='2中 236中',
                        scope='full',url='https://example.org/guide')

    def test_full_vs_segment(self):
        counts = Counter({(1,(1,2),'classic'):5})
        for scope,expected in [('full','shared'),('segment','shared_segment')]:
            refs = sc.guides(self.book,[dict(self.ref,scope=scope)])
            found = sc.classify(counts,refs,self.book,{})
            self.assertEqual(sc.tag(found,1,1,2),expected)
            self.assertEqual(found[1,(1,2)]['modern_count'],0)
            self.assertIsNone(sc.tag(found,2,1,2))
            self.assertIsNone(sc.tag(found,1,2,1))

    def test_no_cross_strength_or_partial_promotion(self):
        for change in [dict(classic='2MK 236HP'),dict(modern='2中 236强'),dict(ids=[2,1])]:
            with self.assertRaises(ValueError):
                sc.guides(self.book,[{**self.ref,**change}])
        counts = Counter({(1,(1,2,3),'classic'):5,(1,(1,2),'modern'):4})
        self.assertFalse(sc.classify(counts,sc.guides(self.book,[self.ref]),self.book,{}))
        counts[1,(1,2,3),'modern']=1
        found = sc.classify(counts,{},self.book,{})
        self.assertTrue(found[1,(1,2,3)]['shared'])
        self.assertIsNone(sc.tag(found,1,1,2))

    def test_target_identity_and_conditions(self):
        a = dict(角色编号='1',分类='特殊技',输入指令='2+MK > 6+LK',指令附带条件='',输入解析='已提取',
                 招式名='Target',操作方式='经典',官方页面='https://example.org/')
        b = dict(a,操作方式='现代',输入指令='2+M > 6+L')
        for change in [dict(招式名='Other'),dict(指令附带条件='air'),dict(角色编号='2'),dict(输入指令='M')]:
            self.assertFalse(sc.official_pairs([a,{**b,**change}]))
        self.assertFalse(sc.official_pairs([a,b,b]))
        row, = sc.official_pairs([a,b])
        counts = Counter({(1,(1,3),'classic'):1})
        self.assertTrue(sc.classify(counts,{},self.book,{(1,row['classic']):row}))
        row['modern']='2M>6H'
        self.assertFalse(sc.classify(counts,{},self.book,{(1,row['classic']):row}))

    def test_timeline_keeps_repeats_and_rejects_skipped_actions(self):
        players = [dict(player=i,actions=[[0,1,10],[10,1,10],[20,2,11]],
                        hp=[[0,1000]],inputs=[[0,0]],drive=[[0,0]],super=[[0,0]],x=[[0,0]]) for i in (1,2)]
        players[1]['hp'] += [[5,900],[15,800],[25,600]]
        combo = dict(player=1,round=0,startSeconds=5/60,endSeconds=29/60,damage=400,
                     moves=[dict(actionId=i) for i in (1,1,2)])
        tl = dict(fps=60,truncated=False,frameOffsetSeconds=0,players=players,rounds=[dict(startFrame=0,endFrame=30)])
        obs = dict(actions=dict(source=dict(characters={'1':1})),timeline=dict(source=tl),combos=dict(source=[combo]))
        def run():
            return list(sc.sequences(obs,{1:('test','classic')},self.book))
        self.assertEqual(run(),[(1,(1,1,2),'classic')])
        combo['damage']=300
        self.assertFalse(run())
        combo['damage']=400
        combo['moves'].pop(0)
        self.assertFalse(run())
