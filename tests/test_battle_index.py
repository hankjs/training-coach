import unittest
from tools.battle_index import observations,anchor,contact


class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.free=dict(hitstun=0,blockstun=0,loss=0,state='FOOTWORK',hitstop=0)
        self.hit=dict(self.free,hitstun=20,loss=400,state='DAMAGE',hitstop=10)

    def test_trade_requires_two_hit_reactions(self):
        initial=(self.free,self.free)
        absorbed=dict(self.free,loss=400,hitstop=25)
        self.assertEqual(list(observations([initial,(absorbed,self.hit)])),
                         [(1,1,'loss_only',False),(1,2,'hit',False)])
        self.assertEqual(list(observations([initial,(self.hit,self.hit)])),
                         [(1,1,'hit',True),(1,2,'hit',True)])

    def test_di_stun_extension_is_not_second_hit(self):
        self.assertIsNone(contact(self.hit,dict(self.hit,loss=0,hitstun=25,hitstop=70)))
        self.assertEqual(contact(self.hit,dict(self.hit,loss=200,hitstun=25)),'hit')
        self.assertEqual(contact(self.free,dict(self.hit,hitstun=0)),'damage_reaction')

    def test_guard_then_delayed_punish_keeps_order(self):
        blocked=dict(self.free,blockstun=10)
        rows=[(self.free,self.free),(blocked,self.free),(self.free,self.free),(self.free,self.hit)]
        self.assertEqual(list(observations(rows)),[(1,1,'block',False),(3,2,'hit',False)])
        self.assertEqual(anchor('defend',dict(trigger=12,lag=5,reply=16),[]),(12,18))
        self.assertEqual(anchor('block',dict(trigger=12,reply=None),[]),(12,None))
