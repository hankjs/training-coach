import unittest

from tools.match_contacts import classify, intervals, summarize, trace
from tools.match_execution import edges as execution_edges
from tests.test_match_execution import motion_sample


def player(action=1, action_frame=0, state='FOOTWORK', **kwargs):
    p=dict(action_id=action,action_frame=action_frame,state_name=state,hp=10000,hitstun=0,blockstun=0,hitstop=0,
           x=0,y=0,character=32,style='modern',facing_right=True,input_relative=0,input_absolute=0)
    return dict(p,**kwargs)


def row(source, me=None, other=None, round=0):
    return dict(source=source,round=round,_loc=dict(file='fixture.json',collection='frames',source=source,round=round),
                players=[me or player(),other or player(character=10,style='classic')])


def contact_source(events):
    return [(e['at']['location']['source'],e['target_side'],e['kind'],e.get('contact_ordinal')) for e in events]


class MatchContactsTests(unittest.TestCase):
    def test_contact_lua_stun_evidence_instead_of_health_alone(self):
        old=player()
        self.assertEqual(classify(player(hp=9000),old),'damage_unknown')
        self.assertEqual(classify(player(hitstun=15),old),'hit')
        self.assertEqual(classify(player(blockstun=15),old),'block')
        self.assertEqual(classify(player(hitstun=15,blockstun=15),old),'damage_unknown')
        self.assertEqual(classify(player(hp=9000,hitstun=5),player(hitstun=6)),'hit')
        self.assertEqual(classify(player(hp=9000,blockstun=5),player(blockstun=6)),'block')
        self.assertIsNone(classify(player(hitstun=5,blockstun=4),player(blockstun=5)))
        self.assertIsNone(classify(player(hp=10000,hitstun=5),player(hp=9000,hitstun=6)))

    def test_first_and_later_contacts_both_targets_and_exit_damage(self):
        frames=[row(10),
                row(11,player(618,0,'ATCK'),player(hp=9700,hitstun=9)),
                row(12,player(618,1,'ATCK',hp=9800),player(hp=9700,hitstun=8)),
                row(13,player(618,2,'ATCK',hp=9800),player(hp=9500,hitstun=15)),
                row(14,player(618,2,'ATCK',hp=9800),player(hp=9500,hitstun=15)),
                row(15,player(210,0,'DAMAGE',hp=9100,hitstun=16),player(hp=9500,hitstun=14)),
                row(16,player(210,1,'DAMAGE',hp=9100),player(hp=9000,hitstun=20))]
        out=trace(frames,1,1,set())
        self.assertEqual(out['frames_checked'],4)
        self.assertEqual(contact_source(out['observations']),[(11,2,'hit',1),(12,1,'damage_unknown',1),(13,2,'hit',2)])
        self.assertEqual(out['first_contact_by_target'][2]['source'],11)
        self.assertEqual(out['observations'][0]['phase'],'start_frame')
        self.assertEqual(out['termination']['reason'],'entered_damage_state')
        self.assertEqual(contact_source(out['termination']['exit_observations']),[(15,1,'hit',None)])
        self.assertEqual(out['termination']['exit_observations'][0]['hp_loss'],700)
        self.assertEqual(out['last_in_action']['location']['source'],14)

    def test_same_action_restart_and_round_or_clock_boundary_do_not_leak(self):
        frames=[row(10),row(11,player(640,0,'ATCK')),row(12,player(640,4,'ATCK')),
                row(13,player(640,0,'ATCK')),row(14,player(640,1,'ATCK'),player(hitstun=14,hp=9700))]
        a=trace(frames,1,1,set());b=trace(frames,3,1,set())
        self.assertEqual(a['termination']['reason'],'same_action_restart')
        self.assertEqual(a['observations'],[])
        self.assertEqual(contact_source(b['observations']),[(14,2,'hit',1)])
        for next_frame,reason in [(row(14,player(640,5,'ATCK'),player(hp=9000,hitstun=12)),'native_frame_gap'),
                                  (row(1,player(),player(hp=10000),round=1),'round_boundary')]:
            ended=trace(frames[:3]+[next_frame],1,1,{(0,12)})
            self.assertEqual(ended['termination']['reason'],reason)
            self.assertEqual(ended['termination']['exit_observations'],[])
        self.assertEqual(trace(frames[:3],1,1,{(0,12)})['termination']['reason'],'round_terminal')

    def test_next_attack_and_held_state_are_observations_not_cancels_or_hits(self):
        frames=[row(10),row(11,player(1201,0,'SUPER')),row(12,player(1201,1,'SUPER'))]
        out=trace(frames+[row(13,player(1202,0,'SUPER'))],1,1,set())
        self.assertEqual(out['termination']['reason'],'next_attack_action')
        self.assertEqual(out['observations'],[])
        self.assertEqual(out['termination']['exit_observations'],[])
        held=trace(frames+[row(13,player(721,0,'HOLD'))],1,1,set())
        self.assertEqual(held['termination']['reason'],'entered_hold_state')
        self.assertEqual(held['termination']['exit_observations'],[])

    def test_confirmed_start_preserves_decision_and_readback_and_deduplicates(self):
        frames=[row(10),row(11),row(12,player(input_absolute=130)),
                row(13,player(640,0,'ATCK',input_absolute=130)),row(14,player(640,1,'ATCK'),player(hitstun=14,hp=9500))]
        samples=[dict(row(10),decision=dict(relative_mask=130)),dict(row(11),decision=dict(relative_mask=130))]
        edges=[dict(round=0,start=13,source=10,readback_source=12,mask=130,expected=640,status='observed_start',input_matched=True),
               dict(round=0,start=13,source=11,readback_source=13,mask=130,expected=640,status='observed_start',input_matched=True),
               dict(round=0,start=14,source=12,status='no_start_in_window')]
        chains=intervals(frames,samples,edges,1)
        self.assertEqual(len(chains),1)
        self.assertEqual([e['decision_location']['source'] for e in chains[0]['linked_decisions']],[10,11])
        self.assertEqual([e['native_at_decision']['location']['source'] for e in chains[0]['linked_decisions']],[10,11])
        self.assertEqual([e['native_readback']['location']['source'] for e in chains[0]['linked_decisions']],[12,13])
        self.assertEqual(summarize(chains)['target_contacts'],{'2:hit':1})
        self.assertEqual(summarize(chains)['linked_starts'],2)
        with self.assertRaisesRegex(ValueError,'fresh action start'):
            intervals(frames,samples,[dict(edges[0],start=14)],1)
        with self.assertRaisesRegex(ValueError,'readback differs'):
            intervals(frames,samples,[dict(edges[0],readback_source=11)],1)
        wrong_samples=[dict(samples[0],players=[player(action=2),samples[0]['players'][1]]),samples[1]]
        with self.assertRaisesRegex(ValueError,'same-clock decision and native action differ'):
            intervals(frames,wrong_samples,edges,1)

    def test_side_two_and_zero_offset_and_hp_heal_do_not_invent_contact(self):
        frames=[row(10),row(11,other=player(612,0,'ATCK',input_absolute=16)),
                row(12,me=player(hp=10100),other=player(612,1,'ATCK'))]
        samples=[dict(frames[1],decision=dict(relative_mask=16))]
        edge=dict(round=0,source=11,start=11,readback_source=11,mask=16,expected=612,status='observed_start',input_matched=True)
        chain=intervals(frames,samples,[edge],2)[0]
        self.assertEqual(contact_source(chain['observations']),[(12,1,None,None)])
        self.assertEqual(chain['observations'][0]['hp_loss'],-100)
        self.assertEqual(summarize([chain])['intervals_with_contact'],0)
        self.assertEqual(summarize([chain])['observed_interval_hp_gain'],{1:100})

    def test_motion_candidate_survives_native_start_and_contact_without_promoting_conflicting_label(self):
        frames=[row(9),row(10),row(11),row(12),row(13,player(640,0,'ATCK',input_absolute=130)),
                row(14,player(640,1,'ATCK'),player(hitstun=14,hp=9500))]
        samples=[dict(frames[0],decision=dict(relative_mask=10)),motion_sample(dict(frames[1]))]
        links=execution_edges(frames,samples,1,3)
        chains=intervals(frames,samples,links,1)
        self.assertEqual('recorded_motion_candidate',chains[0]['linked_decisions'][0]['motion']['status'])
        self.assertEqual('ken-walk-fwd',chains[0]['linked_decisions'][0]['hud']['motion_id'])
        self.assertEqual({'ken-walk-fwd':1},summarize(chains)['motion_candidate_intervals'])
        self.assertEqual({'ken-walk-fwd:2:hit':1},summarize(chains)['motion_candidate_target_contacts'])
        samples[1]['hud']['motion_id']='ken-walk-back'
        with self.assertRaisesRegex(ValueError,'motion marker differs'):
            intervals(frames,samples,links,1)
        chains=intervals(frames,samples,execution_edges(frames,samples,1,3),1)
        self.assertEqual({'motion_conflict':1},summarize(chains)['motion_linked_decisions'])
        self.assertEqual({},summarize(chains)['motion_candidate_target_contacts'])
        self.assertEqual({'2:hit':1},summarize(chains)['target_contacts'])


if __name__=='__main__':
    unittest.main()
