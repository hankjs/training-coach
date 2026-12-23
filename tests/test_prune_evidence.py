import sqlite3
import unittest
from tools.prune_evidence import prune_rows


class Retention(unittest.TestCase):
    def test_only_obsolete_calculations_for_audited_build(self):
        db=sqlite3.connect(':memory:')
        keys=['version','windows_version','sweep_version','block_version','defense_version']
        meta={k:str(i)*64 for i,k in enumerate(keys)}
        meta['build']='current'
        for table in ['jobs','windows','sweeps','trials']:
            db.execute('CREATE TABLE '+table+'(version,build)')
            db.executemany('INSERT INTO '+table+' VALUES(?,?)',[(meta[k],'current') for k in keys]+[('old','other')])
        counts=prune_rows(db,meta,False)
        self.assertEqual(counts,dict(jobs=4,windows=4,trials=4,sweeps=2))
        self.assertEqual(prune_rows(db,meta,True),counts)
        self.assertEqual(db.execute('SELECT count(*) FROM sweeps').fetchone()[0],4)
        self.assertFalse(sum(prune_rows(db,meta,True).values()))
        db.close()
