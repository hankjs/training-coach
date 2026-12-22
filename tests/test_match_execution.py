import unittest
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.match_execution import (delivery, edges, motion_marker, MOTION, NormalMappings,
                                   relative_readback, segmented_readback)
from tools.cpu_match_audit import BUILD, expected_absolute


def trace(keys, native, starts):
    frames, samples = [], []
    for tick in range(26):
        action, state = starts.get(tick, (1, 'FOOTWORK'))
        player = dict(facing_right=True, hp=10000, action_id=action, state_name=state,
                      character=32,style='modern',action_frame=0, input_absolute=native.get(tick, 0))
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


def mapping_fixture(root, character=1, style='classic', command='2+LP', mask=18, action=622):
    group = dict(character=character, style=style, command=command, jump_direction=None,
                 mask_action_pairs=[[mask,action]], consistent=True, reference_conflict=False,
                 observations=[dict(character=character,style=style,command=command,jump_direction=None,
                                    relative_mask=mask,action=action,slot=2,facing_right=False,before_state='SIT',
                                    absolute_mask=expected_absolute(mask,False),file='training.json',sha256='a'*64,
                                    source_frame=15,segments=[dict(action_id=action,first=0,last=5)])])
    path = root/'normal-mapping.json'
    path.write_text(json.dumps(dict(build=BUILD,candidate_groups=1,motion_index_version='index',mappings=[group])))
    return path


class ExecutionTests(unittest.TestCase):
    def test_segmented_readback_splits_only_decision_gaps_and_rounds(self):
        frames, samples = trace({1:130,4:256,13:130,16:256},
                                {4:130,7:256,17:130,20:256},
                                {4:(640,'ATCK'),7:(618,'ATCK'),17:(640,'ATCK'),20:(618,'ATCK')})
        selected = [r for r in samples if r['source'] <= 8 or 12 <= r['source'] <= 20]
        # A new round with identical source numbers cannot share decisions.
        frames += [dict(deepcopy(r), round=1) for r in frames[:12]]
        selected += [dict(deepcopy(r), round=1) for r in selected[:9]]
        global_rows = edges(frames, selected, 1, 3)
        original = deepcopy(global_rows)
        result = segmented_readback(frames, selected, 1, 3, global_rows)
        self.assertEqual(original, global_rows)
        segs = result['segments']
        self.assertEqual([(0,0,8),(0,12,20),(1,0,8)],
                         [(s['round'],s['first_source'],s['last_source']) for s in segs])
        self.assertEqual([3,4,3], [s['unique_exact_offset'] for s in segs])
        self.assertEqual([4,4,4], [s['comparable_transitions'] for s in segs])
        self.assertEqual('different_from_global', segs[1]['status'])
        self.assertEqual({'observed_start':2},result['supplemental_counts'])
        for pair, source in zip(segs[1]['supplemental_mismatch_edges'], (13,16)):
            self.assertEqual('input_mismatch', pair['global_edge']['status'])
            self.assertEqual(source, pair['global_edge']['source'])
            self.assertEqual(('observed_start',source+4,4),
                             tuple(pair['segment_edge'][k] for k in ('status','start','delay')))
        self.assertEqual([], segs[0]['supplemental_mismatch_edges'])

    def test_segmented_readback_requires_common_native_transitions_and_sufficient_evidence(self):
        frames, samples = trace({1:130,4:256}, {4:130,7:256}, {})
        samples = samples[:6]
        # Missing native source 8 removes two transitions from the entire
        # offset comparison, regardless of which candidate would match there.
        frames = [r for r in frames if r['source'] != 8]
        result = segmented_readback(frames, samples, 1, 3, edges(frames, samples, 1, 3))['segments'][0]
        self.assertEqual(4, result['transitions'])
        self.assertEqual(2, result['comparable_transitions'])
        self.assertEqual({2}, {record['compared'] for record in result['offsets'].values()})
        self.assertEqual('insufficient_transitions',result['status'])
        self.assertIsNone(result['unique_exact_offset'])
        self.assertEqual([],result['supplemental_mismatch_edges'])
        no_previous = segmented_readback(frames,samples[1:2],1,3,[])['segments'][0]
        self.assertEqual(0,no_previous['transitions'])
        self.assertEqual([],no_previous['full_match_offsets'])
        with self.assertRaises(ValueError):
            segmented_readback(frames + frames, samples, 1, 3, [])

    def test_segmented_readback_preserves_absolute_facing_changes_and_ambiguous_offsets(self):
        frames, samples = trace({i:4 for i in range(10)}, {}, {})
        for i in range(10):
            # Decision-facing switches produce native absolute changes even
            # though the emitted relative direction does not change.
            samples[i]['players'][0]['facing_right'] = i % 3 != 0
            frames[i]['players'][0]['input_absolute'] = 4 if i % 3 == 0 else 8
        seg = segmented_readback(frames,samples[:9],1,0,[])['segments'][0]
        self.assertEqual(5,seg['transitions'])
        self.assertEqual(0,seg['unique_exact_offset'])
        # Every decision change is separated enough that either offset reads
        # the expected key. No unique timing can be inferred.
        frames, samples = trace({2:130,3:130,8:256,9:256},
                               {4:130,5:130,6:130,10:256,11:256,12:256}, {})
        seg = segmented_readback(frames,samples[:12],1,2,[])['segments'][0]
        self.assertIsNone(seg['unique_exact_offset'])
        self.assertEqual('ambiguous_exact_offsets',seg['status'])
        self.assertEqual([3,4],seg['full_match_offsets'])
        frames, samples = trace({1:130,4:256}, {}, {})
        seg = segmented_readback(frames,samples[:8],1,3,[])['segments'][0]
        self.assertEqual(4,seg['comparable_transitions'])
        self.assertEqual('no_exact_offset',seg['status'])
        self.assertIsNone(seg['unique_exact_offset'])

    def test_relative_readback_observes_facing_and_direction_independently(self):
        identity=dict(side=2,player=dict(id=1,style=0),cpu=dict(id=10,style=0))
        frames=[]
        for tick in range(14):
            opponent=dict(character=10,style='classic',facing_right=False)
            own=dict(character=1,style='classic',facing_right=True,input_absolute=0,input_relative=0)
            frames.append(dict(round=0,source=tick,players=[opponent,own]))
        samples=[dict(deepcopy(frames[t]),decision=dict(relative_mask=mask,command='test'))
                 for t,mask in [(1,4),(2,4),(3,20),(4,4),(5,4),(6,4),(7,4),(8,4),(12,4)]]
        # Offset 2 is supplied by the independent transition calibration. The
        # readback facing and native relative bits can disagree independently.
        for t,values in [(3,dict(input_absolute=8,input_relative=8)),
                         (4,dict(input_absolute=8,input_relative=8)),
                         (5,dict(input_absolute=24,input_relative=24,facing_right=False)),
                         (6,dict(input_absolute=4,input_relative=4)),
                         (7,dict(input_absolute=8,input_relative=4)),
                         (8,dict(input_absolute=8,input_relative=None)),
                         (9,dict(input_absolute=8,input_relative=0)),
                         (10,dict(input_absolute=8,input_relative=8))]:
            frames[t]['players'][1].update(values)
        # Changing only the opponent identity invalidates the entire readback.
        frames[10]['players'][0]['style']='modern'
        # The same source number in the next round cannot serve as the tail.
        frames.append(dict(deepcopy(frames[0]),round=1,source=14))
        samples[4]['players'][1]['facing_right']=False
        # tick 5 has facing False on the same-clock native sample because of
        # the earlier decision arriving there. Update its emitted direction to
        # make that binding explicit, and leave readback absolute mismatched.
        samples[4]['decision']['relative_mask']=8
        result=relative_readback(frames,samples,identity,2)
        counts=result['counts']
        self.assertEqual(9,counts['decision_frames'])
        self.assertEqual(1,counts['missing_readback_native_frame'])
        self.assertEqual(1,counts['readback_identity_conflict'])
        self.assertEqual(7,counts['absolute_compared'])
        self.assertEqual(6,counts['absolute_matched'])
        self.assertEqual(6,counts['relative_compared'])
        self.assertEqual(1,counts['relative_matched'])
        self.assertEqual(5,counts['absolute_match_relative_mismatched'])
        self.assertEqual(4,counts['absolute_match_relative_left_right_only'])
        self.assertEqual({'left_right_only:rl_dir_unchanged:pure_direction':2,
                          'left_right_only:rl_dir_changed:attack':1,
                          'left_right_only:rl_dir_changed:pure_direction':1,
                          'other_relative_difference:rl_dir_unchanged:pure_direction':1},result['mismatch_types'])
        first=result['mismatch_segments'][0]
        self.assertEqual((2,1,2),(first['frames'],first['first']['source'],first['last']['source']))
        altered=deepcopy(samples)
        altered[0]['players'][1]['facing_right']=False
        self.assertEqual(1,relative_readback(frames,altered,identity,2)['counts']['decision_rl_dir_conflict'])

    def test_mapping_binds_command_and_live_native_actor_at_observed_offset(self):
        with TemporaryDirectory() as directory:
            mappings = NormalMappings(mapping_fixture(Path(directory)))
            frames,samples=trace({1:18},{5:18},{5:(622,'ATCK')})
            for row in frames:
                row['players'][0].update(character=1,style='classic',y=0,
                                         input_relative=row['players'][0]['input_absolute'])
            samples[1]['decision']['command']='2LP'
            candidate=edges(frames,samples,1,4,mappings)[0]
            self.assertEqual('observed_start',candidate['status'])
            self.assertEqual((622,4,5),(candidate['expected'],candidate['delay'],candidate['start']))
            self.assertEqual(622,candidate['normal_mapping']['observations'][0]['segments'][0]['action_id'])
            self.assertEqual('2+LP',candidate['normal_mapping']['command'])
            self.assertFalse(candidate['normal_mapping']['exact_slot_and_facing'])
            self.assertEqual('a'*64,candidate['normal_mapping']['observations'][0]['sha256'])
            self.assertEqual('unmapped',edges(frames,samples,1,4)[0]['status'])
            self.assertEqual('input_mismatch',edges(frames,samples,1,3,mappings)[0]['status'])
            samples[1]['decision']['command']='LP'
            self.assertEqual('unmapped',edges(frames,samples,1,4,mappings)[0]['status'])
            samples[1]['decision'].update(command='2+LP',relative_mask=130)
            frames[5]['players'][0].update(input_absolute=130,input_relative=130)
            self.assertEqual('command_mask_conflict',edges(frames,samples,1,4,mappings)[0]['status'])
            samples[1]['decision']['relative_mask']=18
            frames[5]['players'][0].update(input_absolute=18,input_relative=18,action_id=635)
            self.assertEqual('no_start_in_window',edges(frames,samples,1,4,mappings)[0]['status'])
            frames[5]['players'][0]['action_id']=622
            for row in frames:
                row['players'][0]['style']='modern'
            samples[1]['decision']['command']='2+弱'
            unknown = edges(frames,samples,1,4,mappings)[0]
            self.assertEqual('unmapped',unknown['status'])
            self.assertTrue(unknown['input_matched'])
            self.assertIsNone(unknown['expected'])

    def test_direct_start_needs_fresh_edge_pose_and_same_clock(self):
        with TemporaryDirectory() as directory:
            mappings=NormalMappings(mapping_fixture(Path(directory),command='6+LP',mask=20))
            frames,samples=trace({1:20},{3:24},{3:(622,'ATCK')})
            for row in frames:
                row['players'][0].update(character=1,style='classic',y=0,input_relative=20 if row['source']==3 else 0)
            samples[1]['decision']['command']='6+LP'
            self.assertEqual('observed_start',edges(frames,samples,1,2,mappings)[0]['status'])
            for tick, field, value, expected in (
                    (2,'input_absolute',24,'native_edge_conflict'),
                    (3,'input_relative',24,'native_edge_conflict'),
                    (3,'facing_right',False,'native_actor_conflict'),
                    (2,'state_name','DUCK_WALK','observed_start'),
                    (2,'y',1,'native_pose_conflict'),
                    (3,'action_frame',1,'no_start_in_window')):
                altered=deepcopy(frames)
                altered[tick]['players'][0][field]=value
                self.assertEqual(expected,edges(altered,samples,1,2,mappings)[0]['status'])
            altered=deepcopy(frames)
            altered[1]['players'][1]['action_id']=2
            self.assertEqual('native_decision_conflict',edges(altered,samples,1,2,mappings)[0]['status'])

    def test_mapping_rejects_build_or_observation_mismatch(self):
        with TemporaryDirectory() as directory:
            path=mapping_fixture(Path(directory))
            data=json.loads(path.read_bytes())
            data['mappings'][0]['observations'][0]['character']=2
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'observation differs'):
                NormalMappings(path)
            data['build']='wrong'
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'build differs'):
                NormalMappings(path)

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
