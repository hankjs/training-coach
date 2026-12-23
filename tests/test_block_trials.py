import json
import tempfile
import unittest
from pathlib import Path

from tools.block_trials import compile_files, inspect


def trial(wait, response, contact=8):
    t=dict(mask=514, walk=10, wait=wait, delay=4, guard_frames=35, reply=128 if response else 0)
    start=10+wait
    frames=[]
    for i in range(start+96):
        j=i-start
        left=10 if 4<j<=39 else t['reply'] if 39<j<=41 else 0
        right=4 if 1<=i<=10 else 514 if j in (1,2) else 0
        def player(own, value):
            return dict(character=32 if own else 10,style='modern' if own else 'classic',
                        input_absolute=6 if value==10 else value,input_relative=value,facing_right=own,
                        x=0 if own else 1.2,y=0,hp=10000,hitstun=0,blockstun=0,hitstop=0,
                        state_name='FOOTWORK',action_id=1,action_frame=i)
        a,b=player(True,left),player(False,right)
        if 0<j<49:
            b.update(action_id=637 if j<20 else 639,action_frame=j-1,state_name='ATCK')
        if 8<=j<39:
            a.update(blockstun=20-j if j<20 else 39-j,action_id=182,state_name='DEF')
        if j>=39:
            a.update(state_name='SIT',action_frame=15.000244140625,action_id=182)
        if response and j>39:
            a.update(state_name='ATCK',action_frame=j-40,action_id=615)
            if contact and j>=39+contact:
                a.update(hitstop=6)
                b.update(action_id=213,state_name='DAMAGE',hp=9160,hitstun=20,hitstop=6)
        frames.append(dict(context=dict(mode=2,training_verified=True,network_checked=True,network_battle=False),
                           recording_playing=False,frame=i,source_frame=i,round=1,battle_instance=1,segment_key='t',
                           paused=i==0,build_label='test',players=[a,b],objects=dict(known=True,count=0)))
    return dict(trial=t,frames=frames)


class BlockTrials(unittest.TestCase):
    def compile(self,contact=8,waits=(16,29,42)):
        curriculum=dict(characters=dict(ingrid=dict(action_links={'615':dict(moves=['mk'])},
                                                     moves=[dict(id='mk',modern_routes=['中'])])))
        with tempfile.TemporaryDirectory() as directory:
            paths=[]
            for wait in waits:
                for response in (True,False):
                    path=Path(directory)/f'block-1000-{len(paths)}.json'
                    path.write_text(json.dumps(trial(wait,response,contact)))
                    paths.append(path)
            return compile_files(paths,'test',curriculum)

    def test_multiple_blocks_measure_from_latest_contact(self):
        profiles,audit=self.compile()
        self.assertFalse(audit['rejected'])
        self.assertFalse(audit['counter_verified'])
        self.assertEqual(len(profiles),1)
        p=profiles[0]
        self.assertEqual((p['blocked_action'],p['guard_elapsed'],p['observed_hits']),(639,19,[840]))
        self.assertEqual(p['opponent_ready_frame']-p['opponent_frame_min'],10)

    def test_equality_late_hit_miss_and_insufficient_repeats(self):
        for timing,status in ((10,'late'),(12,'late'),(None,'miss')):
            profiles,audit=self.compile(timing)
            self.assertFalse(profiles)
            self.assertEqual(audit['trials'][0]['result'],status)
        self.assertFalse(self.compile(waits=(16,29))[0])

    def test_context_gap_and_wrong_inputs_are_rejected(self):
        for key,value in [('source_frame',0),('recording_playing',True),('build_label','wrong')]:
            data=trial(16,True)
            data['frames'][5][key]=value
            with self.assertRaises(ValueError):
                inspect(data,'test')
        data=trial(16,True)
        data['frames'][40]['players'][0]['input_relative']=0
        with self.assertRaises(ValueError):
            inspect(data,'test')

    def test_held_guard_requires_a_blocked_delayed_response(self):
        from tools import defense_trials
        profiles,blocks=self.compile()
        with tempfile.TemporaryDirectory() as directory:
            paths=[]
            for wait in (16,29,42):
                for lag in (0,5):
                    d=trial(wait,True)
                    d['trial'].update(cover=8,lag=lag)
                    for i,r in enumerate(d['frames']):
                        j=i-wait-10-39
                        a,b=r['players']
                        if j>0:
                            a.update(input_absolute=128 if lag<j<=lag+2 else 0,input_relative=128 if lag<j<=lag+2 else 0)
                            a.update(action_frame=max(0,j-lag-1))
                        if lag and j>=8:
                            b.update(state_name='STAND' if j<10 else 'DEF',hp=10000,hitstun=0,hitstop=0,
                                     blockstun=0 if j<13 else 8)
                        if lag+3<j<=lag+43:
                            b.update(input_absolute=8,input_relative=8)
                    p=Path(directory)/f'defend-1000-{len(paths)}.json'
                    p.write_text(json.dumps(d))
                    paths.append(p)
            audit=defense_trials.compile_files(paths,'test',blocks,None)
            self.assertEqual(audit['rejected'],{})
            self.assertEqual(len(audit['pairs']),1)
            comparison=defense_trials.comparisons(audit,{'characters':{'10':{'name':'ken'}}}).decode('utf-8-sig')
            self.assertIn(',后,8,840,5,13,3,',comparison)
            defense_trials.attach(profiles,audit)
            self.assertNotIn('delayed_guard',profiles[0])
            audit['pairs'].append(dict(audit['pairs'][0],cover=10))
            defense_trials.attach(profiles,audit)
            self.assertEqual(profiles[0]['delayed_guard'],5)
            self.assertEqual(audit['pairs'][0]['profile'],profiles[0]['id'])
            self.assertFalse(defense_trials.compile_files(paths[:-1],'test',blocks,None)['pairs'])
            with self.assertRaises(ValueError):
                inspect(d,'test')

    def test_back_walk_miss_cannot_be_labeled_a_block(self):
        from tools.defense_trials import attach
        profiles=[dict(id='a'),dict(id='b')]
        audit=dict(pairs=[dict(profile='a',lag=6,cover=10),dict(profile='b',lag=7,cover=10)],
                   misses=[dict(profile=p,lag=6,cover=8) for p in ('a','b')])
        attach(profiles,audit)
        self.assertEqual(profiles,[dict(id='a',delay_test=[6,'miss','guard']),dict(id='b')])
