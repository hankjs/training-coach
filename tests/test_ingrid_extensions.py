import json
import unittest

from tools.ingrid_extensions import candidates, pending, recipes
from tools.roster_commands import CATALOG
from tools.special_trials import recipes as legacy_recipes, validate
from tests.test_special_trials import trial


class IngridExtensionsTests(unittest.TestCase):
    def test_exact_command_bounds_and_no_legacy_duplicates(self):
        existing = {tuple(map(tuple, p['command'])) for p in legacy_recipes().values()
                    if p['slot'] == 1 and not p['name'].startswith('ingrid-ext-')}
        catalog = json.loads(CATALOG.read_bytes())['characters']['32']['actions']
        seen = set()
        for name, plan in recipes().items():
            self.assertEqual(plan['name'], name)
            self.assertEqual(plan['kind'], 'special')
            self.assertEqual(plan['slot'], 1)
            self.assertEqual(plan['target'], candidates(name)[0])
            self.assertTrue(all(str(action) in catalog for action in candidates(name)))
            self.assertIn(plan['tail'], (150, 450))
            sequence = tuple(map(tuple, plan['command']))
            self.assertNotIn(sequence, existing)
            self.assertNotIn(sequence, seen)
            seen.add(sequence)
            self.assertLessEqual(len(sequence), 24)
            self.assertLessEqual(33 + sum(n for _, n in sequence) + plan['tail'], 600)
            for mask, duration in sequence:
                self.assertTrue(0 <= mask < 1024)
                self.assertTrue(1 <= duration <= 60)
                self.assertFalse(mask & 1 and mask & 2)
                self.assertFalse(mask & 4 and mask & 8)
            self.assertGreaterEqual(sequence[-1][0], 16)
        self.assertEqual(len(seen), 82)

    def test_airborne_setup_uses_documented_windows(self):
        plans = recipes()
        neutral = plans['ingrid-ext-j8-4sp']
        forward = plans['ingrid-ext-j9-6sp']
        self.assertEqual(neutral['command'], [[1, 3], [0, 19], [40, 2]])
        self.assertEqual(forward['command'], [[5, 3], [0, 19], [36, 2]])
        self.assertIn(1023, candidates(neutral['name']))
        self.assertIn(1036, candidates(forward['name']))  # zero-stock equivalent
        self.assertIn(1072, candidates(forward['name']))
        od = plans['ingrid-ext-j9-214-l+m']
        self.assertEqual(od['command'], [[5, 3], [0, 19], [2, 2], [10, 2], [152, 2]])
        self.assertLess(sum(n for _, n in od['command'][:-1]), 30)
        self.assertIn(1092, candidates(od['name']))
        self.assertEqual(plans['ingrid-ext-j8-h']['target'], 655)

    def test_modern_od_uses_native_attack_bits(self):
        plans = recipes()
        self.assertEqual(plans['ingrid-ext-236-l+m']['command'], [[2, 2], [6, 2], [148, 2]])
        self.assertEqual(plans['ingrid-ext-214-m+h']['command'], [[2, 2], [10, 2], [392, 2]])
        self.assertEqual(plans['ingrid-ext-22-l+h']['command'], [[2, 2], [0, 2], [274, 2]])
        self.assertEqual(plans['ingrid-ext-6-lmh']['command'], [[404, 2]])
        self.assertEqual(plans['ingrid-ext-sp-hold-24']['target'], 905)

    def test_held_flare_keeps_button_continuous_and_stock_build_releases(self):
        plans = recipes()
        for held in (30, 95, 145):
            plan = plans[f'ingrid-ext-1sp-hold-{held}']
            self.assertEqual({mask for mask, _ in plan['command']}, {42})
            self.assertEqual(sum(duration for _, duration in plan['command']), held)
            self.assertEqual(candidates(plan['name']), (975, 976, 977, 980))
        plan = plans['ingrid-ext-stock2-j9-6sp']
        self.assertEqual(plan['command'][:4], [[42, 2], [0, 56]] * 2)
        self.assertEqual(plan['command'][4:], [[5, 3], [0, 19], [36, 2]])

    def test_followup_target_excludes_preceding_action(self):
        plans = recipes()
        medium = plans['ingrid-ext-670-to-671-delay16']
        self.assertEqual(medium['command'], [[136, 2], [0, 16], [128, 2]])
        self.assertEqual(candidates(medium['name']), (671,))
        heavy = plans['ingrid-ext-674-to-675-delay8']
        self.assertEqual(heavy['command'], [[264, 2], [0, 8], [256, 2]])
        self.assertEqual(candidates(heavy['name']), (675,))
        jump = plans['ingrid-ext-j9-655-to-656-delay16']
        self.assertEqual(candidates(jump['name']), (656,))

    def test_complete_heavy_and_close_followup_probes(self):
        plans = recipes()
        self.assertEqual(plans['ingrid-ext-5-618']['command'], [[256, 2]])
        self.assertEqual(plans['ingrid-ext-5-618']['target'], 618)
        # The existing 3H recipe already allows a complete neutral whiff.
        self.assertEqual(plans['ingrid-ext-3-643']['command'], [[262, 2]])
        self.assertEqual(plans['ingrid-ext-3-643']['tail'], 150)
        medium = plans['ingrid-ext-670-to-671-close']
        self.assertEqual(medium['command'], [[4, 37], [0, 16], [136, 2], [0, 18], [128, 2]])
        self.assertEqual(candidates(medium['name']), (671,))
        heavy = plans['ingrid-ext-674-to-675-close']
        self.assertEqual(heavy['command'], [[4, 48], [0, 16], [264, 2], [0, 25], [256, 2]])
        self.assertEqual(candidates(heavy['name']), (675,))
        for name, parent in ((medium['name'], 670), (heavy['name'], 674)):
            data = trial(name)
            self.assertIsNone(validate(data)[-1])
            presses = [i for i, frame in enumerate(data['frames'])
                       if frame['players'][0]['input_relative'] >= 16]
            for i in presses[:2]:
                data['frames'][i]['players'][0]['action_id'] = parent
            self.assertEqual(validate(data)[-1], presses[2])

    def test_super_aliases_and_pending_contexts(self):
        plans = recipes()
        self.assertEqual(plans['ingrid-ext-sa-1200-motion']['tail'], 450)
        self.assertIn(1201, candidates('ingrid-ext-sa-1200-motion'))
        self.assertIn(1219, candidates('ingrid-ext-sa-1217-motion'))
        self.assertIn(1296, candidates('ingrid-ext-sa-1287-motion'))
        all_targets = {action for name in plans for action in candidates(name)}
        self.assertTrue(set(pending()['dark_ingrid_setup']).isdisjoint(all_targets))
        self.assertTrue({912, 914}.issubset(pending()['auto_button_mapping']))
        self.assertEqual(candidates('unknown'), ())
        self.assertEqual(recipes(2)['ingrid-ext-j9-6sp']['slot'], 2)
        with self.assertRaises(ValueError):
            recipes(3)


if __name__ == '__main__':
    unittest.main()
