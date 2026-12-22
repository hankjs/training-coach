import unittest

from tools.normal_control_evidence import modern_notation, pair, trace


def recording(complete=True, mask=128, action=615, airborne=False):
    boxes = dict(complete=True, errors=0, source='collision_infos', hurt=[],
                 strike=[dict(left=0, right=1, bottom=0, top=1, type_flag=0)])
    frames = []
    for i in range(5 if complete else 4):
        attack = 1 <= i <= 3
        actor = dict(action_id=action if attack else 1, action_frame=i-1 if attack else 0,
                     state_name='ATCK' if attack else 'FOOTWORK',
                     input_relative=mask if i in (1, 2) else 0,
                     y=1 if airborne else 0, x=0, hp=1000, hitstop=0,
                     hitstun=0, blockstun=0, facing_right=True, boxes=boxes,
                     character=32, style='modern')
        target = dict(hp=1000, hitstop=0, hitstun=0, blockstun=0, character=10)
        frames.append(dict(players=[actor, target], source_frame=100+i,
                           battle_instance='instance', segment_key='segment'))
    return dict(frames=frames)


class NormalControlEvidenceTest(unittest.TestCase):
    def test_notation_uses_only_direct_modern_buttons(self):
        self.assertEqual(modern_notation(128, False), 'M')
        self.assertEqual(modern_notation(130, False), '2+M')
        self.assertEqual(modern_notation(262, False), '3+H')
        self.assertEqual(modern_notation(16, True), 'j.L')
        self.assertIsNone(modern_notation(32, False))
        self.assertIsNone(modern_notation(16 | 128, False))
        self.assertIsNone(modern_notation(130, True))

    def test_raw_action_onset_and_partial_segment(self):
        data = recording(complete=False)
        r = trace(data, 1, 1, 615, 128, 'M', 'source')
        self.assertFalse(r['complete'])
        self.assertEqual(r['segments'], [dict(action_id=615, first=0, last=2)])
        self.assertEqual(r['input_source_frame'], 101)
        data['frames'][2]['players'][0]['input_relative'] = 16
        self.assertIsNone(trace(data, 1, 1, 615, 128, 'M', 'source'))

    def test_contact_or_invalid_onset_is_not_a_shapes_sample(self):
        data = recording()
        data['frames'][2]['players'][1]['hp'] -= 1
        self.assertIsNone(trace(data, 1, 1, 615, 128, 'M', 'source'))
        data = recording()
        data['frames'][1]['players'][0]['action_frame'] = 1
        self.assertIsNone(trace(data, 1, 1, 615, 128, 'M', 'source'))
        self.assertIsNone(trace(recording(), 1, 1, 615, 128, 'j.M', 'source'))

    def test_requires_two_distinct_modern_trials_and_reports_limits(self):
        m = trace(recording(), 1, 1, 615, 128, 'M', 'modern1')
        c = dict(m, style='classic', slot=2, command='MK', sha='classic',
                 origin=('classic', 'segment', 1))
        self.assertIsNone(pair('ingrid', 'build', [c], [m]))
        alias = dict(m, sha='modern2')
        self.assertIsNone(pair('ingrid', 'build', [c], [m, alias]))
        another = dict(alias, origin=('instance', 'second', 100))
        result = pair('ingrid', 'build', [c], [m, another])
        self.assertTrue(result['same_actor_motion_and_boxes'])
        self.assertFalse(result['damage_transfer_allowed'])
        self.assertEqual(result['observations'][1]['samples'], 2)
        variant = dict(another, sha='modern3', origin=('instance', 'third', 100), body='different')
        result = pair('ingrid', 'build', [c], [m, another, variant])
        self.assertTrue(result['same_action_clock'])
        self.assertFalse(result['same_actor_motion_and_boxes'])
        self.assertEqual(result['observations'][1]['reviewed_samples'], 3)
        self.assertEqual(len(result['observations'][1]['actor_segment_variants']), 2)
        another['complete'] = False
        result = pair('ingrid', 'build', [c], [m, another])
        self.assertFalse(result['same_action_clock'])
        self.assertFalse(result['same_actor_motion_and_boxes'])
        another['actions'] = [618]
        self.assertIsNone(pair('ingrid', 'build', [c], [m, another]))
