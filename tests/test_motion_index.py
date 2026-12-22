import unittest
from tools.motion_index import relative_boxes, fixed, SCALE, samples, BLOCKS, schedule


class MotionIndexTests(unittest.TestCase):
    def test_preserve_flags_mirror_and_subtract_actor_root(self):
        def player(x,y,right):
            center=x+(.5 if right else -.5)
            rect=dict(left=center-.125,right=center+.125,bottom=y+.5,top=y+1,type_flag=3)
            return dict(x=x,y=y,facing_right=right,
                        boxes=dict(source='collision_infos',errors=0,complete=True,hurt=[rect]))
        a=player(-4,2,True)
        b=player(1,3,False)
        self.assertEqual(relative_boxes(a,'hurt'),relative_boxes(b,'hurt'))
        self.assertEqual(relative_boxes(a,'hurt')[0],(3*SCALE//8,5*SCALE//8,SCALE//2,SCALE,3))
        self.assertEqual(relative_boxes(a,'strike'),())
        b['boxes']['complete']=False
        self.assertIsNone(relative_boxes(b,'hurt'))
        with self.assertRaises(ValueError):
            fixed(.00000001)

    def test_exact_schedule_with_release(self):
        for wait in (16,33):
            steps=[(0,wait)]+[pair for label,pairs in BLOCKS for pair in pairs]
            trial=dict(wait=wait,kind='motion',total=sum(n for k,n in steps),
                       steps=[dict(relative_mask=k,frames=n) for k,n in steps])
            seq=schedule(trial)
            self.assertEqual(seq[wait+1],('后走',0,8))
            self.assertEqual(seq[wait+33],('后走',32,0))
            self.assertEqual(seq[wait+47],('前走',0,4))
            trial['steps'][1]['relative_mask']=4
            with self.assertRaises(ValueError):
                schedule(trial)

    def test_separate_actor_displacement_from_knockback(self):
        p=dict(style='modern',character=32,x=0,y=0,facing_right=True,input_relative=0,input_absolute=0,
               action_id=1,action_frame=0,state_name='FOOTWORK',hp=10000,super=0,drive=60000,
               hitstop=0,hitstun=0,blockstun=0)
        b=dict(p,character=10,style='classic',x=2,facing_right=False)
        s=dict(players=[p,b],frame=1,source_frame=50,build_label='B',battle_instance=1,round=1,segment_key='s',
               recording_playing=False,context=dict(mode=2,network_checked=True,network_battle=False,training_verified=True))
        data=dict(frames=[s,dict(s,frame=2,source_frame=51,players=[p,dict(b,x=2.25,y=.5,hp=9000,hitstun=12)])])
        row=list(samples(data,'B','block'))[-1]
        self.assertIsNone(row[3])
        self.assertEqual(row[12:15],(SCALE//4,SCALE//2,-SCALE//4))
        self.assertEqual(row[18],1000)
        data['frames'][1]['source_frame']=52
        with self.assertRaises(ValueError):
            list(samples(data,'B','block'))
