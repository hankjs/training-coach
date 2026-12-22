import gzip
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import training_batch as batch, training_capture as cap, training_export as export
from tools.archive_io import digest


def sample(recipe, index=0):
    t = dict(recipe['trials'][index])
    mask = t['command'][0][0]
    t.update(total=t['wait']+t['tail']+3,
             steps=[dict(relative_mask=k,frames=n) for k,n in ((0,t['wait']),(mask,2),(0,1),(0,t['tail']))])
    frames = []
    for i in range(t['total']+4):
        players = []
        for j in range(2):
            action = j==0 and 17<=i<34
            value = mask if j==0 and i in (17,18) else 0
            rect = dict(left=.1,right=.2,top=.2,bottom=0,type_flag=1)
            motion = dict(pos=dict(x=i,y=0,z=0),pos_old=dict(x=i-1,y=0,z=0),speed=dict(x=7,y=1,z=0))
            players.append(dict(character=recipe['pair'][2*j],style=recipe['pair'][2*j+1],facing_right=j==0,
                                input_absolute=value,input_relative=value,x=1.5 if j else -1.5+i*.01,y=0,
                                state_name='ATCK' if action else 'FOOTWORK',action_id=604 if action else 1,
                                action_frame=i-17 if action else 0,action_total=17,hp=10000,drive=60000,super=0,
                                hitstop=0,hitstun=0,blockstun=0,qa_motion=motion,
                                boxes=dict(complete=True,errors=0,hurt=[],other=None,
                                           strike=[rect] if j==0 and i==21 else None)))
        frames.append(dict(players=players,frame=i,source_frame=i+3,build_label=recipe['build'],paused=i==0,
                           context=dict(mode=2,allowed=True,training_verified=True,network_checked=True,network_battle=False),
                           recording_playing=False,battle_instance=1234,segment_key='s',round=0,objects=dict(count=0)))
    return dict(trial=t,frames=frames,summary=dict(status='completed',total=t['total'],native=dict(samples=len(frames),hook='app.BattleFlow.UpdateFrameEnd():pre',source=frames[-1]['source_frame'])))


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.cfg = json.loads(batch.DEFAULT.read_text())
        self.cfg['refs'] = tmp.name
        self.grid,self.jobs = batch.schedule(self.cfg,cap.BUILD,[1],['modern'],[128])
        self.recipe = self.jobs[0][1]
        self.path = self.out/'special-1-1.json.gz'
        self.data = sample(self.recipe)
        self.raw = json.dumps(self.data).encode()
        self.path.write_bytes(gzip.compress(self.raw))

    def test_plan_roster_add_character_and_customize_subset(self):
        _, jobs = batch.schedule(self.cfg,cap.BUILD)
        self.assertEqual(sum(len(r['trials']) for _,r in jobs),540)
        self.cfg['characters'].append(dict(id=33,cell=[8,0],tail=221,masks=dict(classic=[18,514])))
        _,jobs = batch.schedule(self.cfg,'steam-build:99',[33],['classic'])
        self.assertEqual(len(jobs[0][1]['trials']),2)
        self.assertEqual(jobs[0][1]['trials'][0]['tail'],221)
        self.cfg['characters'][-1]['cell'] = self.cfg['characters'][0]['cell']
        with self.assertRaises(ValueError):
            batch.schedule(self.cfg,cap.BUILD)

    def test_export_deduplicates_and_separates_styles_velocity_and_rectangles(self):
        other = self.out/'special-2-1.json.gz'
        other.write_bytes(gzip.compress(json.dumps(sample(cap.plan(1,'classic',1,10,'classic',masks=[128]))).encode()))
        self.assertEqual(export.export([self.path,other,self.path],self.out),2)
        db = sqlite3.connect(self.out/'training.sqlite3')
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT count(distinct style),min(first_strike) FROM trials').fetchone(),(2,5))
        self.assertEqual(db.execute('SELECT count(*) FROM rectangles').fetchone()[0],2)
        row = db.execute('SELECT native_speed_x,delta_x FROM frames WHERE tick=1 AND slot=1').fetchone()
        self.assertEqual(row[0],7)
        self.assertAlmostEqual(row[1],.01)
        self.assertIsNone(db.execute('SELECT delta_x FROM frames ORDER BY tick LIMIT 1').fetchone()[0])

    def test_bad_context_clock_mask_or_shape_invalidates_import(self):
        for keys,value in [(('frame',),1),(('context','network_battle'),True),(('players',0,'style'),'classic'),
                           (('players',0,'input_absolute'),0),(('players',1,'boxes','complete'),False)]:
            data=sample(self.recipe)
            f=data['frames'][17]
            for k in keys[:-1]:
                f=f[k]
            f[keys[-1]]=value
            with self.assertRaises(ValueError):
                export.inspect(json.dumps(data).encode(),self.path)

    def test_verified_resume_does_not_reenter_menu_or_emit_keys(self):
        deck,menu = Mock(), Mock()
        menu.read_guard.return_value=True
        p = dict(pair=self.recipe['pair'],result=dict(x=[-1.5,1.5]))
        report = dict(build=cap.BUILD,pair=p['pair'],slot=1,
                      rows=[dict(mask=128,file=str(self.path),sha256=digest(self.raw))])
        with patch.object(cap,'probe_current',return_value=p),patch.object(cap,'_ready'), \
             patch.object(cap,'capture_current',return_value=report) as collect:
            for _ in range(2):
                batch.execute(self.cfg,self.grid,self.jobs,self.out,deck,None,menu)
            self.assertEqual(collect.call_count,1)
            menu.clear_guard.assert_called_once()
            menu.change.assert_not_called()
            self.path.write_bytes(gzip.compress(b'changed'))
            with self.assertRaisesRegex(ValueError,'changed'):
                batch.execute(self.cfg,self.grid,self.jobs,self.out,deck,None,menu)
            self.assertEqual(collect.call_count,1)
            self.assertEqual(json.loads((self.out/'progress.json').read_bytes())['status'],'stopped')

    def test_offline_setup_refreshes_build_and_never_removes_an_unrelated_script(self):
        import os
        import shlex
        import subprocess
        game = self.out/'steamapps/common/Street Fighter 6'
        autorun = game/'reframework/autorun'
        (autorun/'FootworkCoach').mkdir(parents=True)
        (autorun/'FootworkCoach.lua').touch()
        data = game/'reframework/data/FootworkCoach'
        data.mkdir(parents=True)
        env = data/'install_environment.json'
        env.write_text('{"schema":"footwork-coach.install-environment.v1","steam_build_id":"101"}')
        (game.parent.parent/'appmanifest_1364780.acf').write_text('"buildid" "202"')
        deck = batch.Deck(dict(self.cfg,game=str(game)))
        def local(command,payload):
            return subprocess.run(shlex.split(command),input=payload,check=True,capture_output=True,
                                  env=dict(os.environ,HOME=str(self.out)))
        deck.run=local
        deck.setup()
        self.assertEqual(json.loads(env.read_bytes())['steam_build_id'],'202')
        self.assertEqual(len(list((self.out/'.local').rglob(env.name))),1)
        deck.setup()
        entry=autorun/'AAATrainingCapture.lua'
        original=entry.read_bytes()
        entry.write_bytes(b'custom')
        with self.assertRaises(subprocess.CalledProcessError):
            deck.setup(remove=True)
        self.assertEqual(entry.read_bytes(),b'custom')
        entry.write_bytes(original)
        deck.setup(remove=True)
        self.assertFalse(entry.exists())
        self.assertTrue((autorun/'FootworkCoach.lua').is_file())

    def test_load_polls_only_transient_states_and_never_retries_wrong_binding(self):
        pair=self.recipe['pair']
        probe=Mock(side_effect=[ValueError('offline training probe failed'),
                                ValueError('native training menu/restore busy'),42])
        with patch('tools.training_batch.time.sleep') as delay:
            self.assertEqual(batch.wait_loaded(probe,cap.BUILD,pair),42)
            self.assertEqual(delay.call_count,2)
            delay.reset_mock()
            probe=Mock(return_value=12)
            self.assertEqual(batch.wait_loaded(probe,cap.BUILD,pair),12)
            delay.assert_not_called()
            probe=Mock(side_effect=ValueError('current training fighters/build differ from request'))
            with self.assertRaisesRegex(ValueError,'fighters/build'):
                batch.wait_loaded(probe,cap.BUILD,pair)
            probe.assert_called_once_with(cap.BUILD,pair)
            probe=Mock(side_effect=ValueError('offline training probe failed'))
            with self.assertRaisesRegex(ValueError,'offline training'):
                batch.wait_loaded(probe,cap.BUILD,pair,timeout=0)
            probe.assert_called_once()

    def test_shared_transport_is_private_and_disposed(self):
        deck=batch.Deck(self.cfg)
        original=deck.ssh.copy()
        with patch.object(deck,'response',return_value=b'ready\n'),patch('subprocess.Popen') as popen:
            with deck:
                self.assertIn('-M',popen.call_args.args[0])
                folder=Path(deck.socket).parent
                self.assertEqual(folder.stat().st_mode&0o777,0o700)
                self.assertIn(deck.socket,deck.ssh)
            self.assertFalse(folder.exists())
            self.assertEqual(deck.ssh,original)

    def test_key_sequence_stops_on_focus_loss_after_releasing_first_key(self):
        from tools.training_deck import KEYBOARD
        import sys
        from unittest.mock import MagicMock, call
        module = MagicMock()
        device = module.UInput.return_value
        with patch.dict(sys.modules,{'evdev':module}), patch('time.sleep'), \
             patch('subprocess.check_output',side_effect=[b'Street Fighter 6\n',b'Desktop\n']), \
             patch.object(sys,'stdin',iter(['S F\n'])):
            with self.assertRaisesRegex(RuntimeError,'focus'):
                exec(KEYBOARD,{})
        key = module.ecodes.KEY_S
        self.assertEqual(device.write.call_args_list,[call(module.ecodes.EV_KEY,key,i) for i in (1,0)])

    def test_compare_rejects_alias_before_device_input_and_marks_reused_original(self):
        dest = self.out/'26450656/qa/training-batch'
        export.export([self.path],dest)
        target = dest/'training.sqlite3'
        alias = self.out/'alias.sqlite3'
        alias.hardlink_to(target)
        with patch.object(batch,'Deck') as deck:
            deck.return_value.build.return_value=cap.BUILD
            with self.assertRaisesRegex(ValueError,'separate baseline'):
                batch.main(['run','--output',str(self.out),'--compare',str(alias)])
            with self.assertRaisesRegex(ValueError,'incompatible comparison'):
                batch.main(['run','--output',str(self.out),'--compare',str(batch.DEFAULT)])
            deck.return_value.__enter__.assert_not_called()
        export.export([self.path],self.out)
        export.compare(self.out/'training.sqlite3',target,self.out/'changes.csv')
        self.assertIn('identical_original',(self.out/'changes.csv').read_text())

    def test_comparison_reports_only_changed_native_speed(self):
        import csv
        older = self.out/'old'
        export.export([self.path],older)
        self.data['frames'][20]['players'][0]['qa_motion']['speed']['x'] = 42
        self.path.write_bytes(gzip.compress(json.dumps(self.data).encode()))
        export.export([self.path],self.out)
        export.compare(older/'training.sqlite3',self.out/'training.sqlite3',self.out/'changes.csv')
        with (self.out/'changes.csv').open(encoding='utf-8-sig') as source:
            row = next(csv.DictReader(source))
        self.assertEqual((row['status'],row['changed_fields']),('check','velocity'))

    def test_restore_failure_after_last_marker_is_resumed_before_success(self):
        deck, menu = Mock(), Mock()
        menu.read_guard.return_value = True
        menu.restore_guard.side_effect = [RuntimeError('restore failed'),None]
        p = dict(pair=self.recipe['pair'],result=dict(x=[-1.5,1.5]))
        report = dict(build=cap.BUILD,pair=p['pair'],slot=1,
                      rows=[dict(mask=128,file=str(self.path),sha256=digest(self.raw))])
        with patch.object(cap,'probe_current',return_value=p),patch.object(cap,'_ready'), \
             patch.object(cap,'capture_current',return_value=report) as collect:
            with self.assertRaisesRegex(RuntimeError,'restore failed'):
                batch.execute(self.cfg,self.grid,self.jobs,self.out,deck,None,menu)
            pending = self.out/'restore-pending.json'
            self.assertTrue(pending.exists())
            batch.execute(self.cfg,self.grid,self.jobs,self.out,deck,None,menu)
            self.assertFalse(pending.exists())
            self.assertEqual(collect.call_count,1)
            menu.read_guard.assert_called_once()
            self.assertEqual(menu.restore_guard.call_args.args[-1],True)

    def test_resume_with_all_inputs_filtered_still_restores(self):
        deck,menu=Mock(),Mock()
        pair=self.recipe['pair']
        pending=self.out/'restore-pending.json'
        pending.write_text(json.dumps(dict(pair=pair,build=cap.BUILD,host=self.cfg['host'],guard=True)))
        with patch.object(cap,'probe_current',return_value=dict(pair=pair,result={})),patch.object(cap,'_ready'), \
             patch.object(cap,'capture_current') as collect:
            batch.execute(self.cfg,self.grid,[],self.out,deck,None,menu,restore_build=cap.BUILD)
            self.assertFalse(pending.exists())
            collect.assert_not_called()
            menu.restore_guard.assert_called_once()
