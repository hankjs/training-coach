import unittest

from tools.motion_condition_review import adjacent_points, condition_route, gap_review


class MotionConditionReviewTests(unittest.TestCase):
    def test_disconnected_observations_keep_each_transition(self):
        points = [
            dict(distance=.5, hits=3, misses=0),
            dict(distance=.6, hits=0, misses=3),
            dict(distance=.7, hits=2, misses=1),
            dict(distance=.8, hits=3, misses=0),
            dict(distance=.9, hits=3, misses=0),
            dict(distance=1., hits=0, misses=3),
        ]
        self.assertEqual(adjacent_points(points), [(.5, .6), (.6, .7), (.7, .8), (.9, 1.)])

    def test_recipe_missing_candidate_is_not_passed_as_form(self):
        row = dict(character='ingrid', recipe='reference-32-214MP-40',
                   control='classic', reference_probe=True)
        self.assertEqual(condition_route(row)[0], 'candidate_id_missing')
        row.update(reference_probe=False, recipe='roster-32-214214+HK')
        self.assertEqual(condition_route(row)[0], 'form')

    def test_duplicate_native_gap_and_side_mismatch_rejected(self):
        group = dict(character_id=32, native_style=0, native_source_sha256='digest',
                     actions_by_command_category={'unknown': [123]}, state='other_side_observed')
        row = dict(character_id=32, native_style=0, action_id=123, native_source_sha256='digest',
                   observed_scope={'action_frame_count': 4})
        queue = dict(native_action_gaps=dict(groups=[group], counts={'other_side_observed': 1},
                                               side_tasks={'offline_reuse_p1': [row]}))
        key = ('32', 0, 123, 'digest')
        inventory = {key: {'character_id': '32', 'action_id': 123, 'native_style': 0}}
        obs = {('32', 123): {1: 4}}
        result = gap_review(queue, [], inventory, {}, obs, {('32', 123)}, [])
        self.assertEqual(result[0]['route'], 'reuse_observed_other_side_form_pending')
        self.assertEqual(result[0]['p1_reuse_scope']['action_frame_count'], 4)
        with self.assertRaisesRegex(ValueError, 'Side audit differs'):
            gap_review(queue, [], inventory, {}, obs, set(), [])
        queue['native_action_gaps']['groups'].append(group)
        with self.assertRaisesRegex(ValueError, 'Duplicate queued native definition'):
            gap_review(queue, [], inventory, {}, obs, {('32', 123)}, [])


if __name__ == '__main__':
    unittest.main()
