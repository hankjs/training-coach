import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.ranked_training_needs import priorities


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
        self.data.update(clip_file=name,clip_sha256=sha,counts={'clips_'+r['kind']:1 for r in self.rows})
        (self.root/'decision-audit.json').write_text(json.dumps(self.data))

    def test_adjacent_and_scoped(self):
        data=priorities(self.root,{1:'Ryu'})
        self.assertEqual((data['action_events'],data['action_matches'],data['adjacent_pairs']),(3,1,1))
        self.assertEqual(data['situations'][0]['角色侧'],'defender')
        self.assertEqual(data['resolved_scenarios'],1)
        self.assertEqual(data['transitions'][0]['后项'],'special')

    def test_drift_and_duplicate_detection(self):
        (self.root/self.data['clip_file']).write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'digest'):
            priorities(self.root,{1:'Ryu'})
        self.rows[1]['source_index']=0
        self.write()
        with self.assertRaisesRegex(ValueError,'duplicate'):
            priorities(self.root,{1:'Ryu'})
