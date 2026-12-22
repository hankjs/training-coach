import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import official_routes as planner, training_batch as batch, training_coverage as coverage


def fixture():
    data=dict(schema='footwork.official-frames.v1',pages=[],rows=[])
    for style,key in [('modern','L'),('classic','LP')]:
        common=dict(character_id=1,style=style,slug='ryu',source_sha256=style)
        data['pages'].append(dict(common,character='RYU',row_count=4))
        for i,text in enumerate([key,'2+'+key,'2+'+key,'Hold '+key],1):
            row=dict(common,row=i,command=text,name='test',category='Normal Moves')
            if i==3:
                row['alternate']=dict(command='AUTO+SP')
            data['rows'].append(row)
    return data,dict(opponent=1,styles=['classic','modern'],tail=150,characters=[dict(id=1,name='Ryu',cell=[0,0])])


class Coverage(unittest.TestCase):
    def test_denominators_and_partial(self):
        data,cfg=fixture()
        known={(1,'modern','training-batch'):{(((16,2),(0,1)),150,1,'classic')}}
        result=coverage.audit(data,cfg,'steam-build:1',known)
        totals=result['totals']
        self.assertEqual(totals['官网行数'],8)
        self.assertEqual(totals['各分支有候选'],4)
        self.assertEqual(totals['仅部分有候选'],2)
        self.assertEqual(totals['无候选'],2)
        self.assertEqual(totals['有候选字段数'],6)
        self.assertEqual(totals['表内主备字段数'],10)
        self.assertEqual(totals['共用指令数'],2)
        self.assertEqual(totals['九方向应测'],81)
        self.assertEqual(totals['九方向已核输入'],1)
        self.assertLess(totals['九方向扩展计划'],81)
        data['pages'].pop()
        data['rows']=data['rows'][:4]
        with self.assertRaisesRegex(ValueError,'roster'):
            coverage.audit(data,cfg,'steam-build:1',{})

    def test_skip_only_verified_same_setup(self):
        data,cfg=fixture()
        _,jobs=batch.schedule(cfg,'steam-build:1',[1],['modern'],routes=planner.routes(data)['routes'],inputs=['L','2+L'])
        known={(1,'modern','training-batch'):{(((16,2),(0,1)),150,1,'classic'),
                                            (((18,2),(0,1)),600,1,'classic'),
                                            (((18,2),(0,1)),150,2,'classic')}}
        with tempfile.TemporaryDirectory() as d,patch.object(coverage,'receipts',return_value=known):
            root=Path(d)
            (root/'training-batch').mkdir()
            left,n=batch.skip_measured_basics(jobs,root,'steam-build:1')
            self.assertEqual(n,1)
            self.assertEqual(left[0][0]['routes'],['2+L'])

    def test_alternatives_charge_and_timing(self):
        for style,text,labels in [('classic','4 / 6+MP',{'4+MP','6+MP'}),
                                  ('modern','1 / 2 / 3+SP',{'1+SP','2+SP','3+SP'}),
                                  ('modern','22+ATK',{'22+L','22+M','22+H'}),
                                  ('classic','[4]646+LP / MP',{'[4]646+LP','[4]646+MP'}),
                                  ('modern','4+ATK+ATK+ATK',{'4+L+M+H'}),
                                  ('modern','5 / 6SP+H',{'5+SP+H','6+SP+H'}),
                                  ('classic','4MK',{'4+MK'})]:
            self.assertEqual({l for l,_ in planner.expand(style,text)},labels)
        self.assertEqual(planner.command('modern','[4]+SP'),[[8,60],[40,2],[0,1]])
        self.assertEqual(planner.command('classic','j8-8+HP'),[[1,3],[0,9],[65,2],[0,1]])
        with self.assertRaises(ValueError):
            planner.command('classic','8+HP')
        for slug,name in [('ryu','SA2 Shin Hashogeki（Lv2）'),('terry','SA2 Twin Geyser'),
                          ('zangief','(Rapid cancel version)Standing Light Punch')]:
            self.assertTrue(planner.blocked_reason(dict(name=name,slug=slug,category='Super Arts')))

    def test_extended_only_avoids_unrelated_archives(self):
        data,cfg=fixture()
        _,jobs=batch.schedule(cfg,'steam-build:1',[1],['modern'],routes=planner.routes(data)['routes'],inputs=['6+L','j7-H'])
        with tempfile.TemporaryDirectory() as d,patch.object(coverage,'receipts') as receipts:
            root=Path(d)
            (root/'training-batch').mkdir()
            self.assertEqual(batch.skip_measured_basics(jobs,root,'steam-build:1'),(jobs,0))
            receipts.assert_not_called()

    def test_filtered_receipts_do_not_count_unrelated_raw(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            folder=root/'training-batch'
            folder.mkdir()
            (folder/('a'*64+'.json')).write_text('{"pair":[1,"classic",1,"classic"],"rows":[{"file":"absent"}]}')
            self.assertFalse(coverage.receipts(root,'steam-build:1',only_basics=True,pairs={(1,'modern',1,'classic')}))
            with self.assertRaisesRegex(ValueError,'capture location'):
                coverage.receipts(root,'steam-build:1')
