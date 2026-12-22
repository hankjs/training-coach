import json
from pathlib import Path
import unittest

from tools.roster_commands import (
    CATALOG, candidates, inventory, purchased_characters, recipes, summarize, reference_recipes,
)


class RosterCommandTests(unittest.TestCase):
    def test_reference_only_moves_do_not_invent_ids(self):
        missing=reference_recipes(32)
        plan=missing['reference-32-214MP-40']
        self.assertNotIn('target',plan)
        self.assertEqual(plan['command'],[[2,2],[10,2],[40,2]])
        self.assertFalse(reference_recipes(18))
        self.assertIn('roster-18-4+HP',recipes(18))
        self.assertIn('roster-18-3+HK',recipes(18))

    def test_every_catalog_fighter_gets_bounded_concrete_plans(self):
        catalog = json.loads(CATALOG.read_bytes())['characters']
        for fighter in catalog:
            with self.subTest(fighter=fighter):
                plans = recipes(fighter)
                self.assertTrue(plans)
                covered = set()
                for name, plan in plans.items():
                    self.assertEqual(plan['name'], name)
                    self.assertEqual(plan['slot'], 2)
                    self.assertEqual(plan['kind'], 'special')
                    targets = candidates(fighter, name)
                    self.assertEqual(plan['target'], min(targets))
                    covered.update(targets)
                    self.assertIn(plan['tail'], (150, 450))
                    self.assertLessEqual(len(plan['command']), 24)
                    self.assertLessEqual(33 + plan['tail'] + sum(n for _, n in plan['command']), 600)
                    for mask, duration in plan['command']:
                        self.assertTrue(0 <= mask < 1024)
                        self.assertTrue(1 <= duration <= 60)
                        self.assertFalse(mask & 1 and mask & 2)
                        self.assertFalse(mask & 4 and mask & 8)
                    self.assertGreaterEqual(plan['command'][-1][0], 16)
                self.assertEqual(covered, {action for action, kind in inventory(fighter).items()
                                           if kind == 'ground'})

    def test_ingrid_real_input_and_multi_candidate_group(self):
        plans = recipes(32)
        name = 'roster-32-236+LP'
        self.assertEqual(plans[name]['command'], [[2, 2], [6, 2], [20, 2]])
        self.assertEqual(candidates(32, name), (904,))
        name = 'roster-32-214+LP'
        self.assertEqual(plans[name]['command'], [[2, 2], [10, 2], [24, 2]])
        self.assertEqual(candidates(32, name), (969, 970, 971, 972, 973, 975, 976, 977, 980))
        self.assertEqual(candidates(32, 'roster-32-214+MP+HP'), (986, 1002, 1003, 1004))
        self.assertEqual(recipes(32, 1)[name]['slot'], 1)
        self.assertEqual(recipes(32, 1)[name]['command'], plans[name]['command'])
        plans[name]['command'][0][0] = 0
        self.assertEqual(recipes(32)[name]['command'][0], [2, 2])

    def test_charge_double_tap_half_circle_and_rotation(self):
        guile = recipes(18)
        self.assertEqual(guile['roster-18-[4]6+LP']['command'], [[8, 60], [20, 2]])
        self.assertEqual(guile['roster-18-[2]8+LK']['command'], [[2, 60], [129, 2]])
        self.assertEqual(guile['roster-18-[4]646+HP']['command'],
                         [[8, 60], [4, 2], [8, 2], [68, 2]])
        jp = recipes(7)
        self.assertEqual(jp['roster-7-22+LP']['command'], [[2, 2], [0, 2], [18, 2]])
        manon = recipes(5)
        self.assertEqual(manon['roster-5-63214+LP']['command'],
                         [[4, 2], [6, 2], [2, 2], [10, 2], [24, 2]])
        zangief = recipes(6)
        self.assertEqual(zangief['roster-6-360+LP']['command'],
                         [[4, 1], [6, 1], [2, 1], [10, 1], [8, 1], [9, 1], [17, 1]])

    def test_generic_button_expansion_and_explicit_pairs(self):
        ken = recipes(10)
        for name, mask in (('LP+MP', 52), ('LP+HP', 84), ('MP+HP', 100)):
            recipe = 'roster-10-236+' + name
            self.assertEqual(ken[recipe]['command'][-1], [mask, 2])
            self.assertEqual(candidates(10, recipe), (906,))
        ingrid = recipes(32)
        for name, target in (('LP+MP', 912), ('LP+HP', 913), ('MP+HP', 914)):
            self.assertEqual(candidates(32, 'roster-32-236+' + name), (target,))
        blanka = recipes(15)
        self.assertEqual(blanka['roster-15-214+LP+LK+MK']['command'][-1], [408, 2])

    def test_followups_and_unverified_setup_are_not_standalone(self):
        classified = inventory(10)
        self.assertEqual(classified[924], 'followup')
        self.assertEqual(inventory(32)[1021], 'airborne')
        self.assertEqual(inventory(6)[1218], 'conditional')  # 720
        self.assertEqual(inventory(13)[901], 'conditional')  # 6+P following stance
        self.assertEqual(classified[600], 'normal')
        self.assertEqual(classified[855], 'system')
        self.assertEqual(candidates(10, 'missing'), ())
        self.assertEqual(recipes(4)['roster-4-214+LP']['target'], 658)  # low-ID stance
        with self.assertRaises(ValueError):
            recipes(32, 3)

    def test_archive_roster_controls_selection(self):
        roster = {'characters': {'common': {'name': 'common'},
                                 '32': {'name': 'ingrid'}, '10': {'name': 'ken'}},
                  'excluded': ['yasmine', 'arjun']}
        self.assertEqual(purchased_characters(roster), (10, 32))
        self.assertEqual(set(summarize(roster)), {'10', '32'})


if __name__ == '__main__':
    unittest.main()
