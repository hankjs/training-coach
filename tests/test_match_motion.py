import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from tools import cpu_match_audit as audit
from tools import match_motion as motion
from tools.archive_io import digest


def player(character, facing, x, action, state, age, mask, hp=10000, stun=0, block=0):
    return dict(character=character, style='modern' if character == 32 else 'classic', facing_right=facing,
                x=x, y=0, action_id=action, state_name=state, action_frame=age, input_relative=mask,
                input_absolute=audit.expected_absolute(mask, facing), hp=hp, hitstop=0,
                hitstun=stun, blockstun=block)


def match_frames(mirror=False):
    sign = -1 if mirror else 1
    fs = []
    for source in range(9, 19):
        owned = player(32, not mirror, 0, 5, 'SIT', source-6, 10)
        if 13 <= source <= 16:
            owned.update(action_id=640, state_name='ATCK', action_frame=source-13,
                         input_relative=130 if source == 13 else 0,
                         input_absolute=audit.expected_absolute(130 if source == 13 else 0, not mirror))
        if source >= 17:
            owned.update(action_id=1, state_name='FOOTWORK', action_frame=source-17)
        target = player(10, mirror, sign*(1.5-(source-9)*.047), 9, 'WALK', source-8, 4,
                        hp=9500 if source >= 15 else 10000, stun=15 if source == 15 else 0)
        fs.append(dict(source=source, round=0, players=[owned,target],
                       _loc=dict(file='match.json.gz', source=source, round=0, index=len(fs))))
    return fs


def match_samples(frames):
    samples = copy.deepcopy(frames[:2])
    for row, mask in zip(samples, (10, 130)):
        row['decision'] = dict(relative_mask=mask, topic='neutral', command='test')
    return samples


class MatchMotionTests(unittest.TestCase):
    def test_actual_match_delay_and_contacts(self):
        frames = match_frames()
        rows = motion.match_edges(frames, match_samples(frames), 1)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['group'], 'crouch_medium_vs_approach')
        self.assertEqual(row['native_delay']['observed_offset'], 3)
        self.assertEqual(row['status'], 'native_start_confirmed')
        self.assertEqual(row['contact_result'], 'hit')
        self.assertEqual(row['interval']['observations'][0]['at']['location']['source'], 15)
        self.assertEqual(row['geometry']['known_frames'], 0)
        self.assertAlmostEqual(row['alignment'][-1]['players'][1]['position_change'][0], -.141)

    def test_readback_without_start_and_unknown_hp_only(self):
        frames = match_frames()
        frames[4]['players'][0].update(action_id=5, state_name='SIT', action_frame=7)
        row = motion.match_edges(frames, match_samples(frames), 1)[0]
        self.assertEqual(row['status'], 'no_native_start_at_readback')
        self.assertEqual(row['native_delay']['observed_offset'], 3)
        frames = match_frames()
        frames[6]['players'][1]['hitstun'] = 0
        row = motion.match_edges(frames, match_samples(frames), 1)[0]
        self.assertEqual(row['contact_result'], 'damage_unknown')

    def test_native_binding_and_wrong_offset(self):
        frames = match_frames()
        samples = match_samples(frames)
        samples[1]['players'][0]['x'] += .01
        with self.assertRaisesRegex(ValueError, 'do not bind'):
            motion.match_edges(frames, samples, 1)
        frames[3]['players'][0]['input_absolute'] = 130
        row = motion.match_edges(frames, match_samples(frames), 1)[0]
        self.assertEqual(row['reason'], 'native_input_transition_unconfirmed')
        self.assertNotIn('observed_offset', row['native_delay'])

    def test_missing_or_invalid_native_readback_is_unresolved(self):
        for index in (3,4):
            for value in ('missing',None,False):
                frames=match_frames()
                player=frames[index]['players'][0]
                if value=='missing':
                    del player['input_absolute']
                else:
                    player['input_absolute']=value
                row=motion.match_edges(frames,match_samples(frames),1)[0]
                self.assertEqual('decision_unresolved',row['status'])
                self.assertEqual('native_input_transition_unconfirmed',row['reason'])
                self.assertNotIn('observed_offset',row['native_delay'])
                self.assertNotIn('contact_result',row)
                self.assertIs(row['native_delay']['previous_readback_absolute' if index==3 else 'observed_absolute'],
                              None if value=='missing' else value)

    def test_training_anchor_and_mirror_comparison(self):
        match = match_frames()
        original = motion.match_edges(match, match_samples(match), 1)[0]
        mirrored = motion.training_edges(match_frames(mirror=True), 1)[0]
        self.assertEqual(mirrored['alignment_basis'], 'native_press_minus_3_simulated_decision')
        self.assertEqual(mirrored['source'], 13)
        same = motion.compare(original, mirrored)
        self.assertTrue(same['same_sampled_movement_window'])
        self.assertTrue(same['target_contact_result_match'])
        mirrored['alignment'][1]['players'][1]['frame_displacement'][0] += .01
        self.assertFalse(motion.compare(original, mirrored)['same_sampled_movement_window'])
        self.assertTrue(motion.compare(original, mirrored)['same_native_action_path'])
        mirrored['alignment'][1]['players'][1]['action_frame'] += 1
        self.assertFalse(motion.compare(original, mirrored)['same_action_age_and_input_path'])

    def test_geometry_is_independent_of_contact(self):
        row = match_frames()[4]
        box = dict(left=.5, right=1.5, bottom=.3, top=.6)
        row['players'][0]['boxes'] = dict(complete=True, errors=0, strike=[box])
        row['players'][1]['boxes'] = dict(complete=True, errors=0, hurt=[dict(box)])
        self.assertTrue(motion.overlap(row,1))
        row['players'][1]['boxes']['hurt'][0]['bottom'] = .6
        self.assertFalse(motion.overlap(row,1))
        row['players'][1]['boxes']['complete'] = False
        self.assertIsNone(motion.overlap(row,1))
        row['players'][1]['boxes']['complete'] = True
        row['players'][0]['boxes']['errors'] = 1
        self.assertIsNone(motion.overlap(row,1))
        row['players'][0]['boxes']['errors'] = 0
        del row['players'][0]['boxes']['strike']
        self.assertIsNone(motion.overlap(row,1))

    def test_mirror_with_later_facing_or_stun_difference(self):
        frames = match_frames()
        original = motion.match_edges(frames, match_samples(frames), 1)[0]
        mirrored_frames = match_frames(mirror=True)
        for frame in mirrored_frames[2:]:
            for p in frame['players']:
                p['facing_right'] = not p['facing_right']
                p['input_absolute'] = audit.expected_absolute(p['input_relative'],p['facing_right'])
        mirrored = motion.training_edges(mirrored_frames,1)[0]
        self.assertFalse(motion.compare(original,mirrored)['same_normalized_facing_and_height'])
        self.assertFalse(motion.compare(original,mirrored)['same_sampled_movement_window'])
        mirrored = motion.training_edges(match_frames(mirror=True),1)[0]
        mirrored['alignment'][2]['players'][0]['hitstop'] = 1
        result = motion.compare(original,mirrored)
        self.assertFalse(result['same_stun_and_hitstop_path'])
        self.assertFalse(result['same_sampled_movement_window'])

    def test_dual_training_sha_and_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'special-1-1.json.gz'
            receipt_path = root/'special-1-1.json.summary.json'
            trial = dict(kind='special', slot=1, name='d2-walk-test', total=6, wait=1, tail=1,
                         command=[[10,3],[130,1]], secondary=[[4,5]],
                         steps=[dict(relative_mask=m,frames=n) for m,n in [(0,1),(10,3),(130,1),(0,1)]],
                         secondary_steps=[dict(relative_mask=m,frames=n) for m,n in [(0,1),(4,5)]])
            fs = []
            for i,(a,b) in enumerate(zip(motion.expanded(trial['steps']),motion.expanded(trial['secondary_steps']))):
                fs.append(dict(source_frame=100+i, frame=200+i, round=0, build_label=audit.BUILD,
                               clock_direction=1, segment_key='x', battle_instance=1, matchup_key='32:modern:10:classic:'+audit.BUILD,
                               paused=i==0, recording_playing=False, context=dict(mode=2,training_verified=True,
                                 network_checked=True,network_battle=False),
                               players=[player(32, True, -1, 5, 'SIT', i, a),
                                        player(10, False, 1, 9, 'WALK', i, b)]))
            data = dict(trial=trial, frames=fs, summary=dict(status='completed',secondary_status='completed',total=6,
                                native=dict(samples=len(fs),duplicates=0,calls=len(fs)-1,source=fs[-1]['source_frame'])))
            def write():
                raw = json.dumps(data).encode()
                path.write_bytes(gzip.compress(raw))
                receipt_path.write_text(json.dumps(dict(sha256=digest(raw),file=path.name,
                                                        recipe=trial['name'],frames=len(fs))))
            write()
            self.assertEqual(len(motion.load_training(path,receipt_path)[2]), 10)
            receipt = json.loads(receipt_path.read_text())
            receipt['sha256'] = '0'*64
            receipt_path.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, 'checksum'):
                motion.load_training(path,receipt_path)
            fs[2]['players'][1]['input_relative'] = 0
            write()
            with self.assertRaisesRegex(ValueError, 'native input'):
                motion.load_training(path,receipt_path)


if __name__ == '__main__':
    unittest.main()
