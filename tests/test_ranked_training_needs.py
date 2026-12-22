import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import contextlib
import csv
import io

from tools import ranked_training_needs as needs
from tools.ranked_training_needs import priorities, UNKNOWN


class RankedNeeds(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        db=sqlite3.connect(self.root/'controls.sqlite3')
        db.executescript("""
        CREATE TABLE control_replays(replay_id,source_sha,payload_sha);
        INSERT INTO control_replays VALUES ('a','b','c');
        CREATE TABLE control_sides(replay_id,side,character,source_character_id,source_mode,qualified,cohort_side_verified);
        INSERT INTO control_sides VALUES ('a',1,'ryu',1,'classic',1,1);
        """)
        db.close()
        identity=dict(replay_id='a',source_sha256='b',track_sha256='c')
        replay=dict(identity,assignments=[dict(character='ryu',side=1)],source_first_round_capture_frame=5)
        self.data=dict(schema='footwork-coach.ranked-decisions.v1',track_count=1,replays=[replay],counts={})
        self.rows=[]
        for idx,(tick,move) in enumerate([(1,'normal'),(41,'special'),(120,'dash')]):
            src=dict(player=1,round=0,mechanic=move,actionId=7,frame=tick)
            state=dict(airborne=[],burnout=[],cornered=[],actions=[tick+5,7])
            states={s:{str(tick+5):state} for s in ('1','2')}
            self.rows.append(dict(identity,source=src,kind='action_'+move,round=0,actor_side=1,
                                  anchor_capture_frame=tick+5,states_at_capture_frames=states,source_index=idx))
        self.rows.append(dict(identity,kind='scenario_block',source=dict(attacker=2,defender=1,origin='block',contactFrame=25)))
        self.write()

    def write(self):
        raw=gzip.compress(b''.join(json.dumps(r).encode()+b'\n' for r in self.rows))
        sha=hashlib.sha256(raw).hexdigest()
        name='decision-clips-'+sha[:16]+'.jsonl.gz'
        (self.root/name).write_bytes(raw)
        self.data.update(clip_file=name,clip_sha256=sha,counts=dict(Counter('clips_'+r['kind'] for r in self.rows)))
        (self.root/'decision-audit.json').write_text(json.dumps(self.data))

    def test_adjacent_and_scoped(self):
        data=priorities(self.root,{1:'Ryu'})
        self.assertEqual((data['action_events'],data['action_matches'],data['adjacent_pairs']),(3,1,1))
        self.assertEqual(data['situations'][0]['角色侧'],'defender')
        self.assertEqual(data['resolved_scenarios'],1)
        self.assertEqual(data['transitions'][0]['后项'],'special')
        self.assertEqual(data['options'][0]['来源选择'],UNKNOWN)
        self.assertEqual(data['options'][0]['来源选择动作号'],UNKNOWN)
        self.assertEqual(data['options'][0]['片段锚点'],UNKNOWN)

    def scenario(self):
        return dict(replay_id='a',source_sha256='b',track_sha256='c',kind='scenario_block',
                    source_index=0,round=0,anchor_capture_frame=30,
                    source=dict(attacker=2,defender=1,origin='block',contactFrame=25,frame=30,round=0,
                                **{'class':'plusSpaced'},context=dict(cornered=[False,True],burnout=[True,False]),
                                inThrowRange=False,defenderOption=dict(option='abare',move=600),
                                attackerOption=dict(option='strike',move=999),outcome=dict(outcome='defenderHit')),
                    states_at_capture_frames={'1':{'30':dict(cornered=[],burnout=[[1,40]])},
                                              '2':{'30':dict(cornered=[[25,31]],burnout=[])}})

    def test_options_use_explicit_role_state_and_outcomes_as_counts(self):
        first=self.scenario()
        second=deepcopy(first)
        second['source_index']=1
        second['source']['outcome']['outcome']='attackerHit'
        third=deepcopy(first)
        third.update(replay_id='d',source_sha256='e',track_sha256='f')
        third['source'].update(attacker=1,defender=2,context=dict(cornered=[True,False],burnout=[False,True]))
        third['states_at_capture_frames']={'1':first['states_at_capture_frames']['2'],
                                          '2':first['states_at_capture_frames']['1']}
        with sqlite3.connect(self.root/'controls.sqlite3') as db:
            db.execute("INSERT INTO control_replays VALUES ('d','e','f')")
            db.execute("INSERT INTO control_sides VALUES ('d',2,'ryu',1,'classic',1,1)")
            db.execute("INSERT INTO control_sides VALUES ('d',1,'luke',2,'modern',0,0)")
        self.data['replays'].append(dict(replay_id='d',source_sha256='e',track_sha256='f',
                                        assignments=[dict(character='ryu',side=2)],source_first_round_capture_frame=5))
        self.data['track_count']=2
        self.rows=[first,second,third]
        self.write()
        result=priorities(self.root,{1:'Ryu',2:'Luke'})
        row,=result['options']
        self.assertEqual((row['角色侧'],row['来源选择'],row['来源选择动作号']),('defender','abare',600))
        self.assertEqual((row['自身版边'],row['对方版边'],row['自身燃尽'],row['对方燃尽'],row['来源投距内']),
                         ('否','是','是','否','否'))
        self.assertEqual((row['样本'],row['对局'],row['示例对局'],row['片段锚点']),(3,2,'a',30))
        self.assertEqual(json.loads(row['来源结果分布']),{'defenderHit':2,'attackerHit':1})
        overall=[r for r in result['option_coverage'] if r['角色侧']=='全部']
        self.assertEqual(len(overall),4)
        self.assertEqual([(r['ID'],r['操作'],r['样本'],r['对局'],r['已验证阵营侧']) for r in overall],
                         [(1,'classic',3,2,2),(1,'modern',0,0,0),(2,'classic',0,0,0),(2,'modern',0,0,0)])
        self.assertEqual(overall[0]['全部状态及选择明确'],3)
        self.assertEqual(result['option_side_events'],3)
        self.assertTrue(any(r['ID']==2 and r['角色侧']=='attacker' and r['起点']=='block' and r['样本']==0
                            for r in result['option_coverage']))

    def test_unknowns_ignore_previous_move_future_state_and_pattern(self):
        clip=self.scenario()
        src=clip['source']
        src.pop('defenderOption')
        src.pop('inThrowRange')
        src.update(move=630,pattern='wakeupReversal',distance=0)
        src['context'].update(cornered=[True,True],burnout=[False,False])
        src.pop('outcome')
        clip['states_at_capture_frames']['1']['40']=dict(cornered=[[31,40]],burnout=[])
        clip['states_at_capture_frames']['2']['30'].pop('burnout')
        self.rows=[clip]
        self.write()
        result=priorities(self.root,{1:'Ryu'})
        row,=result['options']
        self.assertEqual((row['自身版边'],row['对方版边'],row['自身燃尽'],row['对方燃尽'],row['来源投距内']),
                         (UNKNOWN,'是',UNKNOWN,UNKNOWN,UNKNOWN))
        self.assertEqual((row['来源选择'],row['来源选择动作号']),(UNKNOWN,UNKNOWN))
        self.assertEqual(json.loads(row['来源结果分布']),{UNKNOWN:1})
        overall=result['option_coverage'][0]
        self.assertEqual((overall['选择已知'],overall['动作号已知'],overall['结果已知'],overall['全部状态明确']),(0,0,0,0))

    def test_duplicate_scenario_and_wrong_anchor_rejected(self):
        self.rows=[self.scenario(),self.scenario()]
        self.write()
        with self.assertRaisesRegex(ValueError,'duplicate or invalid ranked scenario'):
            priorities(self.root,{1:'Ryu'})
        self.rows.pop()
        self.rows[0]['anchor_capture_frame']=31
        self.write()
        with self.assertRaisesRegex(ValueError,'anchor binding'):
            priorities(self.root,{1:'Ryu'})

    def test_cli_writes_option_files(self):
        self.rows=[self.scenario()]
        self.write()
        roster=self.root/'roster.json'
        roster.write_text(json.dumps(dict(characters=[dict(id=1,name='Ryu'),dict(id=2,name='Luke')])))
        out=self.root/'results'
        with patch.object(needs,'DEFAULT',roster),patch('sys.argv',['ranked_training_needs',str(self.root),'--out',str(out)]),contextlib.redirect_stdout(io.StringIO()):
            needs.main()
        for name,count in (('options.csv',1),('options-coverage.csv',12)):
            with (out/name).open(encoding='utf-8-sig') as f:
                self.assertEqual(len(list(csv.DictReader(f))),count)

    def test_drift_and_duplicate_detection(self):
        (self.root/self.data['clip_file']).write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'digest'):
            priorities(self.root,{1:'Ryu'})
        self.rows[1]['source_index']=0
        self.write()
        with self.assertRaisesRegex(ValueError,'duplicate'):
            priorities(self.root,{1:'Ryu'})
