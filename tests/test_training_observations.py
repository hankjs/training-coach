import csv
import unittest
try:
    from . import test_official_normal_check as fixtures
except ImportError:
    import test_official_normal_check as fixtures
from tools.training_observations import export


class Observations(unittest.TestCase):
    setUp=fixtures.NormalCheckTests.setUp
    trial=fixtures.NormalCheckTests.trial
    move=fixtures.NormalCheckTests.move

    def sample(self):
        self.trial()
        self.db.execute("""UPDATE frames SET x=CASE WHEN slot=1 THEN tick*0.1 ELSE 4 END,
                        native_speed_x=131072""")
        self.db.execute("""UPDATE trials SET metadata='{"trial":{}}'""")
        self.db.commit()
        move=self.move('2+L')
        self.official['pages'][0]['character']='Ryu'
        return move

    def run_export(self):
        out=self.root/'out.csv'
        export(self.official,[self.database]*2,out)
        with out.open(encoding='utf-8-sig') as f:
            row,=list(csv.DictReader(f))
            return row

    def test_official_raw_only(self):
        move=self.sample()
        move['raw']['startup']='7*'
        del move['raw']['recovery']
        row=self.run_export()
        self.assertEqual(row['官网启动'],'7*')
        self.assertEqual(row['官网收招'],'')
        self.assertEqual(row['官网版本核验'],'unverified')
        self.assertAlmostEqual(float(row['沿初始朝向每帧位移最大']),.1)
        self.assertEqual(float(row['原生横速原值最大']),131072)

    def test_no_strike(self):
        self.sample()
        self.db.execute("UPDATE frames SET boxes=json_set(boxes,'$.strike',json('[]'))")
        self.db.commit()
        row=self.run_export()
        self.assertEqual(row['官网对应'],'invalid_observation')
        self.assertFalse(row['官网启动'])

    def test_ambiguous(self):
        self.sample()
        self.move('2+L',name='Other')
        self.assertEqual(self.run_export()['官网对应'],'ambiguous_official_move')

    def test_route(self):
        self.sample()
        self.db.execute("""UPDATE trials SET metadata='{"trial":{"route":"j9-L"}}'""")
        self.db.commit()
        row=self.run_export()
        self.assertEqual(row['空中输入已离地'],'False')
        self.assertFalse(row['官网启动'])

    def test_mixed_archives_rejected(self):
        self.sample()
        for args in [dict(build='steam-build:2'),dict(verified={'a','b'}),dict(verified={'b'})]:
            with self.assertRaises(ValueError):
                export(self.official,[self.database],self.root/'out.csv',**args)
        self.assertFalse((self.root/'out.csv').exists())
