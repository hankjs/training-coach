import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import training_capture as capture, training_export, training_batch, official_routes
from tests import test_training_capture as fixture


make_original=fixture.original
def multi(request,trial):
    sequence=[[0,trial['wait']],*trial['command'],[0,trial['tail']]]
    values=[0]+[m for m,n in sequence for _ in range(n)]+[0]*3
    data=make_original(request,dict(trial,tail=len(values)-23))
    data['trial']=dict(trial,steps=[dict(relative_mask=m,frames=n) for m,n in sequence],total=len(values)-4)
    for i,(f,value) in enumerate(zip(data['frames'],values,strict=True)):
        for p in f['players']:
            p.update(action_id=7,action_frame=i,action_total=30,hp=10000,drive=6,super=1)
        f['objects']=[]
        a=f['players'][0]
        a['input_relative']=value
        a['input_absolute']=(value & ~12)|((value & 4)<<1)|((value & 8)>>1)
    return data


class Routes(unittest.TestCase):
    def test_canonical(self):
        c=official_routes.command
        self.assertEqual(c('classic','236+LP'),[[2,2],[6,2],[20,2],[0,1]])
        self.assertEqual(c('modern','j7-M'),[[9,3],[0,9],[128,2],[0,1]])
        self.assertEqual(c('classic','j9-HK')[0],[5,3])
        self.assertEqual(c('classic','3+LK')[0],[134,2])
        self.assertEqual(c('modern','6+SP')[0],[36,2])
        self.assertEqual(c('classic','[4]6+HP')[0],[8,60])
        for label in ['LP','AUTO+SP','ANY','4','j9-j7-M','6+M+M','22+ Hold L','7+L','L > M']:
            with self.assertRaises(ValueError):
                c('modern',label)

    def test_expansion(self):
        for style,notation,count in [('modern','236+ATK+ATK',3),('classic','214+P+P',3),
                                     ('modern','5 / 6+SP+H',2),('classic','(During a jump) HP',3)]:
            options=list(official_routes.expand(style,notation))
            self.assertEqual(len(options),count)
            for label,steps in options:
                self.assertEqual(steps,official_routes.command(style,label))

    def test_air_condition_inherited_by_alternate(self):
        row=dict(character_id=1,style='modern',category='Special Moves',row=1,name='air',source_sha256='x',
                 command='(During a neutral or forward jump) SP',conditions=['(During a neutral or forward jump)'],
                 alternate=dict(command='236+H',conditions=[]))
        data=official_routes.routes(dict(rows=[row]))
        self.assertEqual({r['label'] for r in data['routes'] if r['sources']},
                         {'j8-SP','j9-SP','j8-236+H','j9-236+H'})
        row['conditions']=['(When near opponent)']
        self.assertEqual(len(official_routes.routes(dict(rows=[row]))['deferred']),2)

    def test_schedule(self):
        config=json.loads(training_batch.DEFAULT.read_bytes())
        rows=[dict(character_id=1,style='classic',category='Special Moves',row=1,
                   source_sha256='x',name='test',command='236+LP',command_uncertain=True)]
        data=official_routes.routes(dict(rows=rows))
        self.assertEqual(len(data['deferred']),1)
        with self.assertRaises(ValueError):
            training_batch.schedule(config,capture.BUILD,[1],['classic'],routes=data['routes'],inputs=['236+LP'])
        _,jobs=training_batch.schedule(config,capture.BUILD,[1],['classic'],routes=data['routes'],inputs=['j7-LK'])
        self.assertEqual(jobs[0][1]['trials'][0]['command'][0],[9,3])

    def test_readback(self):
        recipe=capture.plan(1,'classic',1,10,'classic',routes=['6+LP'])
        t=recipe['trials'][0]
        data=multi(recipe,t)
        capture.validate_original(data,t,recipe)
        data['frames'][17]['players'][0]['input_absolute']=20
        with self.assertRaises(ValueError):
            capture.validate_original(data,t,recipe)
        data['frames'][16]['players'][0]['facing_right']=False
        capture.validate_original(data,t,recipe)

    def test_resume_distinct_inputs_same_prefix_and_export(self):
        params=dict(character=1,style='classic',slot=1,opponent=10,opponent_style='classic',
                    routes=['236+LP','236+MP','j7-LP','j9-LP'])
        plan=capture.plan(**params)
        transport=fixture.Transport(plan['pair'])
        with tempfile.TemporaryDirectory() as d,patch.object(fixture,'original',side_effect=multi):
            out=Path(d)
            report=capture.capture_current(transport,out,**params)
            paths=training_batch.verified(report,plan)
            self.assertEqual(len(set(paths)),4)
            n=len(transport.commands)
            self.assertEqual(capture.capture_current(transport,out,**params),report)
            self.assertEqual(n,len(transport.commands))
            self.assertEqual(training_export.export(paths,out),4)
            self.assertIn('j9-LP',(out/'trials.csv').read_text())
            with self.assertRaises(ValueError):
                training_export.signatures(out/'training.sqlite3')
