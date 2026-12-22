import gzip
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import training_capture as capture
from tools.archive_io import digest


def context():
    return dict(mode=2, allowed=True, training_verified=True, network_checked=True, network_battle=False)


def players(pair, active=None, mask=0):
    motion = {k: dict(x=0, y=0, z=0) for k in ('pos', 'pos_old', 'speed')}
    return [dict(character=pair[2*i], style=pair[2*i+1], x=-1.5 if i==0 else 1.5, y=0,
                 facing_right=i==0, state_name='FOOTWORK', hitstop=0, hitstun=0, blockstun=0,
                 input_absolute=mask if active==i else 0, input_relative=mask if active==i else 0,
                 boxes=dict(complete=True,errors=0,hurt=[],strike=[],other=[]),qa_motion=motion) for i in range(2)]


def original(command, trial):
    mask=trial['command'][0][0]
    total=trial['wait']+3+trial['tail']
    steps=[dict(relative_mask=m, frames=n) for m,n in ((0,trial['wait']), (mask,2), (0,1), (0,trial['tail']))]
    frames=[]
    for i in range(total+4):
        value=mask if trial['wait']+1<=i<trial['wait']+3 else 0
        frames.append(dict(context=context(), build_label=command['build'], battle_instance=99,
                           segment_key='fixture', frame=i+2, source_frame=i+100, round=0,
                           recording_playing=False, paused=i==0, players=players(command['pair'], trial['slot']-1, value)))
    return dict(trial=dict(trial, steps=steps, total=total), frames=frames,
                summary=dict(total=total, status='completed', native=dict(samples=len(frames),
                    hook='app.BattleFlow.UpdateFrameEnd():pre', source=frames[-1]['source_frame'])))


class Transport:
    def __init__(self, pair, build=capture.BUILD):
        self.pair,self.build=pair,build
        self.commands=[];self.originals={}
        self.result=dict(protocol=capture.PROTOCOL, id=0, state='idle')
        self.partial=False;self.bad_readback=False;self.bad_sha=False;self.drift=False;self.unsafe=False

    def submit(self, command):
        self.commands.append(command)
        self.result=dict(id=command['id'], protocol=capture.PROTOCOL, state='idle', paths=[])
        if command.get('probe'):
            p=players(self.pair)
            if self.drift:p[0]['x']=-1.49
            self.result.update(context=dict(context(), network_battle=self.unsafe), build=self.build, pair=self.pair,
                battle=99, players=p, x=[v['x'] for v in p], paused=False, recording_playing=False,
                coach_enabled=False, coach_panel=False, buttons_released=True, restore_busy=False, bits=64,
                native={k:False for k in capture.NATIVE_FIELDS},
                input=dict(ready=True,demo=False,pending=False,executor_active=False))
            return
        for i, trial in enumerate(command['trials'],1):
            if self.partial and i>1:
                self.result['error']='fixture interrupted';break
            data=original(command,trial)
            if self.bad_readback:data['frames'][17]['players'][trial['slot']-1]['input_relative']=0
            name=f'special-{command["id"]}-{i}.json'
            raw=json.dumps(data, separators=(',',':')).encode()
            self.originals[name]=raw
            self.result['paths'].append('FootworkCoach/native_moves/'+name)

    def wait(self, ident):
        assert self.result['id']==ident
        return self.result

    def status(self):
        return self.result

    def original(self, name):
        raw=self.originals[name]
        return ('0'*64 if self.bad_sha else digest(raw)),gzip.compress(raw)


class TrainingCaptureTests(unittest.TestCase):
    def test_style_masks_slots_future_build_and_subset(self):
        for style,count in [('classic',12),('modern',6)]:
            for slot in (1,2):
                plan=capture.plan(41,style,slot,10,'classic',build='steam-build:999999')
                self.assertEqual(len(plan['trials']),count)
                self.assertEqual(plan['pair'][(slot-1)*2],41)
                self.assertEqual({t['command'][0][0] for t in plan['trials']},set(capture.MASKS[style]))
        self.assertEqual(len(capture.plan(1,'modern',1,10,'classic',masks=[18],tail=400)['trials']),1)
        for masks in ([32],[16,16],[]):
            with self.assertRaises(ValueError):capture.plan(1,'modern',1,10,'classic',masks=masks)
        with self.assertRaises(ValueError):capture.plan(1,'classic',1,10,'classic',tail=601)

    def test_second_classic_batch_rechecks_idle_drift_once(self):
        fake=Transport([4,'classic',10,'classic'])
        original_submit=fake.submit
        resets=[]
        def drifting(command):
            original_submit(command)
            if not command.get('probe'):
                fake.drift=True
        fake.submit=drifting
        def reset():
            resets.append(len(fake.originals))
            fake.drift=False
        with tempfile.TemporaryDirectory() as folder:
            report=capture.capture_current(fake,folder,character=4,style='classic',slot=1,
                opponent=10,opponent_style='classic',reset_position=reset)
        self.assertEqual(resets,[6])
        self.assertEqual(len(report['rows']),12)

    def test_drift_never_bypasses_identity_input_or_center_check(self):
        for failure in ('pair','held','persistent','invalid'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                fake=Transport([1 if failure=='pair' else 4,'classic',10,'classic'])
                fake.drift=True
                original_submit=fake.submit
                resets=[]
                def submit(command):
                    original_submit(command)
                    if failure=='held':
                        fake.result['buttons_released']=False
                    if failure=='invalid':
                        fake.result['x']=None
                fake.submit=submit
                with self.assertRaises(ValueError):
                    capture.capture_current(fake,folder,character=4,style='classic',slot=1,
                        opponent=10,opponent_style='classic',reset_position=lambda:resets.append(True))
                self.assertEqual(len(resets),int(failure=='persistent'))
                self.assertFalse(fake.originals)

    def test_dry_run_creates_nothing_and_needs_no_connection(self):
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'new'
            run=subprocess.run([sys.executable,'-m','tools.training_capture','--output',str(output),'--character','1',
                                '--style','modern','--slot','2','--opponent','10','--opponent-style','classic','--dry-run'],
                               check=True,capture_output=True)
            self.assertEqual(len(json.loads(run.stdout)['trials']),6)
            self.assertFalse(output.exists())

    def test_capture_hash_archive_and_resume_partial_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            fake=Transport([10,'modern',1,'classic'])
            args=dict(character=1,style='classic',slot=2,opponent=10,opponent_style='modern')
            fake.partial=True
            with self.assertRaisesRegex(ValueError,'fixture interrupted'):
                capture.capture_current(fake,folder,**args)
            self.assertEqual(len(list(Path(folder).rglob('*.json.gz'))),1)
            fake.partial=False
            report=capture.capture_current(fake,folder,**args)
            self.assertEqual(len(report['rows']),12)
            self.assertEqual(sum(len(c.get('trials',[])) for c in fake.commands),17)
            for row in report['rows']:
                path=Path(row['file']);raw=gzip.decompress(path.read_bytes())
                self.assertEqual(digest(raw),row['sha256'])
                self.assertEqual(path.with_name(path.name+'.sha256').read_text().strip(),row['sha256'])
                self.assertEqual(json.loads(raw)['trial']['slot'],2)
            commands=len(fake.commands)
            second=capture.capture_current(fake,folder,**args)
            self.assertEqual(report,second);self.assertEqual(len(fake.commands),commands)

    def test_probe_preserves_unreceipted_capture_in_nested_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)
            fake=Transport([1,'modern',10,'classic'])
            args=dict(character=1,style='modern',slot=1,opponent=10,opponent_style='classic',masks=[16])
            command=dict(capture.plan(**args),id=capture.request_id(),protocol=capture.PROTOCOL,battle=99)
            directory=output/'raw'/'1-modern-p1'
            directory.mkdir(parents=True)
            (directory/f'request-{command["id"]}.json').write_text(json.dumps(command))
            fake.submit(command)
            result=fake.result
            receipt_path=directory/f'receipt-{command["id"]}.json'

            capture.probe_current(fake,output)
            self.assertEqual(json.loads(receipt_path.read_bytes()),dict(command=command,result=result))
            report=capture.capture_current(fake,output/'raw',**args)
            self.assertEqual(len(report['rows']),1)
            self.assertEqual(len(fake.commands),2)
            self.assertEqual(report['rows'][0]['mask'],16)

    def test_recover_waits_for_known_active_request_and_rejects_unknown(self):
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)
            fake=Transport([1,'modern',10,'classic'])
            command=dict(probe=True,id=capture.request_id(),protocol=capture.PROTOCOL)
            fake.submit(command)
            result=fake.result
            fake.result=dict(result,state='begin')
            with self.assertRaisesRegex(ValueError,'another QA request is active'):
                capture.probe_current(fake,output)
            self.assertEqual(len(fake.commands),1)

            path=output/f'request-{command["id"]}.json'
            path.write_text(json.dumps(command))
            waited=[]
            def wait(ident):
                waited.append(ident)
                fake.result=result
                return result
            fake.wait=wait
            expected=dict(command=command,result=result)
            self.assertEqual(capture.recover_latest(fake,output),expected)
            self.assertEqual(waited,[command['id']])
            fake.result=dict(protocol=capture.PROTOCOL,id=command['id'],state='idle')
            self.assertEqual(capture.recover_latest(fake,output),expected)
            self.assertEqual(waited,[command['id']])

    def test_recovery_requires_unambiguous_request_and_response_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)
            fake=Transport([1,'modern',10,'classic'])
            self.assertIsNone(capture.recover_latest(fake,output))
            command=dict(probe=True,id=capture.request_id(),protocol=capture.PROTOCOL)
            path=output/f'request-{command["id"]}.json'
            path.write_text(json.dumps(command))
            fake.result=dict(protocol=capture.PROTOCOL,id=command['id'],state='idle')
            with self.assertRaisesRegex(ValueError,'lost its response'):
                capture.probe_current(fake,output)
            self.assertEqual(fake.commands,[])
            nested=output/'other';nested.mkdir()
            (nested/path.name).write_bytes(path.read_bytes())
            with self.assertRaisesRegex(ValueError,'ambiguous local QA request'):
                capture.recover_latest(fake,output)

    def test_probe_unbound_drift_and_guard_refuse_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            fake=Transport([41,'modern',10,'classic'],'steam-build:999999')
            fake.drift=True
            p=capture.probe_current(fake,folder,build='steam-build:999999')
            self.assertNotIn('pair',fake.commands[0]);self.assertEqual(p['result']['x'],[-1.49,1.5])
            expected=capture.plan(41,'modern',1,10,'classic',build='steam-build:999999')
            capture._ready(p['result'],expected,centered=False)
            with self.assertRaisesRegex(ValueError,'positions'):
                capture.capture_current(fake,folder,character=41,style='modern',slot=1,opponent=10,
                    opponent_style='classic',build='steam-build:999999')
            self.assertTrue(all(c.get('probe') for c in fake.commands))
            fake.unsafe=True
            with self.assertRaisesRegex(ValueError,'offline training'):
                capture.probe_current(fake,folder,build='steam-build:999999')

    def test_readback_and_remote_sha_fail_closed(self):
        for field,message in [('bad_readback','readback differs'),('bad_sha','SHA differs')]:
            with tempfile.TemporaryDirectory() as folder:
                fake=Transport([1,'modern',10,'classic']);setattr(fake,field,True)
                with self.assertRaisesRegex(ValueError,message):
                    capture.capture_current(fake,folder,character=1,style='modern',slot=1,opponent=10,
                                            opponent_style='classic',masks=[16])
                self.assertEqual(len(list(Path(folder).rglob('*.json.gz'))),int(field=='bad_readback'))


if __name__=='__main__':
    unittest.main()
