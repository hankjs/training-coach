"""Exercise the derived parse cache entirely inside isolated local archives."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import ranked_parse_cache as cache, ranked_queue
from tools.archive_io import digest, encode
from tools.ranked_fetch import DB_NAME, write_record
from tools.ranked_store import RankedStore
from tests.test_ranked_pipeline import page
from tests.test_ranked_queue import ANCHOR, OTHER, url


class RankedParseCacheTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.database = self.folder / DB_NAME
        self.store = RankedStore(self.database)
        self.addCleanup(self.store.close)
        self.path = self.folder / cache.FILENAME

    def source(self, replay, *siblings):
        source = self.folder / (replay + '.html')
        payload = page(replay, *siblings)
        source.write_bytes(payload)
        self.store.ingest_page(source, url(replay))
        self.store.ingest_report(source, url(replay))
        return source, digest(payload), ranked_queue.parse_source(payload)

    def test_roundtrip_source_facts_and_reverify_raw_source(self):
        source, sha, parsed = self.source(ANCHOR, OTHER)
        db_before = self.database.read_bytes()
        self.assertEqual(cache.load(self.folder), {})
        cache.save(self.folder, {sha: parsed, 'f' * 64: parsed,
                                 ('watch', sha): parsed, 'invalid': parsed, '0' * 64: None})
        loaded = cache.load(self.folder)
        self.assertEqual(loaded, {sha: parsed})
        self.assertEqual(self.database.read_bytes(), db_before)
        self.assertEqual(ranked_queue.build_queue(self.folder), [url(OTHER)])
        original = source.read_bytes()
        with patch.object(ranked_queue, 'parse_source', side_effect=AssertionError('parsed again')):
            self.assertEqual(ranked_queue.build_queue(self.folder, parse_cache=loaded), [url(OTHER)])
            source.write_bytes(b'changed')
            self.assertEqual(ranked_queue.build_queue(self.folder, parse_cache=loaded), [])
            source.write_bytes(original)
            failures = self.folder / 'fetch-cache'
            failures.mkdir()
            write_record(failures / (OTHER + '.json'), OTHER, url(OTHER), 'failed', reason='Unavailable')
            self.assertEqual(ranked_queue.build_queue(self.folder, parse_cache=loaded), [])

    def test_removed_source_and_none_are_not_persisted(self):
        _, sha, parsed = self.source(ANCHOR)
        _, other, other_parsed = self.source(OTHER)
        cache.save(self.folder, {sha: parsed, other: other_parsed})
        with self.store.db:
            for table, column in (('reports', 'source_sha256'), ('rankings', 'source_sha256'),
                                  ('metadata', 'source_sha256'), ('candidates', 'source_sha256'), ('sources', 'sha256')):
                self.store.db.execute(f'DELETE FROM {table} WHERE {column}=?', (other,))
        self.assertEqual(cache.load(self.folder), {sha: parsed})
        cache.save(self.folder, {sha: parsed, other: other_parsed})
        self.assertEqual(set(json.loads(self.path.read_bytes())['entries']), {sha})
        cache.save(self.folder, {sha: None, other: other_parsed})
        self.assertEqual(cache.load(self.folder), {})
        self.assertEqual(json.loads(self.path.read_bytes())['entries'], {})

    def test_corruption_version_and_malformed_entry_fall_back(self):
        _, sha, parsed = self.source(ANCHOR)
        cache.save(self.folder, {sha: parsed})
        valid = self.path.read_bytes()
        for field in ('entries_sha256', 'parser_sha256'):
            doc = json.loads(valid)
            doc[field] = '0' * 64
            self.path.write_text(encode(doc))
            self.assertEqual(cache.load(self.folder), {})
        malformed = json.loads(valid)
        malformed['entries'][sha]['matches'][0][1]['players'][0] = ['broken']
        malformed['entries_sha256'] = digest(encode(malformed['entries']).encode())
        self.path.write_text(encode(malformed))
        self.assertEqual(cache.load(self.folder), {})
        self.path.write_bytes(b'{"schema":1')
        self.assertEqual(cache.load(self.folder), {})
        cache.save(self.folder, {sha: parsed})
        self.assertEqual(cache.load(self.folder), {sha: parsed})
        self.assertEqual(self.path.read_bytes(), valid)

    def test_size_limit_prefers_recent_sources_and_bounds_reads(self):
        _, first, first_parsed = self.source(ANCHOR)
        _, second, second_parsed = self.source(OTHER)
        cache.save(self.folder, {second: second_parsed})
        cap = self.path.stat().st_size
        with patch.object(cache, 'MAX_BYTES', cap):
            cache.save(self.folder, {first: first_parsed, second: second_parsed})
            self.assertLessEqual(self.path.stat().st_size, cap)
            self.assertEqual(cache.load(self.folder), {second: second_parsed})
            self.path.write_bytes(b'x' * (cap + 1))
            self.assertEqual(cache.load(self.folder), {})

    def test_write_failure_and_code_change_preserve_prior_generation(self):
        _, sha, parsed = self.source(ANCHOR)
        cache.save(self.folder, {sha: parsed})
        previous = self.path.read_bytes()
        with patch.object(cache.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                cache.save(self.folder, {})
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(list(self.folder.glob('.parsed-sources-*')), [])
        with patch.object(cache, 'version', return_value='0' * 64):
            self.assertEqual(cache.load(self.folder), {})
            with self.assertRaises(ValueError):
                cache.save(self.folder, {})
        self.assertEqual(self.path.read_bytes(), previous)


if __name__ == '__main__':
    unittest.main()
