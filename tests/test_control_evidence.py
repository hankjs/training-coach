import unittest
from tools.control_evidence import notation, paired, segment


class EvidenceTest(unittest.TestCase):
    def test_single_tap_grounded_only(self):
        self.assertEqual(notation([[32, 2]], 'modern'), 'SP')
        self.assertEqual(notation([[2, 2], [6, 2], [20, 2]], 'classic'), '236+LP')
        self.assertEqual(notation([[296, 2]], 'modern'), '4+SP+H')
        self.assertIsNone(notation([[32, 24]], 'modern'))
        self.assertIsNone(notation([[16, 2],[32, 2]], 'modern'))
        self.assertIsNone(notation([[16, 2],[0, 2],[32, 2]], 'modern'))
        self.assertIsNone(notation([[5, 2],[32, 2]], 'modern'))

    def test_idle_keeps_action_id_and_neutral_between_down_taps(self):
        self.assertEqual(notation([[2,2], [0,2], [130,2]], 'classic'), '22+LK')
        idle = dict(action_frame=0, action_id=1, state_name='FOOTWORK')
        active = dict(action_frame=0, action_id=670, state_name='ATCK')
        end = dict(idle, action_id=670)
        self.assertEqual(segment([idle, active, active, end, end], 1), (1, 3))
        self.assertIsNone(segment([idle, active, active], 1))

    def test_conflicting_command_is_not_a_shared_route(self):
        rows = self.records()
        for row in rows[:2]:
            row['expected'] = 986
        alternatives = [dict(r, recipe='alt', command='214+MP', actions=[986], expected=None)
                        for r in rows[:2]]
        conflict = paired(rows + alternatives, 'build')[-1]
        self.assertEqual(conflict['evidence_kind'], 'observed_conflict')
        self.assertIsNone(conflict['modern'])

    def records(self):
        return [dict(style=style, command=cmd, recipe=style, wait=w, sha=style+str(w),
                     actions=[904,900], body='box1', clock='111', opponent=opp, loss=damage)
                for style, cmd, opp, damage in [('classic','236+LP',32,700),('modern','SP',10,560)]
                for w in (16,33)]

    def test_trajectory_and_damage_independent(self):
        row, = paired(self.records(), 'build')
        self.assertEqual(row['action_id'], 904)
        self.assertTrue(row['same_actor_motion_and_boxes'])
        self.assertFalse(row['damage_transfer_allowed'])
        self.assertFalse(row['same_opponent'])
        self.assertEqual([o['loss'] for o in row['observations']], [700,560])

    def test_do_not_merge_hold_branch_or_unstable_pair(self):
        rows = self.records()
        self.assertFalse(paired(rows[:-1], 'build'))
        rows[2]['body'] = 'box2'
        self.assertFalse(paired(rows, 'build'))
        rows[3]['body'] = 'box2'
        self.assertFalse(paired(rows, 'build')[0]['same_actor_motion_and_boxes'])
        for r in rows[2:]:
            r['actions'] = [904,901]
        self.assertFalse(paired(rows, 'build'))
