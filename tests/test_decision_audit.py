import unittest
from collections import Counter

from tools.decision_audit import evaluate, geometry, predict


class DecisionAuditTests(unittest.TestCase):
    def test_excludes_opponent_and_repeats(self):
        data = [(n,d,y) for n in (1,2,3) for d,y in [(10,'hit'),(13,'miss')]]
        self.assertEqual(predict(data*3,1,9),'insufficient')
        self.assertEqual(predict(data+[(4,1,'miss')],4,9),'hit')
        self.assertEqual(predict(data,4,11),'boundary')
        self.assertEqual(predict(data,4,13),'miss')
        self.assertEqual(predict(data+[(3,8,'miss')],4,8),'nonmonotone')

    def test_isolates_command_and_pose(self):
        rows = [(n,16,1,d,y,str(n)) for n in range(4) for d,y in [(10,'hit'),(13,'miss')]]
        rows.extend([(4,16,2,9,'miss','a'),(4,128,1,9,'miss','b')])
        self.assertEqual([r[-2] for r in evaluate(rows)],['correct']*8+['insufficient']*2)

    def test_facing_height_and_held_out_sweeps(self):
        data = {1:Counter({((0,5,2,4),):3})}
        hurt = [[-1,3,2,3,3]]
        self.assertEqual(geometry(data,1,8,hurt),'insufficient')
        self.assertEqual(geometry(data,2,8,hurt),'hit')
        self.assertEqual(geometry(data,2,9,hurt),'miss')
        self.assertEqual(geometry(data,2,8,[[-1,3,5,6,3]]),'miss')
        self.assertEqual(geometry(data,2,8,None),'insufficient')
