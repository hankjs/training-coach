import copy
import unittest

from tools import match_motion_diagnose as diagnosis


def sample(source, pose=True):
    own = dict(action_id=9, state_name='WALK', x=-6.859190673828125, y=0,
               facing_right=True, previous_x=-6.859190673828125, hitstop=0, hitstun=0, blockstun=0)
    other = dict(action_id=5 if pose else 1, state_name='SIT' if pose else 'STAND', x=-4.8, y=0,
                 facing_right=False, hitstop=0, hitstun=0, blockstun=0)
    return dict(round=1,source=source,players=[own,other],decision=dict(relative_mask=4),
                _loc=dict(round=1,source=source))


class MatchMotionDiagnosisTest(unittest.TestCase):
    def test_parse_exact_float_and_previous_decisions(self):
        samples = [sample(3,False),sample(4,False),sample(5)]
        output = 'R\t1\t3\nR\t1\t4\nD\t1\t5\told_me.x=-6.859190673828125\treached=true\tentered=true\nR\t1\t5\n'
        rows = diagnosis.parse_output(output,samples,1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['old_me']['x'],rows[0]['players'][0]['previous_x'])
        self.assertEqual([p['location']['source'] for p in rows[0]['previous_recorded_decisions']],[3,4])

    def test_reject_missing_or_misbound_trace(self):
        for output in ('R\t1\t5\n', 'D\t1\t4\nR\t1\t5\n',
                       'D\t1\t5\nD\t1\t5\nR\t1\t5\n', 'D\t1\t5\n'):
            with self.subTest(output=output), self.assertRaises(ValueError):
                diagnosis.parse_output(output,[sample(5)],1)

    def test_distinguish_failures_before_gate_and_when_entered(self):
        first = dict(location=dict(round=1,source=5),reached=False,entered=False,early_branch='sequence',
                     gate={'queued_input':False},movement={'discrete_distance':False},own={},opponent={})
        second = copy.deepcopy(first)
        second.update(location=dict(round=1,source=6),reached=True,entered=True,gate={'queued_input':True})
        report = diagnosis.summarize([first,second])
        self.assertEqual(report['actual_blockers'],{'earlier:sequence':1,'movement_predicates':1})
        self.assertEqual(report['independent_failed_checks'],{'gate.queued_input':1,'movement.discrete_distance':2})
        self.assertEqual(report['failed_checks_when_movement_entered'],{'movement.discrete_distance':1})
        self.assertEqual(report['runs'],[dict(round=1,start=5,end=6,frames=2)])
