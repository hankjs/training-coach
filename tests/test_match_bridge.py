import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.match_bridge import BUILD, check_result, digest, literal, physical_input, run, select_trials


# Synthetic contract fixture. The end-to-end archive audit uses original training
# captures; this fixture verifies the program's failure and selection behavior.
def fixture(root):
    (root/'raw').mkdir()
    (root/'derived').mkdir()
    profile = dict(build=BUILD, id='spacing-a', kind='response', topic='spacing',
                   opponent_character=1, own_character=32, style='modern', opponent_style='classic',
                   own_facing_right=True, facing='toward', opponent_facing='toward',
                   own_state='FOOTWORK', opponent_state='FOOTWORK', opponent_phase='neutral', own_ready='free',
                   own_start_action_id=11, opponent_action_id=1, own_action_id=612,
                   option_id='fat:e31316946edd7b18a127556d', command='弱',
                   window_kind='none', distance_unit='native_x', range_method='bounded_context_test',
                   timing_method='measured_input_to_contact', input_frames=0, travel_frames=0, startup_frames=1,
                   objects_count=0, resources={}, expected_contact='hit', plan_scope='first_response_only',
                   observed_hits=[300],observed_frames=[1],
                   evidence=dict(level='game_verified', passed=True, id='fixture', source='local_game_test',
                                 recorded_at='2026-12-22', samples=3, test_id='synthetic'),
                   plan=dict(source='local_observed_recipe', build=BUILD, character=32, style='modern',
                             runtime_verified=True, steps=[dict(relative_mask=16,frames=2),dict(relative_mask=0,frames=1)]))
    for field,lo,hi in [('own_frame',15,25),('opponent_frame',170,200),('own_y',0,0),('opponent_y',0,0),
                        ('own_dx',0,0),('opponent_dx',0,0),('opponent_dy',0,0),('distance',1,2)]:
        profile[field+'_min']=lo;profile[field+'_max']=hi
    me = dict(character=32,style='modern',x=0,y=0,action_id=11,state_name='FOOTWORK',action_frame=15,
              facing_right=True,hitstop=0,hitstun=0,blockstun=0,action_total=96,hp=10000,drive=60000,
              input_absolute=0,input_relative=0)
    other = dict(me,character=1,style='classic',x=1.5,action_id=1,action_frame=180,facing_right=False)
    before=dict(frame=1,source_frame=100,segment_key='fixture',battle_instance=123,round=0,
                build_label=BUILD,context=dict(mode=2,network_checked=True,network_battle=False,training_verified=True),
                players=[me,other],objects=dict(known=True,count=0),paused=False)
    now=copy.deepcopy(before);now.update(frame=2,source_frame=101)
    hit=copy.deepcopy(now);hit.update(frame=3,source_frame=102)
    hit['players'][0].update(action_id=612,input_relative=16);hit['players'][1]['hp']=9700
    hold=copy.deepcopy(hit);hold.update(frame=4,source_frame=103)
    release=copy.deepcopy(hold);release.update(frame=5,source_frame=104);release['players'][0]['input_relative']=0
    source=dict(trial=dict(walk=1,wait=0,mask=16),frames=[before,now,hit,hold,release],summary=dict(hit=True))
    raw=json.dumps(source).encode();(root/'raw/fixture.json').write_bytes(raw)
    pack=dict(schema='footwork-coach.lesson-profiles.v1',profiles=[profile])
    audit=dict(accepted={profile['id']:[dict(file='fixture.json',sha256=digest(raw),distance=1.5,contact=1,source=100,walk=1,wait=0,observed_damage=300)]})
    (root/'derived/lesson_profiles.json').write_text(json.dumps(pack))
    (root/'derived/spacing-audit.json').write_text(json.dumps(audit))
    return pack,audit


class MatchBridgeTests(unittest.TestCase):
    def test_input_mapping_is_independent_and_directional(self):
        self.assertEqual(physical_input(132,True),72)
        self.assertEqual(physical_input(132,False),68)
        self.assertEqual(physical_input(264,True),132)
        self.assertEqual(physical_input(264,False),136)
        self.assertEqual(physical_input(0,True),0)
        with self.assertRaises(ValueError): physical_input(12,True)
        self.assertEqual(literal('引号"\n\\'),'"引号\\"\\010\\\\"')

    def test_source_checksum_and_hit_evidence_required(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);pack,audit=fixture(root)
            records=select_trials(root,pack,audit)
            self.assertEqual(records[0]['decision_source'],101)
            source=root/'raw/fixture.json';raw=source.read_bytes();source.write_bytes(raw+b' ')
            with self.assertRaisesRegex(ValueError,'SHA differs'):
                select_trials(root,pack,audit)
            data=json.loads(raw)
            for frame in data['frames'][2:]: frame['players'][1]['hp']=10000
            updated=json.dumps(data).encode();source.write_bytes(updated)
            audit['accepted']['spacing-a'][0]['sha256']=digest(updated)
            with self.assertRaisesRegex(ValueError,'hit did not resolve'):
                select_trials(root,pack,audit)

    def test_source_plan_duration_contact_and_observed_damage_are_bound(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);pack,audit=fixture(root)
            for field in ('contact','duration','release','damage','startup','truncated_plan'):
                with self.subTest(field=field):
                    trial_pack,trial_audit=copy.deepcopy(pack),copy.deepcopy(audit)
                    profile=trial_pack['profiles'][0]
                    if field=='contact': trial_audit['accepted']['spacing-a'][0]['contact']=2
                    elif field=='duration': profile['plan']['steps'][0]['frames']=3
                    elif field=='release': profile['plan']['steps'][1]['relative_mask']=128
                    elif field=='damage': profile['observed_hits']=[999]
                    elif field=='truncated_plan': profile['plan']['steps']=[dict(relative_mask=16,frames=1)]
                    else: profile['startup_frames']=2
                    with self.assertRaises(ValueError): select_trials(root,trial_pack,trial_audit)

    def test_alternative_contract_must_match_conditions_command_and_emitted_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);pack,audit=fixture(root)
            record=select_trials(root,pack,audit)[0]
            other=dict(pack['profiles'][0],id='spacing-b')
            variant=dict(case='base',facing_right=True,profile_id='spacing-b',command='弱',option_id=other['option_id'],
                         relative_masks=[16,16,0],delivered_masks=[16,16,0])
            check_result(record,variant,{'spacing-b':other})
            self.assertEqual(variant['selection'],'other_applicable_profile')
            with self.assertRaisesRegex(ValueError,'does not fit'):
                check_result(record,variant,{'spacing-b':dict(other,distance_min=3)})
            with self.assertRaisesRegex(ValueError,'command and delivered plan differ'):
                check_result(record,dict(variant,command='强'),{'spacing-b':other})
            with self.assertRaisesRegex(ValueError,'independent entry mapping'):
                check_result(record,dict(variant,delivered_masks=[128,16,0]),{'spacing-b':other})

    @unittest.skipUnless(shutil.which('luajit'),'LuaJIT required for bridge integration')
    def test_live_runtime_uses_verified_plan_in_both_slots_and_facings(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);fixture(root)
            report=run(root)
            self.assertEqual(report['source_records'],1)
            self.assertEqual(report['positive_cases'],4)
            self.assertEqual(report['negative_cases'],3)
            self.assertEqual(report['native_previous_positive_cases'],4)
            self.assertEqual(report['native_previous_counts'],{'same_source_profile':4})
            self.assertEqual(report['native_previous_negative_cases'],6)
            self.assertEqual(report['counts']['same_source_profile'],1)
            cases=report['records'][0]['cases']
            self.assertEqual([c['device'] for c in cases[:4]],[0,5,1,6])
            self.assertEqual([c['side'] for c in cases[:4]],[1,1,2,2])
            self.assertTrue(all(c['relative_masks']==[16,16,0] and c['delivered_masks']==[16,16,0] for c in cases[:4]))
            self.assertTrue(all(c['profile_id'] is None and c['selection']=='no_measured_profile' for c in cases[4:7]))
            for base,current in zip(cases[:4],cases[7:11],strict=True):
                self.assertEqual(current['case'],'native_previous_'+base['case'])
                self.assertEqual(current['activation_source'],101)
                self.assertEqual(current['first_response_source'],101)
                self.assertEqual(current['previous_position_source'],100)
                self.assertEqual(current['profile_id'],base['profile_id'])
                self.assertEqual(current['delivered_masks'],base['delivered_masks'])
                self.assertEqual(current['relative_masks'],base['relative_masks'])
                self.assertEqual(current['simulated_previous_positions'][current['side']-1],{'x':0,'y':0})
                self.assertEqual(current['observation_mode'],'simulated_native_pos_old')
            for case in cases[11:]:
                self.assertIsNone(case['profile_id'])
                self.assertEqual(case['selection'],'no_measured_profile')
                self.assertEqual(case['observation_mode'],'simulated_invalid_native_pos_old')
                self.assertTrue(case['relative_masks'])
            self.assertEqual(cases[11]['simulated_previous_positions'],[{'x':0,'y':0},{'y':0}])
            self.assertEqual(cases[12]['simulated_previous_positions'],[{'x':1,'y':0},{}])
            self.assertEqual(cases[-1]['activation_source'],101)
            self.assertEqual(cases[-1]['simulated_previous_positions'],[{'x':1,'y':0},{'x':1.5,'y':0}])


if __name__=='__main__':
    unittest.main()
