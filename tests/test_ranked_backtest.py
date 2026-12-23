import json
import unittest
from copy import deepcopy

from tools.ranked_backtest import cases, evaluate, holdout
from tools.compile_ranked_normals import NORMALS, read_normals


def replay():
    players = []
    for side in (1, 2):
        players.append(dict(player=side, actions=[[0, 1, 125], [125, 608, 66]], inputs=[[0, 0]],
                            hp=[[0, 9000], [124, 1800], [126, 0]], drive=[[0, 50000]],
                            super=[[0, 10000]], x=[[0, 5*side]], airborne=[], stun=[], burnout=[]))
    timeline = dict(fps=60, frameOffsetSeconds=-10/60, truncated=False, players=players, rounds=[
        dict(round=0, startFrame=10, endFrame=99), dict(round=1, startFrame=110, endFrame=190)])
    event = dict(player=2, frame=115, seconds=115/60, round=1, actionId=608, mechanic='normal', label='5HP',
                 detail='stand', confidence='high', labelConfidence='high')
    return dict(clocks=dict(report_events=dict(video_offset_seconds_raw=0)),
                identity=dict(players=[dict(side=i, source_character_id=1, source_controls=style)
                                       for i, style in [(1, 'modern'), (2, 'classic')]]),
                observations=dict(timeline=dict(source=timeline), actions=dict(source=dict(events=[event]))))


class RankedBacktest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = read_normals(NORMALS)

    def setUp(self):
        self.doc = replay()
        self.events = self.doc['observations']['actions']['source']['events']
        self.foe, self.me = self.doc['observations']['timeline']['source']['players']
        self.foe['actions'] = [[0, 1, 191]]
        self.me['hp'] = [[0, 9000]]

    def rows(self):
        return list(cases(self.doc, self.tables))

    def test_second_round_side_two_and_style_specific_routes(self):
        self.assertEqual(self.rows(), [(1, 'classic', 64, 608, 50000, 10000, 1800)])
        self.assertEqual(evaluate(self.rows()), ['estimated_ko_free'])
        self.doc['identity']['players'][1]['source_controls'] = 'modern'
        self.assertEqual(self.rows()[0][2], 256)
        self.assertEqual(evaluate(self.rows()), ['route_free'])

    def test_future_changes_and_outcome_do_not_enter_decision(self):
        before = self.rows()
        self.foe['hp'][-1] = [126, 1800]
        self.me['drive'].append([126, 0])
        self.me['super'].append([126, 0])
        self.me['actions'][1][2] = 10
        self.me['actions'].append([135, 701, 56])
        self.events[0]['outcome'] = {'frame': 126, 'damage': 9999}
        self.assertTrue(before)
        self.assertEqual(self.rows(), before)

    def test_ambiguous_stale_or_low_confidence_labels_are_excluded(self):
        original = self.events[0]
        for change in (dict(frame=116, seconds=116/60), dict(seconds=0), dict(round=0), dict(actionId=600), dict(label='5LP'),
                       dict(confidence='low'), dict(labelConfidence=None)):
            self.events[0] = dict(original, **change)
            self.assertEqual(self.rows(), [], change)
        self.events[:] = [original, deepcopy(original)]
        self.assertEqual(self.rows(), [])

    def test_missing_current_stock_does_not_borrow_future_value(self):
        self.me['drive'] = [[126, 60000]]
        self.assertEqual(self.rows(), [])

    def test_grounded_unstunned_only(self):
        for player in (self.me, self.foe):
            for field in ('airborne', 'stun'):
                player[field] = [[125, 127]]
                self.assertEqual(self.rows(), [])
                player[field] = []
        self.me['burnout'] = [[124, 125]]
        self.assertEqual(self.rows(), [])

    def test_meter_and_exact_ko_threshold(self):
        rows = [(17, 'classic', 34, 625, drive, 0, hp) for drive, hp in
                [(19999, 2200), (20000, 2201), (20000, 2200), (20001, 2201)]]
        self.assertEqual(evaluate(rows), ['none', 'none', 'estimated_ko_meter', 'route_meter'])

    def test_exclude_both_sides_of_training_replay_and_reject_stale_split(self):
        audit = dict(track_count=1, replays=[dict(replay_id='train', source_sha256='a')])
        def job(rid, digest, mode='ranked'):
            return rid, None, digest, json.dumps(dict(source_complete=True)), mode
        jobs = [job('train', 'a'), job('test', 'b'), job('other', 'c', 'other_mode')]
        self.assertEqual(holdout(jobs, audit), [jobs[1]])
        for invalid in (jobs[1:], jobs[:1], [job('train', 'changed'), jobs[1]]):
            with self.assertRaises(ValueError):
                holdout(invalid, audit)
