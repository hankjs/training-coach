import json
import unittest
from tools.cancel_windows import analyze,group


class CancelWindowTest(unittest.TestCase):
    def capture(self, offset=0):
        frames=[]
        for i in range(61):
            a=dict(character=32,style='modern',facing_right=True,x=-1,y=0,super=30000 if i<29 else 20000,
                   action_id=11 if not i else 618 if i<29 else 1201,state_name='SUPER' if i>=29 else 'N',
                   input_absolute=256 if i in (1,2) else 288 if i in (24,25) else 0)
            b=dict(character=10,style='classic',facing_right=False,x=1,y=0,hp=10000 if i<15 else 9600,
                   action_id=4 if i<15 else 265,blockstun=0)
            frames.append(dict(players=[a,b],source_frame=i,frame=i+offset,build_label='A',battle_instance=1,
                               matchup_key='m',segment_key=1,paused=False,context=dict(mode=2,allowed=True,
                               network_battle=False,training_verified=True)))
        return dict(frames=frames,trial=dict(mask=256,super_mask=288,super_frame=24,wait=16),summary=dict(start=2))

    def test_spent_meter_is_not_combo_proof(self):
        rows=[analyze(json.dumps(self.capture(i)).encode()) for i in range(3)]
        self.assertEqual(group(rows)[0]['status'],'repeated')
        self.assertEqual(group([rows[0]]*3)[0]['status'],'repeat')
        self.assertEqual(rows[0]['super_damage'],[])
        self.assertTrue(rows[0]['direct'])
        raw=self.capture(4)
        raw['frames'][28]['players'][0]['action_id']=1
        late=analyze(json.dumps(raw).encode())
        self.assertFalse(late['direct'])
        self.assertEqual(group(rows+[late])[0]['status'],'conflict')

    def test_incomplete_or_invalid_probe_rejected(self):
        for key,value in [('paused',True),('source_frame',12),('battle_instance',2)]:
            raw=self.capture()
            raw['frames'][24][key]=value
            with self.assertRaises(ValueError):
                analyze(json.dumps(raw).encode())
        raw=self.capture()
        raw['frames'][24]['players'][0]['input_absolute']=0
        with self.assertRaises(ValueError):
            analyze(json.dumps(raw).encode())

    def test_recovery_can_retain_attack_id(self):
        raw=self.capture()
        for frame in raw['frames'][29:]:
            frame['players'][0].update(state_name='FOOTWORK',action_id=618,super=30000)
        record=analyze(json.dumps(raw).encode())
        self.assertFalse(record['direct'])
        self.assertEqual(record['transition'],[29,618,'FOOTWORK'])

    def test_edges_never_interpolate_or_cross_a_damage_change(self):
        from tools.cancel_windows import adjacent_edges
        a=group([analyze(json.dumps(self.capture(i)).encode()) for i in range(3)])[0]
        b=dict(a,press=25,results=[dict(a['results'][0],direct=False)])
        self.assertEqual(adjacent_edges([a,b])[0]['failure'],25)
        for change in (dict(press=26),dict(distance=1),dict(status='repeat'),
                       dict(results=[dict(b['results'][0],damage=[[9,400,200]])])):
            self.assertEqual(adjacent_edges([a,dict(b,**change)]),[])

    def test_csv_pairs_by_evidence_and_keeps_whiffs_separate(self):
        import csv
        import io
        from tools.cancel_windows import adjacent_edges, table
        a=group([analyze(json.dumps(self.capture(i)).encode()) for i in range(3)])[0]
        b=dict(a,press=25,results=[dict(a['results'][0],direct=False,sources=['x','y','z'])])
        c=dict(b,press=26,results=[dict(b['results'][0],damage=[],sources=['a','b','c'])])
        report=dict(groups=[a,b,c],edges=adjacent_edges([a,b,c]))
        rows=list(csv.reader(io.StringIO(table(report).decode('utf-8-sig'))))
        self.assertEqual(len(rows),4)
        self.assertEqual(rows[1][12:14],['24','25'])
        self.assertEqual(rows[2][12:14],['24','25'])
        self.assertEqual(rows[3][12:14],['',''])
