import unittest

from tools.compile_ranked_tradeoffs import aggregate, samples


def example():
    def actor(side):
        return dict(player=side, hp=[[0, 10000]], actions=[[0, 612, 61]], x=[[0, 10]],
                    inputs=[[0, 0]], drive=[[0, 60000]], super=[[0, 30000]], cornered=[], marks=[])
    me, other = actor(1), actor(2)
    me.update(marks=[[20, 'punishCounter']], drive=[[0, 50000], [20, 20000], [21, 24000]],
              super=[[0, 10000], [23, 0], [30, 3000]])
    other.update(hp=[[0, 10000], [20, 9000], [30, 8000]], cornered=[[15, 26]])
    combo = dict(round=0, player=1, startSeconds=20/60, endSeconds=30/60, damage=2000)
    timeline = dict(fps=60, truncated=False, frameOffsetSeconds=0, players=[me, other],
                    rounds=[dict(round=0, startFrame=0, endFrame=60)])
    return dict(timeline=dict(source=timeline), combos=dict(source=[combo])), me, other, combo


class RankedTradeoffs(unittest.TestCase):
    def events(self, obs):
        return list(samples(obs, {1: ('ryu', 'classic')}))

    def test_recovery_does_not_mask_cost(self):
        obs, me, other, combo = example()
        group = ('ryu', 'classic', 612, True)
        self.assertEqual(self.events(obs), [('drive', group, True, True), ('sa', group, False, True)])
        me.update(marks=[[20, 'whiffPunish']], drive=[[0, 30000], [19, 29999]],
                  super=[[0, 30000], [31, 0]])
        self.assertEqual(self.events(obs), [('sa', group, True, False)])
        self.assertEqual(list(samples(obs, {})), [])

    def test_missing_initial_value_does_not_wrap_to_last(self):
        obs, me, _, _ = example()
        me['drive'] = [[20, 50000], [50, 60000]]
        with self.assertRaisesRegex(ValueError, 'pre-contact'):
            self.events(obs)

    def test_only_matching_nonterminal_punishes(self):
        for issue in ('trade', 'ko', 'mark', 'time', 'damage', 'ordinary'):
            obs, me, other, combo = example()
            if issue == 'trade':
                me['hp'].append([20, 9900])
            elif issue == 'ko':
                other['hp'][-1][1] = 0
                combo['damage'] = 10000
            elif issue == 'mark':
                other['marks'], me['marks'] = me['marks'], []
            elif issue == 'time':
                combo['startSeconds'] = 19/60
            elif issue == 'damage':
                combo['damage'] = 1999
            else:
                me['marks'] = [[20, 'counterHit']]
            self.assertEqual(self.events(obs), [], issue)

    def test_paired_group_weight_and_separation(self):
        events = []
        g = ('ryu', 'classic', 612, True)
        for resource in ('drive', 'sa'):
            events.extend([(resource, g, False, False)] * 8)
            events.append((resource, g, True, True))
            for alt in [('ken', 'classic', 612, True), ('ryu', 'modern', 612, True),
                        ('ryu', 'classic', 613, True), ('ryu', 'classic', 612, False)]:
                events.append((resource, alt, False, True))
            events.append((resource, alt, True, True))
        for entry in aggregate(events).values():
            self.assertEqual(entry, dict(low=.5, high=1, groups=2))
        with self.assertRaisesRegex(ValueError, 'no matched'):
            aggregate(events[:8])
