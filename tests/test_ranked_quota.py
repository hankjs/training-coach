"""Synthetic quota allocation with mirror games and historical rank snapshots."""

from collections import Counter
from itertools import product
import random
import unittest

from tools.ranked_quota import assign_matches, select_quota


class RankedQuotaTests(unittest.TestCase):
    def test_mirror_augmenting_path_recovers_capacity(self):
        matches = [('one', ('A', 'B')), ('two', ('B', 'C')), ('z-three', ('A', 'B'))]
        assigned = assign_matches(matches, ('A', 'B', 'C'), per_player=1)
        self.assertEqual(assigned, {'one': 'A', 'two': 'C', 'z-three': 'B'})
        self.assertEqual(Counter(assigned.values()), {'A': 1, 'B': 1, 'C': 1})
        self.assertEqual(assign_matches(reversed(matches), ('C', 'B', 'A'), per_player=1), assigned)

    def test_fixed_cohort_matching_is_maximal_on_small_exhaustive_cases(self):
        rng = random.Random(2026)
        players = ('A', 'B', 'C', 'D')
        for _ in range(80):
            matches = [(str(i), tuple(rng.sample(players, rng.randint(1, 2)))) for i in range(7)]
            cohort = set(rng.sample(players, rng.randint(1, 4)))
            capacity = rng.randint(1, 2)
            options = [(None, *(uid for uid in eligible if uid in cohort)) for _, eligible in matches]
            maximum = max(sum(uid is not None for uid in assigned)
                          for assigned in product(*options)
                          if all(n <= capacity for n in Counter(uid for uid in assigned if uid is not None).values()))
            assignment = assign_matches(matches, cohort, per_player=capacity)
            self.assertEqual(len(assignment), maximum)
            for replay, eligible in matches:
                if replay in assignment:
                    self.assertIn(assignment[replay], eligible)
                    self.assertIn(assignment[replay], cohort)
            self.assertTrue(all(n <= capacity for n in Counter(assignment.values()).values()))

    def test_historical_accounts_with_footage_outrank_zero_game_accounts(self):
        active = [f'account-{i:02d}' for i in range(50)]
        extra = [f'extra-{i}' for i in range(5)]
        ranks = {uid: 25 for uid in active} | {uid: 1 for uid in extra}
        matches = [(f'{uid}-{n}', (uid,)) for uid in active for n in range(11)]
        cohort, assignment = select_quota(matches, ranks)
        self.assertEqual(cohort, active)
        self.assertEqual(len(assignment), 500)
        self.assertEqual(Counter(assignment.values()), dict.fromkeys(active, 10))
        self.assertEqual(select_quota(reversed(matches), dict(reversed(list(ranks.items())))),
                         (cohort, assignment))

    def test_historical_mirror_overlap_can_replace_account_for_more_unique_matches(self):
        established = [f'fixed-{i:02d}' for i in range(48)]
        ranks = dict.fromkeys(established + ['A', 'B', 'C'], 2)
        matches = [(f'{uid}-{n}', (uid,)) for uid in established for n in range(10)]
        matches += [(f'mirror-{n}', ('A', 'B')) for n in range(10)]
        matches += [(f'single-{n}', ('C',)) for n in range(4)]
        cohort, assignment = select_quota(matches, ranks)
        self.assertEqual(len(cohort), 50)
        self.assertIn('C', cohort)
        self.assertEqual(len(set(cohort) & {'A', 'B'}), 1)
        self.assertEqual(len(assignment), 494)
        self.assertEqual(Counter(assignment.values())['C'], 4)
        self.assertEqual(select_quota(reversed(matches), dict(reversed(list(ranks.items())))),
                         (cohort, assignment))

    def test_no_account_can_fill_another_account_shortfall(self):
        matches = [(str(i), ('A',)) for i in range(20)] + [('mirror', ('A', 'B'))]
        cohort, assignment = select_quota(matches, {'A': 50, 'B': 50, 'C': 1})
        self.assertEqual(cohort, ['A', 'B', 'C'])
        self.assertEqual(Counter(assignment.values()), {'A': 10, 'B': 1})
        self.assertEqual(len(assignment), 11)

    def test_duplicate_replay_rows_cannot_inflate_quota(self):
        matches = [('game', ('A',)), ('game', ('A', 'B')), ('game', ('B',))]
        cohort, assignment = select_quota(matches, {'A': 1, 'B': 1})
        self.assertEqual(set(cohort), {'A', 'B'})
        self.assertEqual(len(assignment), 1)
        self.assertIn(assignment['game'], cohort)
