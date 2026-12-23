import csv
import io
import unittest

from tools.matchup_summary import table


class SummaryTests(unittest.TestCase):
    def test_stances_and_evidence_stay_separate(self):
        roster=dict(build='b',characters={'10':dict(style_actions={'1':17},rects=5,name='ken'),'common':{}})
        profiles=[dict(id='a',opponent_character=10,topic='punish',counter_verified=False)]
        bounds=dict(rows=[dict(opponent=10,move=618,target=p,status=s) for p,s in
                          [(1,'bracketed'),(2,'need_miss'),(4,'need_hit')]])
        effects=dict(transitions=[dict(opponent=10,kind='effect',changed=['damage','reaction']),
                                  dict(opponent=10,kind='boundary',changed=['damage'])])
        blocks=dict(trials=[dict(opponent=10,result='control',exit_frame=10),
                            dict(opponent=10,result='early')])
        guards=dict(pairs=[dict(profile='a'),dict(profile='b')],misses=[dict(profile='a')])
        result=table(roster,dict(profiles=profiles),bounds,effects,dict(trials=[]),blocks,guards)
        rows=list(csv.reader(io.StringIO(result.decode('utf-8-sig'))))
        self.assertEqual(len(rows),2)
        self.assertEqual(len(rows[0]),len(rows[1]))
        self.assertEqual(rows[1][6:13],['1','1','1','0','618 (对方动作 2)','1','0'])
        self.assertEqual(rows[1][25],'1')
        self.assertEqual(rows[1][19:25],['10','1','0','0','1','0'])
