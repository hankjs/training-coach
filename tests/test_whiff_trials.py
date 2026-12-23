import json
import tempfile
import unittest
from pathlib import Path
from tools.whiff_trials import compile_files, inspect


def fixture(wait, kind):
    t=dict(mask=514,walk=10,wait=wait)
    attack=11+wait
    if kind=='reply':
        t.update(delay=12,reply=256)
    if kind=='back':
        t.update(guard=True)
    frames=[]
    for i in range(attack+77):
        j=i-attack
        def player(own):
            k=(256 if kind=='reply' and j in (12,13) else 0) if own else (
                4 if 1<=i<=10 else 514 if j in (0,1) else 8 if kind=='back' and 2<=j<57 else 0)
            return dict(character=32 if own else 10,style='modern' if own else 'classic',
                        input_absolute=k,input_relative=k,facing_right=own,x=0 if own else 2,
                        y=0,hp=10000,hitstun=0,blockstun=0,hitstop=0,state_name='FOOTWORK',
                        action_id=1,action_frame=i,boxes=dict(complete=True,errors=0,strike=[]))
        a,b=player(True),player(False)
        if 0<=j<34:
            b.update(action_id=637,action_frame=j,state_name='ATCK')
            if 7<=j<=9:
                b['boxes']['strike']=[{}]
        elif j>=34 and kind=='back':
            b.update(action_id=13,state_name='WALK')
        if kind=='reply' and j>=12:
            a.update(action_id=618,action_frame=j-12,state_name='ATCK')
            if j>=23:
                a['hitstop']=7
                b.update(hp=9520,state_name='DAMAGE',action_id=214,hitstop=7,hitstun=27)
        frames.append(dict(context=dict(mode=2,training_verified=True,network_checked=True,network_battle=False),
                           recording_playing=False,frame=i,source_frame=i,round=1,battle_instance=1,segment_key='t',
                           paused=i==0,build_label='test',players=[a,b],objects=dict(known=True,count=0)))
    return dict(trial=t,frames=frames)


class WhiffTests(unittest.TestCase):
    def test_controls_and_timing(self):
        curriculum=dict(characters=dict(
            ingrid=dict(character_id='32',action_links={'618':dict(moves=['hk'])},
                        moves=[dict(id='hk',modern_routes=['强'])]),
            ken=dict(character_id='10',action_links={'637':dict(moves=['sweep'])},
                     moves=[dict(id='sweep',notation='2HK',startup=8,active=3)])))
        with tempfile.TemporaryDirectory() as temp:
            paths=[]
            for wait in (16,29,42):
                for kind in ('reply','idle','back'):
                    p=Path(temp)/f'counter-1000-{len(paths)}.json'
                    p.write_text(json.dumps(fixture(wait,kind)))
                    paths.append(p)
            profiles,audit=compile_files(paths,'test',curriculum)
            self.assertEqual(audit['rejected'],{})
            self.assertEqual(len(profiles),1)
            self.assertEqual(profiles[0]['opponent_ready_frame'],34)
            self.assertEqual(profiles[0]['observed_frames'],[12])
            self.assertFalse(audit['counter_verified'])
            self.assertEqual(compile_files(paths[:-1],'test',curriculum)[0],[])
            self.assertEqual(compile_files(paths[:-2]+paths[-1:],'test',curriculum)[0],[])

    def test_reject_untrusted_frames(self):
        for change in (dict(source_frame=99),dict(recording_playing=True),dict(context=dict(mode=1))):
            raw=fixture(16,'reply')
            raw['frames'][12].update(change)
            with self.assertRaises(ValueError):
                inspect(raw,'test')

    def test_wrong_input_and_connected_sweep(self):
        for change in (dict(input_relative=8),dict(blockstun=1),dict(hitstun=1)):
            raw=fixture(16,'reply')
            raw['frames'][35]['players'][0].update(change)
            with self.assertRaises(ValueError):
                inspect(raw,'test')

class DynamicHurtTests(unittest.TestCase):
    def test_target_position_and_exit_are_time_dependent(self):
        from tools.whiff_plan import project
        frames=fixture(16,'idle')['frames']
        move=dict(action=618,mask=256,sweep=[[t,[[0,1,0,1]]] for t in (1,2,3)])
        for t,x in enumerate((2,1.5,.9,.5)):
            p=frames[t]['players'][1]
            p['x']=x
            p['boxes']['hurt']=[dict(left=x-.1,right=x+.1,bottom=0,top=1)]
        result=project(frames,0,3,move)
        self.assertEqual(result['first_overlap'],2)
        self.assertEqual(len(result['checks']),2)
        self.assertIsNone(project(frames,0,2,move)['first_overlap'])
        frames[2]['players'][1]['boxes']['complete']=False
        result=project(frames,0,3,move)
        self.assertIsNone(result['first_overlap'])
        self.assertTrue(result['unknown'])

    def test_split_animation_keeps_continuous_frame_and_ends_after_last_strike(self):
        raw=fixture(16,'reply')
        for i in range(7,23):
            p=raw['frames'][27+i]['players'][1]
            p['action_id']=638
        r=inspect(raw,'test')
        self.assertEqual(r['sequence'][6:8],[637,638])
        raw['frames'][27+7]['players'][1]['action_frame']=0
        with self.assertRaises(ValueError):
            inspect(raw,'test')
