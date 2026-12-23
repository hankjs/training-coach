import unittest
from tools.passive_audit import summarize


class PassiveTests(unittest.TestCase):
    def setUp(self):
        a=dict(character=32,style='modern',x=-1.5,y=0,facing_right=True,input_relative=0,
               input_absolute=0,action_id=1,action_frame=1,state_name='FOOTWORK',
               hp=10000,drive=60000,super=0,hitstop=0,hitstun=0,blockstun=0)
        b=dict(a,character=10,style='classic',x=1.5,facing_right=False)
        context=dict(mode=2,training_verified=True,network_checked=True,network_battle=False)
        self.clip=dict(trial=dict(kind='passive'),frames=[
            dict(context=context,players=[a.copy(),b.copy()],paused=False,source_frame=45+i,frame=i,
                 build_label='B',battle_instance=1,round=1,segment_key='a',recording_playing=False)
            for i in range(600)])

    def test_observe_damage_not_round(self):
        self.clip['frames'][10]['players'][0].update(hp=9400,hitstun=10)
        info=summarize(self.clip,'B')
        self.assertEqual(info['contacts'][0]['damage'],600)
        self.assertEqual(len(info['transitions']),1)
        self.assertNotIn('winner',info)

    def test_damage_reaction_uses_adapter_state_name(self):
        self.clip['frames'][11]['players'][0].update(hp=9700,hitstop=5,state_name='DAMAGE')
        self.assertEqual(summarize(self.clip,'B')['contacts'][0]['kind'],'damage_reaction')

    def test_input_invalidates_passive_clip(self):
        self.clip['frames'][10]['players'][0]['input_absolute']=4
        with self.assertRaises(ValueError):
            summarize(self.clip,'B')

    def test_source_gap_invalidates_clip(self):
        self.clip['frames'][100]['source_frame']+=1
        with self.assertRaises(ValueError):
            summarize(self.clip,'B')
