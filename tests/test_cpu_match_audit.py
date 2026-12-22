import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.cpu_match_audit import BUILD, analyze_frames, expected_absolute, run


IDENTITY = dict(mode=4, side=1, player=dict(ctrl=0, id=32, style=1), cpu=dict(ctrl=2, id=10, style=0, level=7))
COMMAND = dict(side=1,character=32,opponent=10,native_cpu_level=7,cpu_menu_level=8)
CONTEXT = dict(mode=4, side=1, character=32, opponent=10, network_checked=True, network_battle=False)


def player(side, **kwargs):
    default = dict(character=32 if side == 1 else 10, style='modern' if side == 1 else 'classic',
                   hp=10000, action_id=1, action_frame=0, state_name='STAND', hitstun=0,
                   blockstun=0, hitstop=0, y=0, x=side-1, input_relative=0)
    return dict(default, **kwargs)


def frame(source, round=0, me=None, other=None):
    native = dict(source=source, round=round, fight_st=4, is_fight_end=False)
    return dict(source=source, round=round, frame=source, native=native,
                players=[me or player(1), other or player(2)])


def sample(source, round=0, mask=0):
    return dict(source=source, round=round, frame=source, players=[player(1), player(2)],
                context=CONTEXT, decision=dict(relative_mask=mask, topic='spacing', command='test'))


def boundary(source, round=0, active=True, score=(0,0), finish=False, **kwargs):
    return dict(dict(source=source, round=round, fight_st=7 if finish else 4 if active else 5,
                     is_fight_end=not active, fight_state_enum=dict(NOW=4,WIN_WAIT=5,WIN=6,FINISH=7),
                     rule=dict(RoundNum=3,GameMode=4), teams=[dict(mWinCount=n) for n in score]), **kwargs)


def write(path, frames, samples, boundaries, chunk=1):
    data = dict(id='1', build=BUILD, identity=IDENTITY, chunk=chunk, command=COMMAND,
                frames=frames, samples=samples, boundaries=boundaries)
    (path/f'match-1-{chunk}.json').write_text(json.dumps(data))


def close(path, frames, samples, paths=None):
    status=dict(id=1,state='idle',stop_time=999,start_time=998,start_source=10,start_round=0,identity=IDENTITY,command=COMMAND,
                paths=paths or ['match-1-1.json'],frames=frames,samples=samples)
    (path/'match-status-1.json').write_text(json.dumps(status))


def complete_fixture():
    return ([frame(10),frame(11),frame(20,1),frame(21,1)],
            [sample(10),sample(11),sample(20,1),sample(21,1)],
            [boundary(10,timer=99,timer_ms=60),boundary(11,active=False,score=(1,0),hp=[10000,0]),
             boundary(20,1,timer=99,timer_ms=60,score=(1,0)),
             boundary(21,1,active=False,finish=True,score=(2,0),hp=[10000,0])])


class CpuMatchAuditTests(unittest.TestCase):
    def test_partial_capture_has_no_win_rate_and_preserves_failure_location(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, [frame(10), frame(11, me=player(1, hp=9500, hitstun=12)), frame(12)],
                  [sample(n) for n in (10, 11, 12)], [boundary(10, timer=54)])
            data = run(root)
            self.assertEqual(data['complete_matches'], 0)
            self.assertEqual(data['partial_captures'], 1)
            self.assertIsNone(data['win_rate'])
            c = data['captures'][0]
            self.assertIsNone(c['confirmed_punish'])
            self.assertIsNone(c['confirmed_anti_air'])
            self.assertIsNone(c['confirmed_combo'])
            self.assertIsNone(c['confirmed_false_recommendation'])
            self.assertEqual(c['contact_counts']['1:hit'], 1)
            excerpt = c['loss_excerpts'][0]
            self.assertEqual(excerpt['before']['location']['source'], 10)
            self.assertEqual(excerpt['at']['location']['source'], 11)
            self.assertEqual(excerpt['after']['location']['source'], 12)
            self.assertEqual(len(c['sources'][0]['sha256']), 64)

    def test_complete_round_does_not_imply_complete_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, [frame(10), frame(11)], [sample(10), sample(11)],
                  [boundary(10, timer=99, timer_ms=60), boundary(11, active=False, score=(1,0),
                   players=[player(1), player(2, hp=0)])])
            report = run(root)
            c = report['captures'][0]
            self.assertTrue(c['rounds'][0]['complete'])
            self.assertEqual(c['rounds'][0]['winner'], 1)
            self.assertFalse(c['complete_match'])
            self.assertIsNone(report['win_rate'])

    def test_missing_chunks_or_active_frame_gaps_preclude_complete_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, [frame(10), frame(12)], [sample(10), sample(12)],
                  [boundary(10, timer=99, timer_ms=60), boundary(12, active=False,
                   finish=True, score=(2,0), players=[player(1), player(2, hp=0)])], chunk=2)
            c = run(root)['captures'][0]
            self.assertFalse(c['complete_match'])
            self.assertEqual(c['missing_chunks'], [1])
            self.assertEqual(len(c['source_gaps']), 1)

    def test_actual_match_terminal_and_outcomes_required_for_win_rate(self):
        # Synthetic contract checks exercise the decoder only. They never join
        # real capture archives or support a reported match result.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, [frame(10), frame(11), frame(20,1), frame(21,1)],
                  [sample(10), sample(11), sample(20,1), sample(21,1)],
                  [boundary(10, timer=99, timer_ms=60), boundary(11, active=False, score=(1,0), players=[player(1),player(2,hp=0)]),
                   boundary(20,1,timer=99,timer_ms=60,score=(1,0)), boundary(21,1,active=False,finish=True,score=(2,0),
                    players=[player(1),player(2,hp=0)])])
            close(root,4,4)
            report=run(root)
            self.assertEqual(report['complete_matches'],1)
            self.assertEqual(report['wins'],1)
            self.assertEqual(report['win_rate'],1)

    def test_old_match_end_and_missing_or_error_status_are_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            frames=[frame(10),frame(11),frame(20,1),frame(21,1)]
            samples=[sample(10),sample(11),sample(20,1),sample(21,1)]
            boundaries=[boundary(10,timer=99,timer_ms=60),boundary(11,active=False,finish=True,score=(2,0),
                players=[player(1),player(2,hp=0)]),boundary(20,1,timer=99,timer_ms=60,score=(1,0)),
                boundary(21,1,active=False,score=(2,0),players=[player(1),player(2,hp=0)])]
            write(root,frames,samples,boundaries)
            close(root,4,4)
            self.assertFalse(run(root)['captures'][0]['complete_match'])
            boundaries[1]['fight_st']=5
            boundaries[1]['teams'][0]['mWinCount']=1
            boundaries[-1]['fight_st']=7
            write(root,frames,samples,boundaries)
            (root/'match-status-1.json').unlink()
            c=run(root)['captures'][0]
            self.assertFalse(c['complete_match'])
            close(root,4,4)
            path=root/'match-status-1.json'
            status=json.loads(path.read_text());status['error']='capture timeout';path.write_text(json.dumps(status))
            c=run(root)['captures'][0]
            self.assertFalse(c['complete_match'])
            self.assertIn('capture_error_before_verified_terminal',c['partial_reasons'])

    def test_native_identity_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, [frame(10, me=player(1,character=10))], [], [])
            r = run(root)
            self.assertEqual(r['captures'], [])
            self.assertEqual(len(r['rejected']), 1)
            self.assertIsNone(r['win_rate'])

    def test_readback_compares_emission_facing_and_independent_offsets(self):
        native = [frame(i, me=player(1,input_absolute=0,input_relative=0)) for i in range(10,17)]
        native[3]['players'][0]['input_absolute']=8
        native[3]['players'][0]['input_relative']=4
        decisions=[sample(10),sample(11,mask=4),sample(12)]
        # A decision sampled when facing right emits physical right (8),
        # independent of the later player's facing.
        for row in decisions:
            row['players'][0]['facing_right']=True
        for row in [*native,*decisions]:
            row['_loc']=dict(source=row['source'],round=row['round'])
        data=analyze_frames(native,decisions,1,training_offset=2)
        self.assertEqual(expected_absolute(4,True),8)
        self.assertEqual(expected_absolute(4,False),4)
        self.assertEqual(data['input_readback']['mask_seen_at_training_offset'],3)
        self.assertEqual(data['best_observed_transition_offsets'],[2])

    def test_closed_status_checks_final_chunk_list_and_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            write(root, [frame(10)], [sample(10)], [boundary(10,timer=40)])
            status=dict(id=1,state='idle',stop_time=999,identity=IDENTITY,command=COMMAND,paths=['match-1-1.json'],frames=1,samples=1)
            (root/'match-status-1.json').write_text(json.dumps(status))
            self.assertTrue(run(root)['captures'][0]['capture_status']['consistent'])
            status['paths'].append('match-1-2.json')
            (root/'match-status-1.json').write_text(json.dumps(status))
            c=run(root)['captures'][0]
            self.assertFalse(c['capture_status']['consistent'])
            self.assertIn('capture_status_incomplete_or_mismatched',c['partial_reasons'])

    def test_mode3_offline_cpu_is_accepted_but_two_humans_are_not(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            write(root,[frame(10)],[sample(10)],[boundary(10,timer=40)])
            path=root/'match-1-1.json';data=json.loads(path.read_text())
            data['identity']['mode']=3;data['samples'][0]['context']['mode']=3;data['boundaries'][0]['rule']['GameMode']=3
            path.write_text(json.dumps(data))
            r=run(root)
            self.assertEqual(r['native_modes'],[3]);self.assertEqual(r['partial_captures'],1)
            data['identity']['cpu']['ctrl']=0;path.write_text(json.dumps(data))
            r=run(root);self.assertEqual(r['captures'],[]);self.assertEqual(len(r['rejected']),1)

    def test_gzip_original_manifest_and_identical_raw_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            write(root,[frame(10)],[sample(10)],[boundary(10,timer=40)])
            raw=root/'match-1-1.json';content=raw.read_bytes()
            zipped=root/'match-1-1.json.gz';zipped.write_bytes(gzip.compress(content))
            manifest=root/'match-sha256-1.json'
            manifest.write_text(json.dumps({raw.name:hashlib.sha256(content).hexdigest()}))
            c=run(root)['captures'][0]
            self.assertEqual(c['frames'],1)
            self.assertEqual(c['sources'][0]['file'],zipped.name)
            self.assertEqual(c['sources'][0]['duplicate_copies'][0]['file'],raw.name)
            raw.write_bytes(content+b' ')
            r=run(root);self.assertEqual(r['captures'],[]);self.assertEqual(len(r['rejected']),1)

    def test_gzip_missing_or_wrong_sha_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            write(root,[frame(10)],[sample(10)],[boundary(10,timer=40)])
            raw=root/'match-1-1.json';content=raw.read_bytes();raw.unlink()
            (root/'match-1-1.json.gz').write_bytes(gzip.compress(content))
            r=run(root);self.assertEqual(r['captures'],[]);self.assertEqual(len(r['rejected']),1)
            (root/'match-sha256-1.json').write_text(json.dumps({'match-1-1.json':'f'*64}))
            r=run(root);self.assertEqual(r['captures'],[]);self.assertEqual(len(r['rejected']),1)

    def test_empty_lua_arrays_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write(root, {}, {}, [boundary(10,timer=40)])
            r=run(root)
            self.assertEqual(r['partial_captures'],1)
            self.assertIsNone(r['win_rate'])

    def test_score_chain_rejects_unknown_conflicting_or_preexisting_wins(self):
        for bad in ('jump','hp_conflict','preexisting','init_terminal','rule_mode','score_reversal'):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                frames,samples,boundaries=complete_fixture()
                if bad=='jump':
                    frames,samples=frames[:2],samples[:2]
                    boundaries=boundaries[:2]
                    boundaries[-1].update(fight_st=7,teams=[dict(mWinCount=2),dict(mWinCount=0)])
                elif bad=='hp_conflict':
                    boundaries[1]['hp']=[0,4000]
                elif bad=='preexisting':
                    boundaries[0]['teams'][0]['mWinCount']=1
                elif bad=='init_terminal':
                    boundaries[1]['fight_st']=1
                elif bad=='rule_mode':
                    boundaries[-1]['rule']['GameMode']=3
                elif bad=='score_reversal':
                    boundaries.insert(2,boundary(12,active=False,score=(0,0)))
                write(root,frames,samples,boundaries)
                close(root,len(frames),len(samples))
                report=run(root)
                self.assertEqual(report['complete_matches'],0)
                self.assertIsNone(report['win_rate'])

    def test_intro_source_reset_needs_unchanged_score_and_opening_timer(self):
        for case in ('normal','score','timer'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                frames,samples,boundaries=complete_fixture()
                intro=boundary(1,fight_st=2,timer=99)
                ready=boundary(0,fight_st=3,timer=98 if case=='timer' else 99,
                               score=(1,0) if case=='score' else (0,0))
                write(root,frames,samples,[intro,ready]+boundaries)
                close(root,len(frames),len(samples))
                self.assertEqual(run(root)['complete_matches'],int(case=='normal'))

    def test_result_screen_prefix_does_not_supply_new_round_score(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            frames,samples,boundaries=complete_fixture()
            previous=boundary(4115,1,active=False,finish=True,score=(0,2),time=100)
            init=boundary(0,active=False,score=(0,0),fight_st=1,is_fight_end=False,
                          fight_state_enum=dict(ROUND_INIT=1),timer=99,timer_ms=60,time=104)
            write(root,[],[],[previous],chunk=1)
            write(root,[],[],[init,dict(init,fight_st=2,source=1),dict(init,fight_st=3)],chunk=2)
            write(root,frames,samples,boundaries,chunk=3)
            close(root,len(frames),len(samples),paths=['match-1-1.json','match-1-2.json','match-1-3.json'])
            report=run(root)
            capture=report['captures'][0]
            self.assertTrue(capture['complete_match'])
            self.assertEqual(1,report['wins'])
            self.assertEqual([(0,[0,0],[1,0]),(1,[1,0],[2,0])],
                             [(r['round'],r['initial_score'],r['final_score']) for r in capture['rounds']])
            self.assertEqual(8,len(capture['boundaries']))
            self.assertEqual([capture['boundaries'][0]['_loc']],capture['excluded_prior_result_markers'])
            self.assertEqual((1,4115),(capture['boundaries'][0]['round'],capture['boundaries'][0]['source']))
            self.assertEqual((2,0),tuple(t['mWinCount'] for t in capture['boundaries'][-1]['teams']))

    def test_result_screen_prefix_requires_clear_restart_and_does_not_hide_gaps(self):
        for bad in ('prior_activity','prior_frame','prior_sample','multiple_results','reset_score',
                    'reset_state','reset_source','reset_timer','no_active_from_start','later_restart','missing_chunk',
                    'same_round_reset','post_score_reset','clock_regression','restart_without_rewind'):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                frames,samples,boundaries=complete_fixture()
                previous=boundary(4115,1,active=False,finish=True,score=(0,2),time=100)
                init=boundary(0,active=False,score=(0,0),fight_st=1,is_fight_end=False,
                              fight_state_enum=dict(ROUND_INIT=1),timer=99,timer_ms=60,time=104)
                prior_frames,prior_samples,prior_boundaries=[],[],[previous]
                if bad=='prior_activity': prior_boundaries.insert(0,boundary(4000,1,score=(0,1)))
                elif bad=='prior_frame': prior_frames.append(frame(4114,1))
                elif bad=='prior_sample': prior_samples.append(sample(4114,1))
                elif bad=='multiple_results': prior_boundaries.append(dict(previous,source=4116))
                elif bad=='reset_score': init['teams'][0]['mWinCount']=1
                elif bad=='reset_state': init['fight_st']=3
                elif bad=='reset_source': init['source']=1
                elif bad=='reset_timer': init['timer']=98
                elif bad=='no_active_from_start': frames=frames[1:]; samples=samples[1:]
                elif bad=='later_restart': boundaries.append(init)
                elif bad=='same_round_reset': boundaries[1:1]=[init,dict(boundaries[0])]
                elif bad=='post_score_reset': boundaries.insert(2,init)
                elif bad=='clock_regression': boundaries[0]['time']=99
                elif bad=='restart_without_rewind': boundaries.insert(1,dict(init,source=10))
                write(root,prior_frames,prior_samples,prior_boundaries,chunk=1)
                write(root,[],[],[init],chunk=2)
                last=4 if bad=='missing_chunk' else 3
                write(root,frames,samples,boundaries,chunk=last)
                close(root,len(frames)+len(prior_frames),len(samples)+len(prior_samples),
                      paths=['match-1-1.json','match-1-2.json',f'match-1-{last}.json'])
                report=run(root)
                capture=report['captures'][0]
                self.assertFalse(capture['complete_match'])
                self.assertIsNone(report['win_rate'])
                if bad in ('missing_chunk','later_restart','same_round_reset','post_score_reset',
                           'clock_regression','restart_without_rewind'):
                    self.assertEqual(1,len(capture['excluded_prior_result_markers']))
                else:
                    self.assertEqual([],capture['excluded_prior_result_markers'])

    def test_automation_requires_bound_start_and_unique_aligned_decisions_each_round(self):
        for bad in ('orphan','decisionless','round_missing','duplicate','start','partial_valid'):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                frames,samples,boundaries=complete_fixture()
                if bad=='orphan': samples=[sample(500)]
                elif bad=='decisionless':
                    samples=[sample(10)]
                    del samples[0]['decision']
                elif bad=='round_missing': samples=samples[:2]
                elif bad=='duplicate': samples.append(sample(20,1))
                elif bad=='partial_valid': samples=samples[1::2]
                write(root,frames,samples,boundaries)
                close(root,len(frames),len(samples))
                if bad=='start':
                    path=root/'match-status-1.json';data=json.loads(path.read_text());data['start_source']=11;path.write_text(json.dumps(data))
                report=run(root)
                self.assertEqual(report['complete_matches'],1)
                self.assertEqual(report['automated_complete_matches'],int(bad=='partial_valid'))
                self.assertFalse(report['captures'][0]['automation_sample_coverage_complete'])
                self.assertEqual(report['win_rate'],1 if bad=='partial_valid' else None)

    def test_mixed_manifest_checks_raw_chunks_and_bad_archives_rejected_per_capture(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            write(root,[frame(10)],[sample(10)],[boundary(10,timer=40)])
            raw=root/'match-1-1.json';content=raw.read_bytes();raw.unlink()
            zipped=root/'match-1-1.json.gz';zipped.write_bytes(gzip.compress(content))
            # A raw chunk in a different subdirectory still belongs to the same checksum manifest.
            sub=root/'raw';sub.mkdir();write(sub,[],[],[],chunk=2)
            manifest=root/'match-sha256-1.json'
            manifest.write_text(json.dumps({'match-1-1.json':hashlib.sha256(content).hexdigest(),'match-1-2.json':'0'*64}))
            self.assertEqual(len(run(root)['rejected']),1)
            manifest.write_text('[]')
            self.assertEqual(len(run(root)['rejected']),1)
            blob=bytearray(zipped.read_bytes());blob[10]|=6;zipped.write_bytes(blob)
            self.assertEqual(len(run(root)['rejected']),1)


if __name__ == '__main__':
    unittest.main()
