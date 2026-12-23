import unittest
from tools.approach_trials import profiles
from tools.replay_impacts import prediction


class ApproachTests(unittest.TestCase):
    def test_opponent_and_reaction_binding(self):
        event=dict(elapsed=24,action=944,damage=640,state='DAMAGE',hitstun=0,target_action=252,
                   hitstop=13,own_hitstop=13)
        rows=[dict(kind='air',opponent=10,hp=10000,wait=w,own=1,distance=2.95,own_frame=w,opponent_frame=1,
                   opponent_y=.2,opponent_dx=-.05,opponent_dy=.2,reply=36,lag=8,move=944,command='6 + SP',
                   events=[event],outcome='空中命中',sha256=str(w),epoch=w) for w in (16,29,42)]
        char=dict(action_links={'944':dict(moves=['rise'])},moves=[dict(id='rise',modern_routes=['6 + SP'])])
        def compile(items):
            return list(profiles(items,'B',dict(characters=dict(ingrid=char))))
        p,sources=compile(rows)[0]
        self.assertEqual(len(sources),3)
        self.assertEqual(p['plan']['steps'],[dict(relative_mask=0,frames=8),dict(relative_mask=36,frames=1)])
        self.assertEqual(prediction([p],dict(rows[0],lag=15)),p['id'])
        self.assertEqual(prediction([p],dict(rows[0],own_frame=43)),'-')
        for change in (dict(distance=2.94),dict(wait=16),dict(opponent=1),dict(hp=11000),dict(own=2),
                       dict(events=[]),dict(lag=9),dict(opponent_dx=-.04),dict(events=[dict(event,damage=800)])):
            self.assertFalse(compile(rows[:2]+[dict(rows[2],**change)]))
        self.assertFalse(compile([dict(r,outcome='落地时或落地后') for r in rows]))
