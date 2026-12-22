import unittest
from copy import deepcopy

from tools.match_execution import delivery, edges, motion_marker, MOTION


def trace(keys, native, starts):
    frames, samples = [], []
    for tick in range(26):
        action, state = starts.get(tick, (1, 'FOOTWORK'))
        player = dict(facing_right=True, hp=10000, action_id=action, state_name=state,
                      action_frame=0, input_absolute=native.get(tick, 0))
        row = dict(round=0, source=tick, players=[player, player.copy()])
        frames.append(row)
        samples.append(dict(row, decision=dict(relative_mask=keys.get(tick, 0))))
    return frames, samples


def motion_sample(row, marker='ken-walk-fwd', right=True):
    mask, command, own, other, distances = MOTION[marker]
    d=dict(relative_mask=mask,command=command,topic='spacing',reason='measured candidate',motion_id=marker)
    fields=('action_id','state_name','action_frame','input_relative')
    for player, pose, cid, style, facing, x in zip(row['players'],(own,other),(32,10),('modern','classic'),
                                                   (right,not right),(0,distances[0]*(1 if right else -1))):
        player.update(zip(fields,pose))
        player.update(character=cid,style=style,facing_right=facing,x=x,y=0,hitstop=0,hitstun=0,blockstun=0)
    row.update(decision=d,frame=row['source']+100,context=dict(mode=3,side=1,cpu_level=7,network_battle=False),
               objects=dict(known=True,count=0))
    row['hud']=dict(d,frame=row['frame'],age=0,right=right)
    return row


class ExecutionTests(unittest.TestCase):
    def test_motion_markers_are_bound_to_decision_and_hud_and_independent_of_start(self):
        frames,samples=trace({1:130},{4:130},{4:(640,'ATCK')})
        r=motion_sample(samples[1])
        edge=edges(frames,samples,1,3)[0]
        self.assertEqual('observed_start',edge['status'])
        self.assertEqual('recorded_motion_candidate',edge['motion']['status'])
        self.assertEqual('native_start_observed',edge['motion_chain'])
        for marker in MOTION:
            for right in (True,False):
                self.assertEqual('recorded_motion_candidate',motion_marker(motion_sample(deepcopy(r),marker,right),1)['status'])
        for target, field, value, expected in (
                ('decision','motion_id','unknown','motion_unresolved'),
                ('decision','motion_id','ken-walk-back','motion_conflict'),
                ('decision','relative_mask',256,'motion_conflict'),
                ('decision','command','弱','motion_conflict'),
                ('decision','profile_id','p','motion_conflict'),
                ('hud','motion_id','ken-walk-heavy','motion_conflict'),
                ('hud','age',1,'motion_conflict'),
                ('hud','right',False,'motion_conflict'),
                ('hud','frame',None,'motion_hud_unknown')):
            altered=deepcopy(r)
            altered[target][field]=value
            self.assertEqual(expected,motion_marker(altered,1)['status'])
        for value in (2,0,-MOTION['ken-walk-fwd'][4][0]):
            altered=deepcopy(r)
            altered['players'][1]['x']=value
            self.assertEqual('motion_conflict',motion_marker(altered,1)['status'])
        absent=dict(r,hud=None)
        self.assertEqual('motion_hud_unknown',motion_marker(absent,1)['status'])
        self.assertEqual('motion_conflict',motion_marker(dict(r,decision={}),1)['status'])
        bad_native=deepcopy(frames)
        bad_native[1]['players'][1]['hitstop']=10
        self.assertEqual('native_decision_conflict',edges(bad_native,samples,1,3)[0]['motion_chain'])
        bad_native=deepcopy(frames)
        bad_native[4]['players'][0]['action_frame']=5
        self.assertEqual('native_start_conflict',edges(bad_native,samples,1,3)[0]['motion_chain'])
        bad_native=deepcopy(frames)
        bad_native[3]['players'][0]['input_absolute']=130
        self.assertEqual('native_start_conflict',edges(bad_native,samples,1,3)[0]['motion_chain'])
        del bad_native[3]['players'][0]['input_absolute']
        self.assertEqual('native_start_unconfirmed',edges(bad_native,samples,1,3)[0]['motion_chain'])
        del bad_native[4]['players'][0]['input_absolute']
        unknown=edges(bad_native,samples,1,3)[0]
        self.assertIsNone(unknown['input_matched'])
        self.assertEqual('native_start_unconfirmed',unknown['motion_chain'])
        r['decision']['digital_mask']=128
        self.assertEqual('delivery_conflict',edges(frames,samples,1,3)[0]['motion_chain'])
        r['decision']['digital_mask']=66
        self.assertEqual('native_start_observed',edges(frames,samples,1,3)[0]['motion_chain'])
        r['decision']['motion_id']='unknown'
        edge=edges(frames,samples,1,3)[0]
        self.assertEqual('observed_start',edge['status'])
        self.assertEqual('motion_unresolved',edge['motion']['status'])

    def test_buffered_super_repress_is_not_double_counted(self):
        data = trace({1:288, 2:288, 4:288, 5:288}, {4:288, 5:288, 7:288, 8:288}, {9:(1201,'SUPER')})
        rows = edges(*data, 1, 3)
        self.assertEqual(['interrupted', 'observed_start'], [r['status'] for r in rows])
        self.assertEqual(5, rows[1]['delay'])

    def test_readback_alone_and_stale_action_are_not_starts(self):
        f, s = trace({1:130}, {4:130}, {3:(640,'ATCK'), 4:(640,'ATCK')})
        self.assertEqual('no_start_in_window', edges(f,s,1,3)[0]['status'])
        f[3]['players'][0]['action_id'] = 1
        f[4]['players'][0]['state_name'] = 'DAMAGE'
        self.assertEqual('no_start_in_window', edges(f,s,1,3)[0]['status'])
        f[4]['players'][0]['state_name'] = 'ATCK'
        self.assertEqual('observed_start', edges(f,s,1,3)[0]['status'])

    def test_direction_and_missing_prior_sample(self):
        f,s = trace({1:264}, {4:260}, {4:(674,'ATCK')})
        self.assertEqual('observed_start', edges(f,s,1,3)[0]['status'])
        self.assertEqual('edge_unknown', edges(f,s[1:],1,3)[0]['status'])
        self.assertEqual('input_mismatch', edges(f,s,2,2)[0]['status'])
        with self.assertRaises(ValueError):
            edges(f+f,s,1,3)

    def test_tech_needs_two_inputs_and_both_ukemi_actions(self):
        f,s = trace({1:144,2:144},{4:144,5:144},{1:(721,'HOLD'),4:(721,'HOLD'),5:(320,'UKEMI')})
        s[1]['decision']['profile_id']='throw-tech-3b9b78556eec-65df6bec74e8'
        for i in range(1,5):
            f[i]['players'][0].update(action_id=721,state_name='HOLD')
            f[i]['players'][1].update(action_id=720,state_name='CATCH',facing_right=False)
        self.assertEqual('no_tech_in_window', edges(f,s,1,3)[0]['status'])
        f[5]['players'][1].update(action_id=321,state_name='UKEMI')
        self.assertEqual('observed_tech', edges(f,s,1,3)[0]['status'])
        self.assertFalse(edges(f,s,1,3)[0]['second_decision_matches'])
        s[2]['decision'].update(s[1]['decision'])
        self.assertTrue(edges(f,s,1,3)[0]['second_decision_matches'])
        for i,side,key,value in [(4,0,'state_name','DAMAGE'),(5,1,'action_frame',3)]:
            player=f[i]['players'][side]
            old,player[key]=player[key],value
            self.assertEqual('no_tech_in_window',edges(f,s,1,3)[0]['status'])
            player[key]=old
        f[1]['players'][0]['facing_right']=False
        f[1]['players'][1]['facing_right']=True
        self.assertEqual('unmapped', edges(f,s,1,3)[0]['status'])
        for i in (1,2):
            s[i]['decision']['profile_id']='throw-tech-e282b922e360-cb6d65bef273'
        self.assertEqual('observed_tech',edges(f,s,1,3)[0]['status'])
        f[5]['players'][0]['input_absolute']=0
        self.assertEqual('input_mismatch', edges(f,s,1,3)[0]['status'])

    def test_hook_is_separate_from_readback(self):
        row = dict(decision=dict(digital_mask=80,relative_mask=144), context=dict(side=1,device=0),
                   players=[dict(facing_right=True),{}])
        self.assertEqual('unknown', delivery(row))
        v = dict(device=0,layer=88,raw_mask=0, output_mask=80, replaced=True)
        row['ingress'] = dict(calls=2, values=[v])
        self.assertEqual('injected', delivery(row))
        row['ingress']['values'].append(dict(v,raw_mask=80,replaced=False))
        self.assertEqual('disagreement', delivery(row))
        for bad in (dict(v,device=1), dict(v,layer=0)):
            row['ingress']['values']=[bad]
            self.assertEqual('disagreement', delivery(row))
        row['ingress']['values']=[None]
        self.assertEqual('unknown', delivery(row))
        row['decision']['digital_mask']=0
        row['ingress']['values']=[dict(v,output_mask=0,replaced=False)]
        self.assertEqual('disagreement', delivery(row))
        row['decision']['relative_mask']=0
        self.assertEqual('neutral_passthrough', delivery(row))
