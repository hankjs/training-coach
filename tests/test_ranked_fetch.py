"""Synthetic network substitutes and isolated ranked databases."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import gzip
from http.client import HTTPMessage
import json
from pathlib import Path
import sqlite3
import ssl
import subprocess
import sys
import tempfile
from threading import Barrier, Event, get_ident
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import HTTPSHandler

from tools.archive_io import digest
from tools import ranked_fetch
from tools.ranked_fetch import (FetchFailure, NoRedirect, download_page, download_page_gzip,
                                fetch_replays, replay_id, write_record)
from tools.ranked_store import RankedStore


ID = 'ABCD12345'
OTHER_ID = 'WXYZ98765'
URL = f'https://sfstats.app/replays/synthetic-vs-player-{ID}'
ALIAS_URL = f'https://sfstats.app/replays/%E3%81%82-vs-player-{ID}'
LOCALIZED_URL = ALIAS_URL.replace('/replays/', '/zh-cn/replays/')
OTHER_URL = URL.replace(ID, OTHER_ID)
LAST_URL = URL.replace(ID, 'LAST12345')


def source_page(report_id=ID, *, ready=True, match_id=ID, partial=False, rank=2, action=1):
    match = {'battleTypeId': 1, 'a': {'fighterId': '100001', 'characterId': 32,
            'accolades': [{'kind': 'ladder-character', 'characterId': 32, 'rank': rank}]},
            'b': {'fighterId': '100002', 'characterId': 10},
            'games': [{'replayId': match_id, 'aCharacterId': 32, 'bCharacterId': 10,
                       'rounds': 2, 'availability': 'available'}]}
    content = [match]
    if ready:
        content.append({'replayId': report_id, 'analysis': {'status': 'ready', 'report': {
            'kind': 'sfstats-replay-review', 'schemaVersion': 1, 'replayId': report_id,
            'timing': 'estimated-60fps', 'sampleCount': 20, 'truncated': partial,
            'actions': {'semantics': 'observed-action-ids', 'events': [],
                        'characters': {'1': 32, '2': 10}},
            'inputs': {'semantics': 'observed-input-transitions', 'events': []},
            'timeline': {'version': 1, 'truncated': False,
                         'available': {'simFrames': True, 'inputs': True},
                         'rounds': [{'round': 0, 'startFrame': 1, 'endFrame': 10},
                                    {'round': 1, 'startFrame': 21, 'endFrame': 30}],
                         'players': [{'player': side, 'actions': [[1, action, 32]],
                                      'inputs': [[1, 0], [21, 16]]} for side in (1, 2)]}
        }}})
    flight = 'a:' + json.dumps(content) + '\n'
    return ('<script>self.__next_f.push(' + json.dumps([1, flight]) + ')</script>').encode()


class RankedFetchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / 'ranked.sqlite3'
        with RankedStore(self.db):
            pass
        self.payload = source_page()
        self.download = Mock(return_value=self.payload)

    def fetch(self, *urls, **kwargs):
        return fetch_replays(self.root, urls or [URL], downloader=self.download, **kwargs)

    def counts(self):
        with RankedStore(self.db) as store:
            return {name: store.db.execute(f'SELECT count(*) FROM {name}').fetchone()[0]
                    for name in ('replays', 'reports', 'sources', 'metadata')}

    def test_repeat_and_alias_have_one_verified_public_report(self):
        first = self.fetch(URL, ALIAS_URL, URL)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]['status'], 'imported')
        self.assertTrue(first[0]['report']['can_reuse'])
        self.assertEqual(first[0]['report']['source_sha256'], digest(self.payload))
        self.assertEqual(self.fetch(ALIAS_URL)[0]['status'], 'reused')
        self.download.assert_called_once_with(URL)
        self.assertEqual(self.counts(), {'replays': 1, 'reports': 1, 'sources': 1, 'metadata': 1})
        with RankedStore(self.db) as store:
            progress = store.progress([32])
        self.assertEqual(progress['characters']['ingrid']['qualified_source_matches'], 1)
        result = subprocess.run([sys.executable, '-m', 'tools.ranked_fetch', str(self.root), ALIAS_URL],
                                check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)[0]['status'], 'reused')

    def test_localized_public_replay_preserves_exact_source_and_reuses_by_id(self):
        first, = self.fetch(LOCALIZED_URL, URL, download_only=True)
        self.assertEqual(first['status'], 'page_cached')
        self.assertEqual(first['cache']['url'], LOCALIZED_URL)
        self.assertEqual(first['cache']['sha256'], digest(self.payload))
        self.assertEqual(self.counts()['reports'], 0)
        cached, = fetch_replays(self.root, offline=True, downloader=self.download)
        self.assertEqual(cached['status'], 'restored_cache')
        self.assertEqual(cached['report']['source_url'], LOCALIZED_URL)
        self.assertEqual(Path(cached['report']['local_path']).read_bytes(), self.payload)
        self.assertEqual(cached['report']['source_sha256'], digest(self.payload))
        self.assertEqual(self.fetch(URL)[0]['report']['source_url'], LOCALIZED_URL)
        self.assertEqual(self.fetch(LOCALIZED_URL)[0]['status'], 'reused')
        self.download.assert_called_once_with(LOCALIZED_URL)
        self.assertEqual(self.counts(), {'replays': 1, 'reports': 1, 'sources': 1, 'metadata': 1})

    def test_localized_replay_recovers_prior_failed_default_request_with_existing_retry(self):
        self.download.side_effect = FetchFailure('HTTP 403: Forbidden')
        self.assertEqual(self.fetch(URL)[0]['status'], 'failed')
        self.assertEqual(self.fetch(LOCALIZED_URL)[0]['status'], 'cached_failure')
        self.download.side_effect = None
        restored, = self.fetch(LOCALIZED_URL, retry_failed=True)
        self.assertEqual(restored['status'], 'imported')
        self.assertEqual(restored['report']['source_url'], LOCALIZED_URL)
        self.assertEqual(self.fetch(URL)[0]['status'], 'reused')
        self.assertEqual([call.args[0] for call in self.download.call_args_list], [URL, LOCALIZED_URL])

    def test_existing_report_from_another_source_reused_by_id(self):
        path = self.root / 'existing.html'
        path.write_bytes(self.payload)
        with RankedStore(self.db) as store:
            store.ingest_report(path, ALIAS_URL)
        result = self.fetch(URL)[0]
        self.assertEqual(result['status'], 'reused')
        self.assertEqual(result['report']['local_path'], str(path.resolve()))
        self.download.assert_not_called()
        with RankedStore(self.db) as store:
            progress = store.progress([32])
        self.assertEqual(progress['characters']['ingrid']['qualified_source_matches'], 1)
        self.assertEqual(self.fetch()[0]['status'], 'reused')
        self.assertEqual(self.counts()['metadata'], 1)

    def test_page_cache_can_restore_missing_report_without_network(self):
        self.fetch()
        with RankedStore(self.db) as store:
            with store.db:
                store.db.execute('DELETE FROM reports')
        restored = self.fetch(ALIAS_URL)[0]
        self.assertEqual(restored['status'], 'restored_cache')
        self.assertEqual(restored['report']['source_url'], URL)
        self.assertTrue(restored['report']['can_reuse'])
        self.download.assert_called_once()

    def test_changed_page_hash_causes_repair_and_revalidation(self):
        first = self.fetch()[0]
        path = Path(first['report']['local_path'])
        path.write_bytes(b'corrupt cache page')
        with RankedStore(self.db) as store:
            self.assertFalse(store.reuse(ID)['can_reuse'])
        second = self.fetch()[0]
        self.assertEqual(second['status'], 'imported')
        self.assertEqual(second['report']['source_sha256'], digest(self.payload))
        self.assertEqual(path.read_bytes(), self.payload)
        self.assertEqual(self.fetch()[0]['status'], 'reused')
        self.assertEqual(self.download.call_count, 2)
        self.assertEqual(self.counts()['reports'], 1)

    def test_wrong_report_id_never_indexes_any_page_or_report(self):
        self.download.return_value = source_page(OTHER_ID)
        result = self.fetch()[0]
        self.assertEqual(result['status'], 'failed')
        self.assertIn(OTHER_ID, result['failure']['reason'])
        self.assertIn(ID, result['failure']['reason'])
        self.assertEqual(self.counts(), {'replays': 0, 'reports': 0, 'sources': 0, 'metadata': 0})
        self.assertEqual(list((self.root / 'fetch-cache' / 'pages').iterdir()), [])
        self.assertEqual(self.fetch(ALIAS_URL)[0]['status'], 'cached_failure')
        self.download.assert_called_once()
        self.download.return_value = self.payload
        self.assertEqual(self.fetch(ALIAS_URL, retry_failed=True)[0]['status'], 'imported')
        self.assertEqual(self.counts()['reports'], 1)

    def test_invalid_page_metadata_does_not_stop_batch_or_poison_cache(self):
        self.download.side_effect = lambda url: (source_page(rank=10 ** 30) if url == URL
                                                 else source_page(OTHER_ID, match_id=OTHER_ID))
        results = self.fetch(URL, OTHER_URL)
        self.assertEqual([result['status'] for result in results], ['failed', 'imported'])
        self.assertIn('rank', results[0]['failure']['reason'])
        self.assertEqual(self.counts()['reports'], 1)
        self.assertEqual(self.fetch()[0]['status'], 'cached_failure')
        self.assertEqual(self.download.call_count, 2)
        self.download.side_effect = None
        self.assertEqual(self.fetch(retry_failed=True)[0]['status'], 'imported')
        self.assertEqual(self.counts()['reports'], 2)

    def test_partial_report_is_preserved_until_explicit_upgrade(self):
        self.download.return_value = source_page(partial=True)
        partial = self.fetch()[0]
        self.assertEqual(partial['status'], 'partial')
        self.assertEqual(partial['disposition'], 'imported')
        self.assertEqual(self.fetch(ALIAS_URL)[0]['status'], 'partial')
        self.download.assert_called_once()
        self.download.return_value = self.payload
        complete = self.fetch(retry_failed=True)[0]
        self.assertEqual(complete['status'], 'imported')
        self.assertFalse(complete['report']['needs_complete_report'])
        self.assertEqual(self.download.call_count, 2)

    def test_complete_cached_page_upgrades_an_existing_partial_report(self):
        self.fetch()
        partial_source = self.root / 'partial.html'
        partial_source.write_bytes(source_page(partial=True))
        with RankedStore(self.db) as store:
            with store.db:
                store.db.execute('DELETE FROM reports')
            store.ingest_report(partial_source, ALIAS_URL)
        complete = self.fetch()[0]
        self.assertEqual(complete['status'], 'restored_cache')
        self.assertFalse(complete['report']['needs_complete_report'])
        self.download.assert_called_once()

    def test_conflicting_complete_reports_require_review(self):
        self.fetch()
        second = self.root / 'second.html'
        second.write_bytes(source_page(action=9))
        with RankedStore(self.db) as store:
            self.assertTrue(store.ingest_report(second, ALIAS_URL)['needs_review'])
        result = self.fetch(retry_failed=True)[0]
        self.assertEqual(result['status'], 'needs_review')
        self.assertTrue(result['report']['can_reuse'])
        self.download.assert_called_once()

    def test_failures_survive_reopen_and_explicit_retry_rechecks(self):
        self.download.side_effect = FetchFailure('HTTP 403: Forbidden')
        first = self.fetch()[0]
        self.assertEqual(first['status'], 'failed')
        self.assertEqual(first['failure']['reason'], 'HTTP 403: Forbidden')
        self.assertEqual(self.fetch()[0]['status'], 'cached_failure')
        result = subprocess.run([sys.executable, '-m', 'tools.ranked_fetch', str(self.root), URL],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)[0]['status'], 'cached_failure')
        self.download.assert_called_once()

        self.download.side_effect = None
        self.download.return_value = source_page(ready=False)
        second = self.fetch(retry_failed=True)[0]
        self.assertEqual(second['status'], 'failed')
        self.assertIn('No ready SFStats replay report', second['failure']['reason'])
        self.assertEqual(self.counts()['replays'], 0)
        self.assertEqual(self.fetch(ALIAS_URL)[0]['status'], 'cached_failure')
        self.assertEqual(self.download.call_count, 2)

        self.download.return_value = self.payload
        self.assertEqual(self.fetch(retry_failed=True)[0]['status'], 'imported')
        self.assertEqual(self.fetch()[0]['status'], 'reused')
        self.assertEqual(self.download.call_count, 3)

    def test_invalid_links_rejected_before_any_download(self):
        for url in (
                URL.replace('https:', 'http:'), URL.replace('sfstats.app', 'other.example'),
                URL.replace('sfstats.app', 'sfstats.app:443'),
                URL.replace('sfstats.app', 'sfstats.app@other.example'),
                URL + '?request=true', URL + '#frame', URL + '/', URL + '\n',
                f'https://sfstats.app/replays/{ID}', URL.replace(ID, 'ABC123'),
                URL.replace('synthetic', '%2fqueue'), URL.replace('synthetic', '%5cqueue'),
                URL.replace('synthetic', '%FF'), URL.replace('synthetic', '%252f'),
                LOCALIZED_URL.replace('zh-cn', 'ja-jp'), LOCALIZED_URL.replace('zh-cn', 'zh-tw'),
                LOCALIZED_URL.replace('zh-cn', 'ZH-CN'), LOCALIZED_URL.replace('zh-cn', '%7Ah-cn'),
                LOCALIZED_URL.replace('/replays/', '/replays/browse/'),
                LOCALIZED_URL.replace('/zh-cn/', '//zh-cn/'), LOCALIZED_URL.replace('/zh-cn/', '/zh-cn/../'),
                LOCALIZED_URL + '?request=true', LOCALIZED_URL + '#frame',
                LOCALIZED_URL.replace('%E3%81%82', '%2fqueue'),
                LOCALIZED_URL.replace('%E3%81%82', '%5cqueue')):
            with self.subTest(url=url), self.assertRaises(FetchFailure):
                self.fetch(URL, url)
        self.assertEqual(replay_id(ALIAS_URL), ID)
        self.assertEqual(replay_id(LOCALIZED_URL), ID)
        self.download.assert_not_called()
        self.assertFalse((self.root / 'fetch-cache').exists())

    def test_slow_first_response_does_not_block_single_writer_or_reorder_results(self):
        barrier = Barrier(2, timeout=5)
        indexed = Event()
        writes = []
        original = RankedStore.ingest_report

        def download(url):
            barrier.wait()
            if url == URL:
                self.assertTrue(indexed.wait(5))
            rid = replay_id(url)
            return source_page(rid, match_id=rid)

        def observe_write(store, path, url):
            writes.append((url, get_ident()))
            result = original(store, path, url)
            indexed.set()
            return result

        self.download.side_effect = download
        with patch.object(RankedStore, 'ingest_report', observe_write):
            result = self.fetch(URL, ALIAS_URL, OTHER_URL, URL, OTHER_URL)
        self.assertEqual([r['replay_id'] for r in result], [ID, OTHER_ID])
        self.assertEqual([r['status'] for r in result], ['imported', 'imported'])
        self.assertEqual(writes, [(OTHER_URL, get_ident()), (URL, get_ident())])
        self.assertEqual(self.download.call_count, 2)

    def test_one_worker_can_continue_while_database_is_slow(self):
        importing = Event()
        last_started = Event()
        original = RankedStore.ingest_page

        def download(url):
            if url == OTHER_URL:
                self.assertTrue(importing.wait(5))
            elif url == LAST_URL:
                last_started.set()
            rid = replay_id(url)
            return source_page(rid, match_id=rid)

        def slow_write(store, path, url):
            if url == URL:
                importing.set()
                self.assertTrue(last_started.wait(5))
            return original(store, path, url)

        self.download.side_effect = download
        with patch.object(RankedStore, 'ingest_page', slow_write):
            results = self.fetch(URL, OTHER_URL, LAST_URL, workers=1)
        self.assertEqual([r['status'] for r in results], ['imported'] * 3)
        self.assertEqual(self.counts()['reports'], 3)

    def test_rate_limit_stops_unsent_requests_but_drains_active_pages(self):
        barrier = Barrier(2, timeout=5)
        failed = Event()

        def download(url):
            barrier.wait()
            if url == OTHER_URL:
                raise HTTPError(url, 429, 'Too Many Requests', {}, None)
            self.assertEqual(url, URL)
            self.assertTrue(failed.wait(5))
            return self.payload

        def record(*args, **kwargs):
            entry = write_record(*args, **kwargs)
            if entry['status'] == 'failed':
                failed.set()
            return entry

        self.download.side_effect = download
        with patch('tools.ranked_fetch.write_record', side_effect=record):
            results = self.fetch(URL, OTHER_URL, LAST_URL, OTHER_URL, workers=2)
        self.assertEqual([r['status'] for r in results], ['imported', 'failed', 'deferred'])
        self.assertEqual(self.download.call_count, 2)
        self.assertFalse((self.root / 'fetch-cache/LAST12345.json').exists())
        self.download.side_effect = lambda url: source_page(replay_id(url), match_id=replay_id(url))
        resumed = self.fetch(URL, OTHER_URL, LAST_URL)
        self.assertEqual([r['status'] for r in resumed], ['reused', 'cached_failure', 'imported'])
        self.assertEqual(self.download.call_count, 3)
        self.assertEqual(self.fetch(OTHER_URL, retry_failed=True)[0]['status'], 'imported')

    def test_wrapped_429_and_worker_interruption_stop_queue(self):
        self.download.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.fetch(URL, OTHER_URL, LAST_URL, workers=1)
        self.download.assert_called_once_with(URL)
        self.assertFalse((self.root / 'fetch-cache' / (ID + '.json')).exists())
        self.download.side_effect = FetchFailure('HTTP 429: Too Many Requests')
        results = self.fetch(URL, OTHER_URL, LAST_URL, workers=1)
        self.assertEqual([r['status'] for r in results], ['failed', 'deferred', 'deferred'])
        self.assertEqual(self.download.call_count, 2)

    def test_download_only_and_offline_cli_reuse_validated_pages(self):
        before = digest(self.db.read_bytes())
        result = self.fetch(URL, ALIAS_URL, download_only=True)
        self.assertEqual(result[0]['status'], 'page_cached')
        self.assertEqual(self.fetch(download_only=True)[0]['disposition'], 'reused_cache')
        self.assertEqual(digest(self.db.read_bytes()), before)
        self.assertEqual(self.counts()['reports'], 0)
        self.download.assert_called_once()
        cli = [sys.executable, '-m', 'tools.ranked_fetch', str(self.root)]
        cached = subprocess.run([*cli, '--workers', '1', '--download-only', ALIAS_URL],
                                check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(cached.stdout)[0]['disposition'], 'reused_cache')
        restored = subprocess.run([*cli, '--offline'], check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(restored.stdout)[0]['status'], 'restored_cache')
        self.assertEqual(self.counts()['reports'], 1)
        results = self.fetch(ALIAS_URL, OTHER_URL, offline=True)
        self.assertEqual([r['status'] for r in results], ['reused', 'cache_miss'])
        self.download.assert_called_once()

    def test_interrupted_import_leaves_valid_page_for_offline_resume(self):
        with patch.object(RankedStore, 'ingest_report', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.fetch()
        self.assertEqual(self.counts()['reports'], 0)
        self.assertEqual(self.fetch(offline=True)[0]['status'], 'restored_cache')
        self.assertEqual(self.fetch()[0]['status'], 'reused')
        self.assertEqual(self.counts()['metadata'], 1)
        self.download.assert_called_once()

    def test_interrupted_manifest_publication_recovered_without_another_download(self):
        cache = self.root / 'fetch-cache'
        with patch.object(Path, 'replace', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.fetch(download_only=True)
        self.assertTrue((cache / (ID + '.pending')).is_file())
        self.assertFalse((cache / (ID + '.json')).exists())
        result = fetch_replays(self.root, offline=True, downloader=self.download)
        self.assertEqual(result[0]['status'], 'restored_cache')
        self.assertFalse((cache / (ID + '.pending')).exists())
        self.assertTrue((cache / (ID + '.json')).is_file())
        self.download.assert_called_once()

    def test_incomplete_pending_write_does_not_replace_previous_page(self):
        self.download.return_value = source_page(partial=True)
        self.fetch(download_only=True)
        cache = self.root / 'fetch-cache'
        pending = cache / (ID + '.pending')
        write_record(pending, ID, ALIAS_URL, 'page_cached', sha256=digest(self.payload))
        result = fetch_replays(self.root, offline=True, downloader=self.download)
        self.assertEqual(result[0]['status'], 'partial')
        self.assertFalse(pending.exists())
        self.download.assert_called_once()

    def test_failed_upgrade_preserves_download_only_partial_and_offline_integrity(self):
        self.download.return_value = source_page(partial=True)
        result = self.fetch(download_only=True)[0]
        self.assertEqual(result['status'], 'partial')
        self.download.side_effect = FetchFailure('HTTP 403: Forbidden')
        self.assertEqual(self.fetch(download_only=True, retry_failed=True)[0]['status'], 'failed')
        self.assertEqual(self.fetch(offline=True)[0]['status'], 'partial')
        page = self.root / 'fetch-cache/pages' / (result['cache']['sha256'] + '.html')
        page.write_bytes(b'corrupt')
        self.assertEqual(self.fetch(offline=True)[0]['status'], 'cache_miss')
        self.assertEqual(self.download.call_count, 2)

    def test_failed_upgrade_keeps_indexed_partial_for_offline_recovery(self):
        self.download.return_value = source_page(partial=True)
        first = self.fetch()[0]
        self.download.side_effect = FetchFailure('HTTP 403: Forbidden')
        for download_only in (False, True):
            with self.subTest(download_only=download_only):
                failed = self.fetch(ALIAS_URL, retry_failed=True, download_only=download_only)[0]
                self.assertEqual(failed['status'], 'failed')
                record = json.loads((self.root / 'fetch-cache' / (ID + '.json')).read_bytes())
                self.assertEqual(record['status'], 'page_cached')
                self.assertEqual(record['url'], URL)
                self.assertEqual(record['sha256'], first['report']['source_sha256'])
                self.assertEqual(record['upgrade_failure'], failed['failure'])
                self.assertEqual(self.fetch()[0]['status'], 'partial')
                with RankedStore(self.db) as store, store.db:
                    store.db.execute('DELETE FROM reports')
                result, = fetch_replays(self.root, offline=True, downloader=self.download)
                self.assertEqual(result['status'], 'partial')
                self.assertEqual(result['disposition'], 'restored_cache')
        self.assertEqual(self.download.call_count, 3)

    def test_sqlite_failure_retries_local_import_without_redownloading(self):
        path = self.root / 'fetch-cache' / (ID + '.json')
        with patch.object(RankedStore, 'ingest_report', side_effect=sqlite3.IntegrityError('temporary')):
            for retry in (False, True):
                failed = self.fetch(retry_failed=retry)[0]
                self.assertEqual(failed['status'], 'failed')
                record = json.loads(path.read_bytes())
                self.assertEqual(record['status'], 'page_cached')
                self.assertEqual(record['import_failure'], failed['failure'])
                self.assertEqual(record['sha256'], digest(self.payload))
        result, = fetch_replays(self.root, offline=True, downloader=self.download)
        self.assertEqual(result['status'], 'restored_cache')
        self.assertNotIn('import_failure', json.loads(path.read_bytes()))
        self.assertEqual(self.counts()['metadata'], 1)
        self.download.assert_called_once()

    def test_offline_compares_distinct_complete_report_from_separate_importer(self):
        self.fetch(download_only=True)
        other = self.root / 'existing.html'
        other.write_bytes(source_page(action=19))
        with RankedStore(self.db) as store:
            store.ingest_report(other, ALIAS_URL)
        result, = fetch_replays(self.root, offline=True, downloader=self.download)
        self.assertEqual(result['status'], 'needs_review')
        self.assertEqual(result['report']['conflicting_source_hashes'], [digest(self.payload)])
        self.assertEqual(result['report']['source_sha256'], digest(other.read_bytes()))
        self.assertEqual(self.fetch()[0]['status'], 'needs_review')
        self.download.assert_called_once()

    def test_invalid_modes_and_concurrency_never_start_a_request(self):
        for workers in (0, 5, False, 2.5):
            with self.assertRaises(FetchFailure):
                self.fetch(workers=workers)
        for option in ({'retry_failed': True}, {'download_only': True}):
            with self.assertRaises(FetchFailure):
                self.fetch(offline=True, **option)
        self.download.assert_not_called()

    def test_database_lock_is_released_for_download_and_reacquired_for_import(self):
        started, release, cached = Event(), Event(), Event()
        original = ranked_fetch._consume

        def download(link):
            started.set()
            self.assertTrue(release.wait(5))
            return self.payload

        def consume(*args):
            cached.set()
            return original(*args)

        self.download.side_effect = download
        with patch.object(ranked_fetch, '_consume', consume), ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(self.fetch)
            self.assertTrue(started.wait(5))
            with (self.root / 'refresh.lock').open('a+b') as stream:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                release.set()
                self.assertTrue(cached.wait(5))
                self.assertTrue((self.root / 'fetch-cache' / (ID + '.json')).exists())
                self.assertEqual(self.counts()['reports'], 0)
                self.assertFalse(worker.done())
            self.assertEqual(worker.result(timeout=5)[0]['status'], 'imported')
        self.download.assert_called_once()

    def test_download_only_runs_while_refresh_blocks_offline_writer(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with (self.root / 'refresh.lock').open('a+b') as stream:
                fcntl.flock(stream, fcntl.LOCK_EX)
                result = pool.submit(self.fetch, download_only=True).result(timeout=5)
                self.assertEqual(result[0]['status'], 'page_cached')
                writer = pool.submit(self.fetch, offline=True)
                with self.assertRaises(TimeoutError):
                    writer.result(timeout=0.1)
            self.assertEqual(writer.result(timeout=5)[0]['status'], 'restored_cache')
        self.download.assert_called_once()

    def test_cross_process_fetch_is_serialized(self):
        calls = self.root / 'calls.log'
        fixture = self.root / 'fixture.html'
        fixture.write_bytes(self.payload)
        script = r'''
import json
from pathlib import Path
import sys
import time
from tools.ranked_fetch import fetch_replays
root, url, fixture, calls = sys.argv[1:]
def fake_download(_):
    with open(calls, 'a') as stream:
        stream.write('download\n')
    time.sleep(0.15)
    return Path(fixture).read_bytes()
print(json.dumps(fetch_replays(root, [url], downloader=fake_download)))
'''
        workers = [subprocess.Popen([sys.executable, '-c', script, str(self.root), url,
                                     str(fixture), str(calls)],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                   for url in (URL, ALIAS_URL)]
        statuses = []
        try:
            for worker in workers:
                stdout, stderr = worker.communicate(timeout=15)
                self.assertEqual(worker.returncode, 0, stderr)
                statuses.append(json.loads(stdout)[0]['status'])
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
                    worker.communicate()
        self.assertCountEqual(statuses, ['imported', 'reused'])
        self.assertEqual(calls.read_text().splitlines(), ['download'])


class RankedDownloadTests(unittest.TestCase):
    def response(self, *, url=URL, length=None, payload=b'page'):
        response = Mock()
        response.status = 200
        response.headers = {} if length is None else {'Content-Length': str(length)}
        response.geturl.return_value = url
        response.read.return_value = payload
        context = Mock()
        context.__enter__ = Mock(return_value=response)
        context.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = context
        return opener, response

    def test_exact_public_get_with_no_redirect_handler(self):
        opener, response = self.response(length=4)
        with patch('tools.ranked_fetch.build_opener', return_value=opener) as build:
            self.assertEqual(download_page(URL), b'page')
        handler = build.call_args.args[0]
        self.assertIsInstance(handler, NoRedirect)
        self.assertIsNone(handler.redirect_request(None, None, 302, None, None, ALIAS_URL))
        tls = build.call_args.args[1]
        self.assertIsInstance(tls, HTTPSHandler)
        self.assertTrue(tls._context.check_hostname)
        self.assertEqual(tls._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(opener.open.call_args.args[0].get_method(), 'GET')
        self.assertEqual(opener.open.call_args.args[0].full_url, URL)
        response.read.assert_called_once_with(32 * 1024 * 1024 + 1)
        self.assertEqual(opener.open.call_args.args[0].get_header('Accept-encoding'), 'identity')

    def test_exact_localized_public_get_without_alias_redirect(self):
        opener, _ = self.response(url=LOCALIZED_URL, length=4)
        with patch('tools.ranked_fetch.build_opener', return_value=opener) as build:
            self.assertEqual(download_page(LOCALIZED_URL), b'page')
        self.assertEqual(opener.open.call_args.args[0].full_url, LOCALIZED_URL)
        self.assertIsNone(build.call_args.args[0].redirect_request(None, None, 302, None, None, URL))
        opener, response = self.response(url=URL)
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page(LOCALIZED_URL)
        response.read.assert_not_called()

    def test_no_redirect_or_oversized_or_incomplete_body(self):
        opener, response = self.response(url=ALIAS_URL)
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page(URL)
        response.read.assert_not_called()
        opener, response = self.response(length=9)
        with patch('tools.ranked_fetch.MAX_BYTES', 8), patch(
                'tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page(URL)
        response.read.assert_not_called()
        opener, response = self.response(payload=b'x' * 9)
        with patch('tools.ranked_fetch.MAX_BYTES', 8), patch(
                'tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page(URL)
        response.read.assert_called_once_with(9)
        opener, response = self.response(length=5, payload=b'page')
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page(URL)
        opener, response = self.response(length='9' * 4500)
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page(URL)
        response.read.assert_not_called()

    def test_http_error_remains_failure(self):
        opener = Mock()
        opener.open.side_effect = HTTPError(URL, 403, 'Forbidden', {}, None)
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                FetchFailure, 'HTTP 403'):
            download_page(URL)
        opener.open.assert_called_once()

    def gzip_response(self, payload, *, encoding='gzip', **kwargs):
        opener, response = self.response(payload=payload, **kwargs)
        if encoding is not None:
            response.headers['Content-Encoding'] = encoding
        return opener, response

    def test_gzip_exact_request_and_identity_fallback(self):
        original = b'<html>synthetic fixture</html>'
        compressed = gzip.compress(original, mtime=0)
        for encoding, payload in (('GZIP', compressed), ('identity', original), (None, original)):
            with self.subTest(encoding=encoding):
                opener, response = self.gzip_response(payload, encoding=encoding, length=len(payload))
                with patch('tools.ranked_fetch.build_opener', return_value=opener) as build:
                    self.assertEqual(download_page_gzip(URL), original)
                self.assertIsInstance(build.call_args.args[0], NoRedirect)
                tls = build.call_args.args[1]
                self.assertTrue(tls._context.check_hostname)
                self.assertEqual(tls._context.verify_mode, ssl.CERT_REQUIRED)
                request = opener.open.call_args.args[0]
                self.assertEqual(request.full_url, URL)
                self.assertEqual(request.get_method(), 'GET')
                self.assertEqual(request.get_header('Accept-encoding'), 'gzip, identity')
                response.read.assert_called_once_with(32 * 1024 * 1024 + 1)

    def test_gzip_both_limits_and_exact_decompressed_boundary(self):
        limit = 64
        for length in (None, limit + 1):
            opener, response = self.gzip_response(b'x' * (limit + 1), length=length)
            with self.subTest(length=length), patch('tools.ranked_fetch.MAX_BYTES', limit), patch(
                    'tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                    FetchFailure, 'Response exceeds'):
                download_page_gzip(URL)
            if length is None:
                response.read.assert_called_once_with(limit + 1)
            else:
                response.read.assert_not_called()
        for size in (limit, limit + 1):
            original = b'Z' * size
            compressed = gzip.compress(original, mtime=0)
            self.assertLess(len(compressed), limit)
            opener, _ = self.gzip_response(compressed)
            with self.subTest(size=size), patch('tools.ranked_fetch.MAX_BYTES', limit), patch(
                    'tools.ranked_fetch.build_opener', return_value=opener):
                if size == limit:
                    self.assertEqual(download_page_gzip(URL), original)
                else:
                    with self.assertRaisesRegex(FetchFailure, 'Decompressed response exceeds'):
                        download_page_gzip(URL)

    def test_gzip_crc_size_truncation_and_extra_bytes_are_rejected(self):
        compressed = gzip.compress(b'<html>page</html>', mtime=0)
        bad_crc = compressed[:-8] + bytes([compressed[-8] ^ 1]) + compressed[-7:]
        bad_size = compressed[:-1] + bytes([compressed[-1] ^ 1])
        cases = ((bad_crc, 'Invalid gzip'), (bad_size, 'Invalid gzip'),
                 (compressed[:-1], 'Incomplete gzip'), (b'', 'Incomplete gzip'),
                 (compressed + compressed, 'Unexpected data'),
                 (compressed + b'\x00', 'Unexpected data'), (b'invalid', 'Invalid gzip'))
        for payload, message in cases:
            with self.subTest(message=message, payload=payload):
                opener, _ = self.gzip_response(payload, length=len(payload))
                with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                        FetchFailure, message):
                    download_page_gzip(URL)
        opener, _ = self.gzip_response(compressed, length=len(compressed) + 1)
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                FetchFailure, 'Incomplete HTTP'):
            download_page_gzip(URL)

    def test_gzip_rejects_ambiguous_or_unsupported_headers_and_redirects(self):
        for encoding in ('br', 'gzip, gzip', 'gzip, identity'):
            opener, response = self.gzip_response(b'page', encoding=encoding)
            with self.subTest(encoding=encoding), patch(
                    'tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                    FetchFailure, 'Unsupported compressed'):
                download_page_gzip(URL)
            response.read.assert_not_called()
        for name in ('Content-Encoding', 'Content-Length'):
            opener, response = self.gzip_response(b'page')
            response.headers = HTTPMessage()
            response.headers.add_header(name, 'gzip' if name == 'Content-Encoding' else '4')
            response.headers.add_header(name, 'identity' if name == 'Content-Encoding' else '5')
            with self.subTest(name=name), patch(
                    'tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                    FetchFailure, f'Ambiguous {name}'):
                download_page_gzip(URL)
            response.read.assert_not_called()
        opener, response = self.gzip_response(b'page', url=ALIAS_URL)
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaises(FetchFailure):
            download_page_gzip(URL)
        response.read.assert_not_called()
        opener, response = self.gzip_response(b'page')
        response.status = 429
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                FetchFailure, 'HTTP 429'):
            download_page_gzip(URL)
        response.read.assert_not_called()
        with patch('tools.ranked_fetch.build_opener') as build, self.assertRaises(FetchFailure):
            download_page_gzip(URL.replace('https:', 'http:'))
        build.assert_not_called()
        opener, response = self.gzip_response(gzip.compress(b'page', mtime=0))
        with patch('tools.ranked_fetch.build_opener', return_value=opener), self.assertRaisesRegex(
                FetchFailure, 'Unsupported compressed'):
            download_page(URL)
        response.read.assert_not_called()

    def test_gzip_archive_preserves_decoded_html_and_sha(self):
        original = source_page()
        compressed = gzip.compress(original, mtime=0)
        opener, _ = self.gzip_response(compressed, length=len(compressed))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with RankedStore(root / 'ranked.sqlite3'):
                pass
            with patch('tools.ranked_fetch.build_opener', return_value=opener):
                result = fetch_replays(root, [URL], downloader=download_page_gzip)[0]
            self.assertEqual(result['status'], 'imported')
            self.assertEqual(result['report']['source_sha256'], digest(original))
            self.assertEqual(Path(result['report']['local_path']).read_bytes(), original)
            self.assertEqual(fetch_replays(root, [URL], offline=True)[0]['status'], 'reused')


if __name__ == '__main__':
    unittest.main()
