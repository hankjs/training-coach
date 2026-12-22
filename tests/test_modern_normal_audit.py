import gzip
import json
from pathlib import Path
import tempfile
import unittest

from tools.archive_io import digest
from tools.modern_normal_audit import BUILD, extend, observe, verified_modern


def sample():
    rows = []
    for i, mask in enumerate((0, 0, 18, 18, 0, 0, 0, 0)):
        strike = [dict(type_flag=1,left=1.25,right=1.75,bottom=0,top=.75)] if i==4 else []
        actor = dict(character=1,style='modern',input_absolute=mask,input_relative=mask,
                     state_name='ATCK' if i>=2 else 'FOOTWORK',action_id=635 if i>=2 else 1,
                     action_frame=max(0,i-2),x=1,y=0,facing_right=True,hitstop=0,hitstun=0,blockstun=0,
                     boxes=dict(complete=True, errors=0, strike=strike))
        foe = dict(character=10,style='classic',input_absolute=0,input_relative=0,facing_right=False,hitstop=0,hitstun=0,blockstun=0)
        rows.append(dict(frame=i,source_frame=12+i,battle_instance=2,round=0,segment_key='training',
                         build_label=BUILD,players=[actor,foe],paused=i==0,recording_playing=False,
                         objects=dict(known=True,count=0),context=dict(mode=2,training_verified=True,
                                                                     network_checked=True,network_battle=False)))
    return dict(summary=dict(status='completed'),trial=dict(command=[[18,2],[0,1]],slot=1,wait=1,total=4,tail=0,
        steps=[dict(frames=n,relative_mask=m) for m,n in ((0,1),(18,2),(0,1),(0,0))]),frames=rows)


class ModernNormalTests(unittest.TestCase):
    def test_two_tick_press_and_origin_relative_geometry(self):
        result = observe(sample(),1,18)
        self.assertEqual((result['action'],result['first_strike_frame'],result['strike_action']), (635,2,635))
        self.assertEqual(result['rectangles'], [[.25,.75,0,.75]])
        self.assertEqual(result['command'], '2+L')

    def test_wrong_context_clock_binding_or_first_strike_rejected(self):
        for path,value in [
                (('context','network_battle'),True), (('context','training_verified'),False),
                (('source_frame',),200), (('paused',),True), (('battle_instance',),3),
                (('players',0,'style'),'classic'), (('players',0,'character'),2),
                (('players',0,'facing_right'),False), (('players',0,'input_relative'),0),
                (('players',0,'action_frame'),4), (('players',0,'action_id'),-1),
                (('players',1,'input_relative'),16), (('players',0,'boxes','strike'),False),
                (('players',0,'boxes','complete'),False), (('players',1,'input_absolute'),2)]:
            with self.subTest(path=path):
                d = sample()
                obj = d['frames'][3]
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                with self.assertRaises(ValueError):
                    observe(d,1,18)

    def test_segment_evidence_requires_a_clean_observed_end(self):
        data = sample()
        self.assertEqual(observe(data,1,18)['segments'], [])
        for frame in data['frames'][4:7]:
            frame['players'][0]['action_id'] = 636
        data['frames'][7]['players'][0]['state_name'] = 'FOOTWORK'
        self.assertEqual(observe(data,1,18)['segments'],
                         [dict(action_id=635,first=0,last=1),dict(action_id=636,first=2,last=4)])
        for state in (None, 'DAMAGE', 'HOLD'):
            data['frames'][7]['players'][0]['state_name'] = state
            self.assertEqual(observe(data,1,18)['segments'], [])
        data['frames'][7]['players'][0]['state_name'] = 'STAND'
        data['frames'][6]['players'][1]['facing_right'] = None
        self.assertEqual(observe(data,1,18)['segments'], [])
        data['frames'][6]['players'][1]['facing_right'] = False
        data['frames'][5]['players'][0]['hitstop'] = 1
        self.assertEqual(observe(data,1,18)['segments'], [])

    def test_contact_must_be_a_verified_first_strike_and_never_a_clean_trace(self):
        data = sample()
        for frame in data['frames']:
            for player in frame['players']:
                player['hp'] = 10000
        data['frames'][7]['players'][0]['state_name'] = 'STAND'
        actor,foe = data['frames'][4]['players']
        actor['hitstop'] = foe['hitstop'] = 11
        foe.update(state_name='DAMAGE',hitstun=22)
        with self.assertRaisesRegex(ValueError,'damage'):
            observe(data,1,18)
        foe['hp'] -= 700
        result = observe(data,1,18)
        self.assertEqual(result['first_hit_damage'],700)
        self.assertEqual(result['segments'],[])
        data['frames'][3]['players'][1]['hitstop'] = 1
        with self.assertRaisesRegex(ValueError,'contact'):
            observe(data,1,18)

    def test_missing_attack_collection_cannot_delay_first_strike(self):
        d = sample()
        del d['frames'][3]['players'][0]['boxes']['strike']
        with self.assertRaisesRegex(ValueError, 'missing strike'):
            observe(d,1,18)

    def test_mismatched_sha_and_conflicting_onsets_are_never_combined(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)/'base.json'
            base.write_text(json.dumps(dict(build=BUILD,mappings=[])))
            archive = Path(tmp)/'qa'
            archive.mkdir()
            entries=[]
            for n in (635,640):
                data=sample()
                data['frames'][2]['players'][0]['action_id']=n
                payload=json.dumps(data).encode()
                path=archive/(f'{n}.json.gz')
                path.write_bytes(gzip.compress(payload))
                entries.append(dict(file=str(path),sha256=digest(payload),character=1,mask=18))
            self.assertEqual(extend(base,[entries[0]]*2)['modern_direct']['observations'],1)
            mapping = extend(base,entries[:1])
            self.assertEqual(verified_modern(Path(tmp),mapping)[0][1,18][1],3)
            mapping['mappings'][0]['observations'][0]['rectangles'][0][1]=300
            with self.assertRaisesRegex(ValueError,'measurement'):
                verified_modern(Path(tmp),mapping)
            with self.assertRaisesRegex(ValueError,'conflicting'):
                extend(base,entries)
            with self.assertRaisesRegex(ValueError,'SHA'):
                extend(base,[dict(entries[0],sha256='0'*64)])
