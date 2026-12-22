import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from tools.ranked_tracks import materialize, RankedStore
if __package__:
    from .test_ranked_store import match, report, URL
else:
    from test_ranked_store import match, report, URL


class TracksTest(unittest.TestCase):
    def test_shared_cache_repair_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp, RankedStore(Path(tmp)/'index.db') as store:
            page, raw = Path(tmp)/'matches.json', Path(tmp)/'report.json'
            page.write_text(json.dumps(match()))
            raw.write_text(json.dumps(report()))
            store.ingest_page(page, URL)
            store.ingest_report(raw, URL)
            names = ['ingrid', 'ken']
            self.assertEqual(materialize(store, names)['unique_stored_tracks'], 1)
            self.assertEqual(store.db.execute('SELECT count(*) FROM ranked_refs').fetchone()[0], 2)
            with patch('tools.import_sfstats.import_bytes', side_effect=AssertionError):
                materialize(store, names)
            with store.db:
                store.db.execute("UPDATE ranked_tracks SET observations_zlib=x'00'")
            materialize(store, names)
            payload = store.db.execute('SELECT observations_zlib FROM ranked_tracks').fetchone()[0]
            doc = json.loads(zlib.decompress(payload))
            self.assertEqual(doc['observations']['timeline']['source'], report()['timeline'])
            self.assertFalse(doc['evidence']['auto_execution_allowed'])
            with store.db:
                store.db.execute('UPDATE sources SET url=? WHERE path=?', (URL+'?tab=match', str(raw.resolve())))
            materialize(store, names)
            blob = store.db.execute('SELECT observations_zlib FROM ranked_tracks').fetchone()[0]
            self.assertEqual(json.loads(zlib.decompress(blob))['source']['url'], URL)
            with store.db:
                store.db.execute('UPDATE sources SET url=NULL WHERE path=?', (str(raw.resolve()),))
            materialize(store, names)
            blob = store.db.execute('SELECT observations_zlib FROM ranked_tracks').fetchone()[0]
            self.assertIsNone(json.loads(zlib.decompress(blob))['source']['url'])
            raw.unlink()
            self.assertEqual(materialize(store, names)['unique_stored_tracks'], 0)
            self.assertEqual(store.db.execute('SELECT count(*) FROM ranked_refs').fetchone()[0], 0)
            self.assertEqual(store.db.execute('SELECT count(*) FROM reports').fetchone()[0], 1)

    def test_one_refresh_for_both_controls_and_invalidated_source(self):
        from tools.ranked_tracks import refresh
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'ranked').mkdir()
            (root/'derived').mkdir()
            (root/'derived/roster.json').write_text(json.dumps({'characters': {
                '32': {'name': 'ingrid'}, '10': {'name': 'ken'}}}))
            page, raw = root/'matches.json', root/'report.json'
            page.write_text(json.dumps(match()))
            raw.write_text(json.dumps(report()))
            with RankedStore(root/'ranked/ranked.sqlite3') as store:
                store.ingest_page(page, URL)
                store.ingest_report(raw, URL)
            snapshot = refresh(root)
            self.assertEqual(snapshot['controls']['unique_tracks'], 1)
            self.assertEqual(snapshot['controls']['source_sides'], 2)
            self.assertEqual(len(snapshot['qualified_character_references']), 2)
            raw.unlink()
            self.assertEqual(refresh(root)['controls']['unique_tracks'], 0)
            self.assertEqual(json.loads((root/'ranked/progress.json').read_bytes())['unique_stored_tracks'], 0)
