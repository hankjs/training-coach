import unittest

from tools.match_execution import edges


def trace(keys, native, starts):
    frames, samples = [], []
    for tick in range(26):
        action, state = starts.get(tick, (1, 'FOOTWORK'))
        player = dict(facing_right=True, hp=10000, action_id=action, state_name=state,
                      action_frame=0, input_absolute=native.get(tick, 0))
        row = dict(round=0, source=tick, players=[player, player.copy()])
        frames.append(row)
        samples.append(dict(row, decision=dict(relative_mask=keys.get(tick, 0))))
    return frames, samples


class ExecutionTests(unittest.TestCase):
    def test_buffered_super_repress_is_not_double_counted(self):
        data = trace({1:288, 2:288, 4:288, 5:288}, {4:288, 5:288, 7:288, 8:288}, {9:(1201,'SUPER')})
        rows = edges(*data, 1, 3)
        self.assertEqual(['interrupted', 'observed_start'], [r['status'] for r in rows])
        self.assertEqual(5, rows[1]['delay'])

    def test_readback_alone_and_stale_action_are_not_starts(self):
        f, s = trace({1:130}, {4:130}, {3:(640,'ATCK'), 4:(640,'ATCK')})
        self.assertEqual('no_start_in_window', edges(f,s,1,3)[0]['status'])
        f[3]['players'][0]['action_id'] = 1
        f[4]['players'][0]['state_name'] = 'DAMAGE'
        self.assertEqual('no_start_in_window', edges(f,s,1,3)[0]['status'])
        f[4]['players'][0]['state_name'] = 'ATCK'
        self.assertEqual('observed_start', edges(f,s,1,3)[0]['status'])

    def test_direction_and_missing_prior_sample(self):
        f,s = trace({1:264}, {4:260}, {4:(674,'ATCK')})
        self.assertEqual('observed_start', edges(f,s,1,3)[0]['status'])
        self.assertEqual('edge_unknown', edges(f,s[1:],1,3)[0]['status'])
        self.assertEqual('input_mismatch', edges(f,s,2,2)[0]['status'])
        with self.assertRaises(ValueError):
            edges(f+f,s,1,3)
