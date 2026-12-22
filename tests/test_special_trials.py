import unittest

from tools.special_audit import verdict
from tools.special_trials import recipes,validate,pending_roster,ingrid_extensions


def trial(name,wait=16):
    if name.startswith('ingrid-ext-'):
        t=dict(ingrid_extensions.recipes()[name],wait=wait)
    else:
        t=dict(recipes()[name],wait=wait)
    steps=[[0,wait],*t['command'],[0,t['tail']]]
    t['steps']=[dict(relative_mask=k,frames=n) for k,n in steps]
    t['total']=sum(n for k,n in steps)
    masks=[0]+[k for k,n in steps for _ in range(n)]+[0]*3
    frames=[]
    for i,k in enumerate(masks):
        pair=[dict(character=c,x=x,input_absolute=0,input_relative=0,action_id=1)
              for c,x in [(32,-1.5),(10,1.5)]]
        pair[t['slot']-1].update(input_relative=k,action_id=t['target'] if k>=16 else 1)
        if i in (wait+1,wait+2) and name.startswith('run-'):
            pair[1]['action_id']=680
        if i in (wait+5,wait+6) and name.startswith('jinrai-'):
            pair[1]['action_id']=920
        frames.append(dict(paused=i==0,players=pair))
    return dict(trial=t,frames=frames,summary=dict(status='completed'))


class CommandTests(unittest.TestCase):
    def test_both_slots(self):
        for name in recipes():
            for wait in (16,33):
                slot,label,button,target,seen=validate(trial(name,wait))
                if name.startswith(('run-','jinrai-')):
                    self.assertGreater(seen,button)
                else:
                    self.assertEqual(button,seen)
                self.assertGreater(button,wait)
                self.assertEqual(label,name)

    def test_passive_input_and_wrong_command(self):
        d=trial('236LP')
        d['frames'][7]['players'][0]['input_absolute']=2
        with self.assertRaises(ValueError):
            validate(d)
        d=trial('ingrid-904')
        d['frames'][17]['players'][0]['input_relative']=0
        with self.assertRaises(ValueError):
            validate(d)
        d=trial('236LP')
        d['trial']['target']=902
        with self.assertRaises(ValueError):
            validate(d)

    def test_missed_branch_retained(self):
        d=trial('jinrai-128')
        for s in d['frames']:
            s['players'][1]['action_id']=920
        self.assertIsNone(validate(d)[-1])

    def test_pending_preserves_old_ken_trials(self):
        self.assertEqual(pending_roster(10),pending_roster('10'))
        self.assertNotIn('roster-10-236+LP',pending_roster('10'))
        self.assertIn('roster-32-236+LP',pending_roster(32))

    def test_extension_requires_prior_move_and_final_button(self):
        d=trial('ingrid-ext-670-to-671-delay16')
        self.assertIsNone(validate(d)[-1])
        d['frames'][17]['players'][0]['action_id']=670
        self.assertEqual(validate(d)[-1],35)
        for frame in d['frames'][18:]:
            frame['players'][0]['action_id']=671
        self.assertIsNone(validate(d)[-1])
        d=trial('ingrid-ext-stock2-j9-6sp')
        for frame in d['frames'][19:]:
            frame['players'][0]['action_id']=1
        self.assertIsNone(validate(d)[-1])

    def test_repeat_is_not_second_origin(self):
        a=(16,True,(900,))
        self.assertEqual(verdict([a,a]),'待复测')
        self.assertEqual(verdict([a,(33,True,(902,))]),'轨迹有差异')
        self.assertEqual(verdict([a,(33,True,(900,))]),'两次起点一致')
        self.assertNotEqual(verdict([a,(33,False,(900,))]),'两次起点一致')
