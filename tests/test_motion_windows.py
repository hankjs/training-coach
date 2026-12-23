import unittest
from tools.motion_windows import repeated,window
from tools.motion_index import SCALE


class MovingWindowTests(unittest.TestCase):
    def test_height_and_facing_relative_motion(self):
        boxes=[[0,SCALE//2,0,SCALE,3]]
        sweep=[[1,[[1,2,0,1]]]]
        base=(3*SCALE,0,boxes)
        self.assertEqual(window([base,base],0,sweep),[[1,[[1,2.5]]]])
        self.assertEqual(window([base,(2*SCALE,0,boxes)],0,sweep),[[1,[[2,3.5]]]])
        self.assertEqual(window([base,(3*SCALE,2*SCALE,boxes)],0,sweep),[])
        self.assertIsNone(window([base],0,sweep))
        self.assertIsNone(window([base,(3*SCALE,0,None)],0,sweep))

    def test_only_identical_replays_agree(self):
        def row(cid,wait,x=5,facing=0):
            return cid,wait,0,x,0,'[]',facing,1,0,'WALK',1,0
        first=row(1,16)
        self.assertTrue(repeated([first,row(2,33)]))
        for second in [row(2,16),row(2,33,x=6),row(2,33,facing=1)]:
            self.assertIsNone(repeated([first,second]))
