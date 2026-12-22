import unittest
from tools.archive_io import digest, encode
from tools.match_coverage import bound_profiles, summarize, PROFILE_FILE, TECH
from tools.cpu_match_audit import BUILD
from tests.test_match_execution import motion_sample


def sample(t):
    player = dict(hitstop=0,hitstun=0,blockstun=0,y=0,action_frame=3,state_name='WALK')
    return dict(round=0,source=t,players=[dict(player,x=2,action_id=13),dict(player,x=0,action_id=9)],
                decision=dict(command='前走',topic='spacing',relative_mask=4))


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(build=BUILD,own_character=32,opponent_character=10,style='modern',kind='response',
                      own_start_action_id=9,own_state='WALK',opponent_action_id=13,opponent_state='WALK',
                      distance_min=1.9,distance_max=2,id='p',resources={})
        self.raw = encode({'profiles':[self.p]}).encode()
        stored = self.p.copy()
        del stored['resources']
        pack = dict(total=1,matching=1,selected_ids={'p':stored})
        self.item = dict(identity=dict(player=dict(id=32,style=1),cpu=dict(id=10)),
                         capture_status=dict(consistent=True,closed=True,status=dict(profile_pack=pack)),
                         capture_command=dict(files={PROFILE_FILE:digest(self.raw)}))

    def test_bound_inventory_and_absent_instrumentation(self):
        self.assertEqual({'p':self.p},bound_profiles(self.item,self.raw))
        with self.assertRaises(ValueError):
            bound_profiles(self.item,self.raw+b' ')
        self.item['capture_status']['consistent']=False
        self.assertIsNone(bound_profiles(self.item,self.raw))
        self.assertEqual({'inventory_unknown':1},summarize([sample(1)],2,None)['conditions'])

    def test_altered_loaded_data_fails(self):
        self.item['capture_status']['status']['profile_pack']['selected_ids']['p']['distance_max']=3
        with self.assertRaises(ValueError):
            bound_profiles(self.item,self.raw)

    def test_conditions_are_not_selections(self):
        samples=[sample(n) for n in (1,2,3,7,8)]
        samples[1]['players'][0]['x']=3
        samples[2]['players'][0]['hitstop']=1
        samples[3]['decision']['profile_id']=TECH[False]
        samples[4]['decision']['profile_id']='p'
        r=summarize(samples,2,{'p':self.p})
        self.assertEqual({'pair_and_distance_only':4,'outside_distance':1},r['conditions'])
        self.assertEqual({'no_profile_id':3,'loaded_profile':1,'training_rule':1},r['selections'])
        self.assertEqual(2,r['neutral_pairs'][0]['runs'])
        self.assertEqual(4,r['neutral_pairs'][0]['frames'])
        self.assertEqual({'no_action_state_pair':5},summarize(samples,1,{'p':self.p})['conditions'])

    def test_run_breaks_at_round_change_and_clock_gap(self):
        samples=[sample(n)for n in (1,2,3,5)]
        for s in samples[2:]:
            s['round']=1
        samples[0]['hud']=dict(samples[0]['decision'])
        samples[1]['hud']=dict(command='wrong')
        r=summarize(samples,2,{})
        self.assertEqual(3,r['neutral_pairs'][0]['runs'])
        self.assertEqual({'same':1,'different':1,'unknown':2},r['hud_fields'])

    def test_mismatched_opponent_style(self):
        self.p['opponent_style']='classic'
        s=sample(1)
        s['players'][0]['style']='modern'
        self.assertEqual({'no_action_state_pair':1},summarize([s],2,{'p':self.p})['conditions'])

    def test_motion_is_distinct_from_profile_selection_and_hud_conflicts_are_retained(self):
        rows=[motion_sample(sample(t)) for t in range(5)]
        rows[1]['decision']['profile_id']='p'
        rows[1]['hud']['profile_id']='p'
        rows[2]['decision']['motion_id']='unrecognised'
        rows[3]['hud']=None
        del rows[4]['decision']['motion_id']
        r=summarize(rows,1,{'p':self.p})
        self.assertEqual(dict(recorded_motion_candidate=1,motion_conflict=2,motion_unresolved=1,motion_hud_unknown=1),
                         r['selections'])
        self.assertEqual({'same':2,'different':2,'unknown':1},r['hud_fields'])
        self.assertEqual(list(range(5)),[e['source'] for e in r['events']])
        self.assertEqual('ken-walk-fwd',r['events'][0]['motion']['motion_id'])

    def test_each_chunk_must_agree_with_receipt(self):
        from tools.match_coverage import check_chunks
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            data=b'{"profile_pack":{"total":0}}'
            (root/'part.json').write_bytes(data)
            with self.assertRaises(ValueError):
                check_chunks(root,[dict(file='part.json',sha256=digest(data))],self.item['capture_status'])
