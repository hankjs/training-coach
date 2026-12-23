import unittest

from tools.impact_trials import profiles


class ImpactTrials(unittest.TestCase):
    def test_profiles_keep_distances_separate(self):
        event=dict(elapsed=112,action=857,damage=960,state='DAMAGE',hitstun=20)
        rows=[dict(opponent=10,hp=10000,wait=w,own=1,distance=1.8,own_frame=w,own_losses=[[85,400]],
                   events=[event],sha256=str(w),epoch=w) for w in (16,29,42)]
        self.assertFalse(list(profiles(rows[:2],'B')))
        p,sources=next(profiles(rows,'B'))
        self.assertEqual(p['plan']['steps'],[dict(relative_mask=4096,frames=1)])
        self.assertEqual(p['impact_loss'],400)
        self.assertEqual(p['distance_min'],p['distance_max'])
        self.assertEqual(len(sources),3)
        for change in (dict(distance=1.9),dict(opponent=1),dict(hp=11000),dict(own=2),dict(events=[]),dict(own_losses=[]),
                       dict(events=[dict(event,damage=800)]),dict(wait=16)):
            self.assertFalse(list(profiles(rows[:2]+[dict(rows[-1],**change)],'B')))
