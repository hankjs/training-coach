import sqlite3
import unittest

from tools.battle_index import schema
from tools.contact_review import check, intersections, review, scan, timing, trajectory
from tools.motion_index import schema as motion_schema
from tools.special_trials import schema as command_schema


def player(i, side):
    return dict(idx=i, side=side, source_frame=18+i, character=(32,10)[side-1],
                action=1, action_frame=i, state='STAND', hp=100, loss=0)


class ReviewTests(unittest.TestCase):
    def test_both_clocks_and_identity(self):
        for key in ('source_frame', 'character', 'hp', 'side', 'idx'):
            frames = [[player(i,j) for j in (1,2)] for i in range(3)]
            check(frames, 10, 3)
            frames[1][1][key] += 1
            with self.assertRaises(ValueError):
                check(frames, 10, 3)

    def test_mirror_edges_and_unknown(self):
        a = dict(x=8, y=2, right_facing=False, strike=1)
        b = dict(x=0, y=0, right_facing=True, hurt=2)
        boxes = {1:[[2,4,0,4,0]], 2:[[3,4,0,5,0],[5,8,0,5,0]]}
        self.assertEqual(intersections(a,b,boxes), [[0,0,0,3],[0,1,1,3]])
        self.assertIsNone(intersections(a,dict(b,hurt=None),boxes))
        self.assertEqual(intersections(dict(a,right_facing=True),b,boxes), [])

    def test_exit_even_when_action_id_lingers(self):
        frames = [[dict(player(i,1), x=1, y=0, right_facing=True, strike=1, hurt=1,
                        state='ATCK' if i==1 else 'FOOTWORK', action_frame=0,
                        hitstun=0, blockstun=0, hitstop=0)] for i in range(3)]
        shapes = {1:[[0,3,0,3,0]]}
        self.assertEqual(trajectory(frames,1,0,1,shapes), ((0,0,1,1),))
        self.assertIsNone(trajectory(frames[:2],1,0,1,shapes))
        self.assertIsNone(trajectory(frames,2,0,1,shapes))

    def test_simultaneous_is_only_a_candidate(self):
        shapes = {0: [], 1: [[0, 3, 0, 3, 0]]}
        track = ((0,0,0,1), (0,0,1,1), (0,0,0,1))
        self.assertEqual(scan(track,track,5,0,shapes), [1,1,1])
        self.assertEqual(scan(track,track,5,-1,shapes), [0,1,0])
        self.assertEqual(scan(track,track,5,1,shapes), [1,0,1])
        self.assertIsNone(scan(track,track,7,1,shapes))
        inputs = {(10,640,130,()): {track:['a']}}
        controls = [(10,637,5,track,'b',())]
        self.assertFalse(timing(inputs,controls,shapes))
        inputs[10,640,130,()][track].append('c')
        self.assertEqual(len(timing(inputs,controls,shapes)),1)
        inputs[10,640,130,()][track[:2]] = ['d']
        self.assertFalse(timing(inputs,controls,shapes))

    def test_reaction_and_missing_signals(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        motion_schema(db)
        command_schema(db)
        schema(db)
        db.executescript("""
            INSERT INTO captures VALUES(1,'sha','f','air','build',10,16,2);
            INSERT INTO fighters VALUES(32,'Ingrid'),(10,'Ken');
            INSERT INTO moves VALUES(1,32,1),(2,10,1);
            INSERT INTO battles(capture,response,opposition,anchor_idx) VALUES(1,1,2,0);
            INSERT INTO contacts VALUES(1,1,2,'hit',1,2,2,0,NULL,NULL);
        """)
        for i in range(2):
            for j in (1,2):
                row = dict(player(i,j),capture=1,hitstun=0,blockstun=0,hitstop=0)
                if i and j == 2:
                    row.update(hp=50, loss=50, hitstun=10)
                db.execute('INSERT INTO samples('+','.join(row)+') VALUES ('+','.join(':'+k for k in row)+')',row)
        meta = dict(build='build',counts=dict(battles=1,contacts=1))
        item, = review(db,meta)['events']
        self.assertTrue(item['missing_flags'])
        self.assertIsNone(item['next_frame'])
        db.execute('UPDATE contacts SET reaction=1')
        with self.assertRaises(ValueError):
            review(db,meta)
