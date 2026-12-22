"""All ranked pipeline requests stay inside isolated, synthetic fixtures."""
import fcntl
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event, Lock, Thread, get_ident
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from tools import ranked_pipeline as pipeline
from tools.archive_io import digest
from tools.ranked_fetch import fetch_replays, replay_id
from tools.ranked_store import RankedStore
from tests.test_ranked_queue import ANCHOR, OTHER, game, group, url
from tests.test_ranked_store import report


LAST = 'LAST00001'
BROKEN = 'BROKEN001'


def page(anchor, *siblings, partial=False, extra=None):
    raw = report(anchor)
    raw['truncated'] = partial
    doc = {'report': raw, 'sets': [group([game(anchor), *[game(rid) for rid in siblings]])]}
    if extra:
        doc['sets'].extend(extra)
    return ('<link rel="canonical" href="' + url(anchor) + '"><script>' +
            json.dumps(doc) + '</script>').encode()


class RankedPipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / 'ranked'
        self.folder.mkdir()
        (self.root / 'derived').mkdir()
        # Native IDs are deliberately unrelated to source IDs. Select by roster name.
        (self.root / 'derived/roster.json').write_text(json.dumps(
            {'characters': {'99': {'name': 'ingrid'}, 'common': {'name': 'common'}}}))
        self.database = self.folder / 'ranked.sqlite3'
        with RankedStore(self.database):
            pass
        self.download = Mock(side_effect=AssertionError('unexpected download'))

    def inventory(self, *seeds, **options):
        return pipeline.run(self.root, seeds, downloader=self.download, interval=0.5, **options)

    def cache(self, rid, *siblings):
        fetch_replays(self.folder, [url(rid)], download_only=True, downloader=lambda _: page(rid, *siblings))

    def test_per_player_caps_siblings_and_reuses_across_runs(self):
        siblings = [f'QUOTA{i:04}' for i in range(12)]
        self.cache(ANCHOR, *siblings)
        self.download.side_effect = lambda link: page(replay_id(link))
        with patch.object(pipeline.ranked_queue, 'build_queue', side_effect=AssertionError('unbounded discovery')):
            result = self.inventory(per_player=True, workers=4, sha_workers=2)
            self.assertEqual(result['requests'], 9)
            self.assertEqual(result['unique_stored_tracks'], 10)
            self.assertEqual(len({call.args[0] for call in self.download.call_args_list}), 9)
            self.assertEqual(self.inventory(per_player=True)['requests'], 0)
        stats = json.loads((self.folder / 'progress.json').read_bytes())['characters']['ingrid']
        self.assertEqual(stats['assigned_player_matches'], {'1000000001': 10})

    def test_quota_preparse_reuses_facts_across_runs_and_rechecks_originals(self):
        self.cache(ANCHOR)
        first = self.inventory(per_player=True, preparse=True)
        self.assertEqual(first['unique_stored_tracks'], 1)
        with patch.object(pipeline.ranked_queue, 'parse_source', side_effect=AssertionError('reparsed')):
            self.assertEqual(self.inventory(per_player=True, preparse=True)['unique_stored_tracks'], 1)
            with RankedStore(self.database) as store:
                source = Path(store.reuse(ANCHOR)['local_path'])
            source.write_bytes(b'changed')
            after = self.inventory(per_player=True, preparse=True)
            self.assertEqual(after['unique_stored_tracks'], 0)
            self.assertEqual(after['requests'], 0)

    def test_quota_parse_cache_write_failure_does_not_stop_collection(self):
        self.cache(ANCHOR, OTHER)
        self.download.side_effect = lambda link: page(replay_id(link))
        with patch('tools.ranked_parse_cache.save', side_effect=OSError('cache unavailable')), \
                self.assertLogs(pipeline.__name__, level='WARNING'):
            result = self.inventory(per_player=True, preparse=True)
        self.assertEqual(result['requests'], 1)
        self.assertEqual(result['unique_stored_tracks'], 2)

    def test_parallel_history_only_skips_verified_indexed_receipts(self):
        self.cache(ANCHOR)
        self.inventory(offline=True)
        self.cache(OTHER)
        with patch.object(pipeline, '_cached', wraps=pipeline._cached) as fallback:
            result = self.inventory(per_player=True, sha_workers=3)
            self.assertEqual([p.stem for p in fallback.call_args.args[3]], [OTHER])
        self.assertEqual(result['cache']['already_indexed'], 1)
        self.assertEqual(result['requests'], 0)
        with patch.object(pipeline.ranked_tracks, '_check_source', return_value=('bad', False)), \
                patch.object(pipeline, '_cached', wraps=pipeline._cached) as fallback:
            self.inventory(per_player=True, sha_workers=3)
            self.assertEqual({p.stem for p in fallback.call_args.args[3]}, {OTHER, ANCHOR})

    def test_per_player_replans_unfilled_slot_without_repeating_partial(self):
        self.cache(ANCHOR, OTHER, LAST)
        batches = [[OTHER, OTHER], [OTHER, LAST], []]
        self.download.side_effect = lambda link: page(replay_id(link), partial=replay_id(link) == OTHER)

        def plan(folder, *, parse_cache, exclude):
            self.assertEqual(folder, self.folder.resolve())
            return [dict(replay_id=rid, url=url(rid)) for rid in batches.pop(0)]

        with patch('tools.ranked_plan.build_plan', side_effect=plan) as planner:
            result = self.inventory(per_player=True)
        self.assertEqual(planner.call_count, 3)
        self.assertIn(OTHER, planner.call_args_list[1].kwargs['exclude'])
        self.assertEqual([call.args[0] for call in self.download.call_args_list], [url(OTHER), url(LAST)])
        self.assertEqual(result['unique_stored_tracks'], 2)
        self.assertEqual([row['stage'] for row in result['passes']], ['per_player', 'per_player'])

    def test_per_player_rejects_unscoped_requests_and_stops_on_limit(self):
        for kwargs in (dict(offline=True), dict(retry_failed=True), dict(url_files=['unknown.txt']),
                       dict(sha_workers=0)):
            with self.assertRaises(ValueError):
                self.inventory(per_player=True, **kwargs)
        with self.assertRaises(ValueError):
            self.inventory(url(OTHER), per_player=True)
        self.cache(ANCHOR, OTHER, LAST)
        self.download.side_effect = HTTPError(url(OTHER), 429, 'Too Many Requests', {}, None)
        result = self.inventory(per_player=True, workers=1)
        self.assertTrue(result['rate_limited'])
        self.assertEqual(result['requests'], 1)
        self.assertEqual(self.download.call_count, 1)

    def test_new_seed_publishes_during_old_scan_without_being_rescanned(self):
        self.cache(ANCHOR, OTHER)
        cache = self.folder / 'fetch-cache'
        history_started, published = Event(), Event()
        read_record = pipeline.fetch.read_record
        download_page = pipeline.fetch._download

        def read(path, replay):
            if replay == ANCHOR:
                history_started.set()
                self.assertTrue(published.wait(5), 'new download waited for old manifest validation')
            return read_record(path, replay)

        def download(link):
            self.assertTrue(history_started.wait(5), 'old manifests waited for network completion')
            return page(OTHER, ANCHOR)

        def publish(*args):
            result = download_page(*args)
            self.assertTrue((cache / (OTHER + '.json')).exists())
            published.set()
            return result

        self.download.side_effect = download
        with patch.object(pipeline.fetch, 'read_record', read), patch.object(pipeline.fetch, '_download', publish):
            result = self.inventory(url(ANCHOR), url(OTHER), url(OTHER, 'alias'))
        self.download.assert_called_once_with(url(OTHER))
        self.assertEqual(result['requests'], 1)
        self.assertEqual(result['cache'], {'restored_cache': 1})
        self.assertEqual(result['operation_counts'], {'restored_cache': 1, 'imported': 1})
        self.assertEqual(result['passes'], [{'stage': 'seeds', 'statuses': {'imported': 1}}])
        self.assertEqual(result['unique_stored_tracks'], 2)

    def test_recover_pending_and_existing_report_before_retrying_old_seeds(self):
        self.cache(ANCHOR)
        cache = self.folder / 'fetch-cache'
        (cache / (ANCHOR + '.json')).rename(cache / (ANCHOR + '.pending'))
        path = self.root / 'other.html'
        path.write_bytes(page(OTHER))
        with RankedStore(self.database) as store:
            store.ingest_report(path, url(OTHER))
        self.download.side_effect = lambda _: page(LAST)
        result = self.inventory(url(OTHER), url(ANCHOR), url(LAST), retry_failed=True)
        self.download.assert_called_once_with(url(LAST))
        self.assertEqual(result['cache'], {'restored_cache': 1})
        self.assertEqual(result['passes'], [{'stage': 'seeds', 'statuses': {'imported': 1, 'reused': 1}}])
        self.assertEqual(result['unique_stored_tracks'], 3)
        self.assertTrue((cache / (ANCHOR + '.json')).exists())
        self.assertFalse((cache / (ANCHOR + '.pending')).exists())

    def test_new_seed_429_defers_old_retries_but_still_imports_history(self):
        fetch_replays(self.folder, [url(ANCHOR)], download_only=True,
                      downloader=lambda _: page(ANCHOR, partial=True))
        fetch_replays(self.folder, [url(BROKEN)], download_only=True, downloader=lambda _: b'not ready')
        self.cache(OTHER)
        cache = self.folder / 'fetch-cache'
        manifest = cache / (OTHER + '.json')
        (cache / 'pages' / (json.loads(manifest.read_bytes())['sha256'] + '.html')).unlink()
        previous = {key: (cache / (key + '.json')).read_bytes() for key in (ANCHOR, OTHER, BROKEN)}
        self.download.side_effect = HTTPError(url(LAST), 429, 'Too Many Requests', {}, None)
        seeds = (url(ANCHOR), url(BROKEN), url(OTHER), url(LAST))
        result = self.inventory(*seeds, retry_failed=True, workers=1)
        self.download.assert_called_once_with(url(LAST))
        self.assertTrue(result['rate_limited'])
        self.assertEqual(result['cache'], {'partial': 1, 'cached_failure': 1, 'cache_miss': 1})
        self.assertEqual(result['passes'], [{'stage': 'seeds', 'statuses': {'failed': 1, 'deferred': 3}}])
        self.assertEqual(result['requests'], 1)
        self.assertEqual(result['unique_stored_tracks'], 0)
        with RankedStore(self.database) as store:
            self.assertEqual(store.reuse(ANCHOR)['status'], 'partial_source')
        for key, payload in previous.items():
            self.assertEqual((cache / (key + '.json')).read_bytes(), payload)
        self.download.side_effect = lambda link: page(replay_id(link))
        repaired = self.inventory(*seeds[:3], retry_failed=True)
        self.assertEqual(repaired['requests'], 3)
        self.assertEqual(repaired['issues'], [])
        self.assertEqual(repaired['unique_stored_tracks'], 3)

    def test_multi_pass_exact_siblings_dedup_purchased_filter_and_refresh(self):
        self.cache(ANCHOR, OTHER)
        # Restricted links and unowned-only ranked matches never enter discovery.
        disallowed = group([game(OTHER), game('BLOCK0001', availability='requestable'),
                            game('WRONG0001', chars=(1, 10))])
        pages = {OTHER: page(OTHER, ANCHOR, LAST, extra=[disallowed]),
                 LAST: page(LAST, ANCHOR, OTHER)}
        starts = []

        def download(link):
            starts.append(time.monotonic())
            return pages[replay_id(link)]

        self.download.side_effect = download
        with patch.object(pipeline.ranked_queue, 'build_queue', wraps=pipeline.ranked_queue.build_queue) as queue:
            result = self.inventory()
        self.assertEqual(queue.call_count, 3)
        parse_cache = queue.call_args_list[0].kwargs['parse_cache']
        self.assertEqual(len(parse_cache), 3)
        for call in queue.call_args_list:
            self.assertEqual(call.kwargs['character_ids'], ['ingrid'])
            self.assertEqual(call.kwargs['order'], 'diversity')
            self.assertIs(call.kwargs['parse_cache'], parse_cache)
        self.assertEqual(result['cache'], {'restored_cache': 1})
        self.assertEqual(result['requests'], 2)
        self.assertGreaterEqual(starts[1] - starts[0], 0.48)
        self.assertEqual(result['unique_stored_tracks'], 3)
        self.assertEqual(result['qualified_character_references'], 3)
        self.assertEqual(result['issues'], [])
        self.assertEqual(result['controls']['unique_tracks'], 3)
        self.assertEqual(json.loads((self.folder / 'progress.json').read_bytes())['unique_stored_tracks'], 3)
        self.assertEqual(self.inventory()['requests'], 0)
        self.assertEqual(self.download.call_count, 2)

    def test_preparse_incremental_during_seeds_and_join_before_queue(self):
        self.cache(ANCHOR)
        original_preparse = pipeline.ranked_queue.preparse_sources
        original_queue = pipeline.ranked_queue.build_queue
        first, second, joined = Event(), Event(), Event()
        main_thread = get_ident()
        warmed = []
        anchor_sha, other_sha = digest(page(ANCHOR)), digest(page(OTHER))

        def preparse(folder, parse_cache, stop):
            self.assertNotEqual(get_ident(), main_thread)
            self.assertEqual(folder, self.folder.resolve())
            added = original_preparse(folder, parse_cache, stop)
            warmed.append((parse_cache, frozenset(parse_cache), added))
            if anchor_sha in parse_cache:
                first.set()
            if other_sha in parse_cache:
                second.set()
                self.assertTrue(stop.wait(5))
                joined.set()
            return added

        def download(link):
            replay = replay_id(link)
            self.assertTrue((first if replay == OTHER else second).wait(5))
            self.assertFalse(joined.is_set())
            return page(replay)

        def build(folder, **kwargs):
            self.assertTrue(joined.is_set())
            self.assertTrue(warmed)
            self.assertIs(kwargs['parse_cache'], warmed[0][0])
            self.assertIn(other_sha, kwargs['parse_cache'])
            return original_queue(folder, **kwargs)

        self.download.side_effect = download
        with patch.object(pipeline, 'PREPARSE_INTERVAL', 0.02), patch.object(
                pipeline.ranked_queue, 'preparse_sources', preparse), patch.object(
                pipeline.ranked_queue, 'build_queue', build):
            result = self.inventory(url(OTHER), url(LAST), preparse=True)
        self.assertEqual(result['requests'], 2)
        self.assertEqual(result['unique_stored_tracks'], 3)
        self.assertTrue(any(snapshot == {anchor_sha} for _, snapshot, _ in warmed))
        self.assertTrue(any(snapshot == {anchor_sha, other_sha} for _, snapshot, _ in warmed))
        self.assertEqual(sum(added for _, _, added in warmed), 2)

    def test_preparse_short_offline_and_default_runs_do_not_scan(self):
        self.download.side_effect = lambda link: page(replay_id(link))
        with patch.object(pipeline.ranked_queue, 'preparse_sources') as warm:
            self.assertEqual(self.inventory(url(ANCHOR), preparse=True)['requests'], 1)
            self.assertEqual(self.inventory(offline=True, preparse=True)['requests'], 0)
            self.assertEqual(self.inventory(preparse=True)['requests'], 0)
            self.assertEqual(self.inventory(url(OTHER))['requests'], 1)
        warm.assert_not_called()

    def test_preparse_failure_falls_back_to_formal_discovery(self):
        attempted = Event()

        def preparse(*args, **kwargs):
            attempted.set()
            raise OSError('optional preparse failed')

        def download(link):
            self.assertTrue(attempted.wait(5))
            replay = replay_id(link)
            return page(replay, OTHER) if replay == ANCHOR else page(replay)

        self.download.side_effect = download
        with patch.object(pipeline, 'PREPARSE_INTERVAL', 0.02), patch.object(
                pipeline.ranked_queue, 'preparse_sources', preparse), self.assertLogs(
                pipeline.__name__, 'WARNING') as logged:
            result = self.inventory(url(ANCHOR), preparse=True)
        self.assertIn('optional preparse failed', logged.output[0])
        self.assertEqual(result['requests'], 2)
        self.assertEqual(result['unique_stored_tracks'], 2)
        self.assertEqual(result['issues'], [])

    def test_preparse_joins_on_seed_exception_and_rate_limit(self):
        for error in (KeyboardInterrupt(), HTTPError(url(ANCHOR), 429, 'Too Many Requests', {}, None)):
            with self.subTest(error=type(error).__name__):
                entered, stopped = Event(), Event()

                def preparse(folder, parse_cache, stop):
                    entered.set()
                    self.assertTrue(stop.wait(5))
                    stopped.set()
                    return 0

                def download(link):
                    self.assertTrue(entered.wait(5))
                    raise error

                self.download.side_effect = download
                with patch.object(pipeline, 'PREPARSE_INTERVAL', 0.02), patch.object(
                        pipeline.ranked_queue, 'preparse_sources', preparse), patch.object(
                        pipeline.ranked_queue, 'build_queue') as build:
                    if isinstance(error, KeyboardInterrupt):
                        with self.assertRaises(KeyboardInterrupt):
                            self.inventory(url(ANCHOR), preparse=True)
                    else:
                        result = self.inventory(url(ANCHOR), preparse=True)
                        self.assertTrue(result['rate_limited'])
                        self.assertEqual(result['requests'], 1)
                self.assertTrue(stopped.is_set())
                build.assert_not_called()

    def test_preparse_interrupt_after_thread_start_stops_and_joins(self):
        entered, stopped, joined = Event(), Event(), Event()
        original = KeyboardInterrupt('interrupted during start')
        test = self

        class InterruptedThread(Thread):
            def start(thread):
                super().start()
                test.assertTrue(entered.wait(5))
                raise original

            def join(thread):
                super().join(timeout=5)
                test.assertFalse(thread.is_alive())
                joined.set()

        def preparse(folder, parse_cache, stop):
            entered.set()
            test.assertTrue(stop.wait(5))
            stopped.set()
            return 0

        with patch.object(pipeline, 'Thread', InterruptedThread), patch.object(
                pipeline, 'PREPARSE_INTERVAL', 0.02), patch.object(
                pipeline.ranked_queue, 'preparse_sources', preparse), patch.object(
                pipeline.ranked_queue, 'build_queue') as build:
            with self.assertRaises(KeyboardInterrupt) as caught:
                self.inventory(url(ANCHOR), preparse=True)
            self.assertIs(caught.exception, original)
        self.assertTrue(stopped.is_set())
        self.assertTrue(joined.is_set())
        self.download.assert_not_called()
        build.assert_not_called()

    def test_preparse_start_failure_does_not_join_unstarted_thread(self):
        for original in (KeyboardInterrupt('interrupted before start'), RuntimeError('cannot start thread')):
            with self.subTest(error=type(original).__name__):
                test = self

                class FailedThread(Thread):
                    def start(thread):
                        raise original

                    def join(thread):
                        test.fail('unstarted preparse thread was joined')

                with patch.object(pipeline, 'Thread', FailedThread), patch.object(
                        pipeline.ranked_queue, 'preparse_sources') as warm, patch.object(
                        pipeline.ranked_queue, 'build_queue') as build:
                    with self.assertRaises(type(original)) as caught:
                        self.inventory(url(ANCHOR), preparse=True)
                    self.assertIs(caught.exception, original)
                warm.assert_not_called()
                build.assert_not_called()
                self.download.assert_not_called()

    def test_cli_gzip_and_preparse_are_optional(self):
        cli = ['ranked_pipeline', str(self.root), url(ANCHOR)]
        summary = {'issues': [], 'rate_limited': False}
        for flags in ([], ['--gzip', '--preparse']):
            with self.subTest(flags=flags), patch.object(sys, 'argv', cli + flags), patch.object(
                    pipeline, 'run', return_value=summary) as run, patch('builtins.print'):
                self.assertEqual(pipeline.main(), 0)
            self.assertIs(run.call_args.kwargs['downloader'], pipeline.fetch.download_page_gzip if flags else None)
            self.assertEqual(run.call_args.kwargs['preparse'], bool(flags))

    def test_files_aliases_failure_isolation_and_retry_only_explicit(self):
        source = self.root / 'seeds.txt'
        source.write_text('\ufeff# Public links\n\n' + url(ANCHOR, 'alias') + '\n' + url(BROKEN) + '\n')
        self.download.side_effect = lambda link: (page(ANCHOR, BROKEN) if link == url(ANCHOR) else b'no report')
        result = self.inventory(url(ANCHOR), url(ANCHOR), url_files=[source, source])
        self.assertEqual(result['seeds'], 2)
        self.assertEqual(result['requests'], 2)
        self.assertEqual(result['unique_stored_tracks'], 1)
        self.assertEqual([(r['replay_id'], r['status']) for r in result['issues']], [(BROKEN, 'failed')])
        self.assertEqual(self.inventory(url(BROKEN))['issues'][0]['status'], 'cached_failure')
        self.assertEqual(self.inventory(retry_failed=True)['requests'], 0)
        self.download.side_effect = lambda link: page(BROKEN, ANCHOR)
        resumed = self.inventory(url(BROKEN), retry_failed=True)
        self.assertEqual(resumed['unique_stored_tracks'], 2)
        self.assertEqual(resumed['issues'], [])

    def test_429_during_interval_blocks_unsent_and_other_discovery(self):
        self.cache(ANCHOR, OTHER)

        def limited(link):
            time.sleep(0.03)
            raise HTTPError(link, 429, 'Too Many Requests', {}, None)

        self.download.side_effect = limited
        result = self.inventory(url(BROKEN), url(LAST), url('WAIT00001'))
        self.download.assert_called_once_with(url(BROKEN))
        self.assertTrue(result['rate_limited'])
        self.assertEqual(result['requests'], 1)
        self.assertEqual(result['passes'][0]['statuses'], {'failed': 1, 'deferred': 2})
        self.assertFalse((self.folder / 'fetch-cache' / (LAST + '.json')).exists())
        self.assertEqual(result['unique_stored_tracks'], 1)
        self.assertEqual(self.inventory(offline=True)['requests'], 0)
        self.download.side_effect = lambda link: page(replay_id(link))
        resumed = self.inventory(url(LAST))
        self.assertEqual(resumed['requests'], 2)
        self.assertEqual(resumed['unique_stored_tracks'], 3)

    def test_concurrent_slow_downloads_and_lock_scope(self):
        gate = Event()
        count_lock = Lock()
        live = peak = 0

        def download(link):
            nonlocal live, peak
            with (self.folder / 'fetch-cache/fetch.lock').open('a+b') as stream, self.assertRaises(BlockingIOError):
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with count_lock:
                live += 1
                peak = max(peak, live)
                if live == 2:
                    gate.set()
            self.assertTrue(gate.wait(5))
            with count_lock:
                live -= 1
            return page(replay_id(link))

        self.download.side_effect = download
        result = self.inventory(url(ANCHOR), url(OTHER))
        self.assertEqual(peak, 2)
        self.assertEqual(result['unique_stored_tracks'], 2)
        with (self.folder / 'fetch-cache/fetch.lock').open('a+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_refresh_can_run_during_network_and_consumption_waits_for_its_lock(self):
        downloading = Event()
        release = Event()
        cached = Event()
        original = pipeline.fetch._consume

        def download(link):
            downloading.set()
            self.assertTrue(release.wait(5))
            return page(ANCHOR)

        def consume(*args):
            cached.set()
            return original(*args)

        self.download.side_effect = download
        with patch.object(pipeline.fetch, '_consume', consume), ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(self.inventory, url(ANCHOR))
            self.assertTrue(downloading.wait(5))
            with (self.folder / 'refresh.lock').open('a+b') as stream:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                release.set()
                self.assertTrue(cached.wait(5))
                self.assertTrue((self.folder / 'fetch-cache' / (ANCHOR + '.json')).exists())
                self.assertFalse(task.done())
            self.assertEqual(task.result(timeout=5)['unique_stored_tracks'], 1)
        self.download.assert_called_once()

    def test_offline_cli_no_discovery_and_partial_cache_resume(self):
        self.cache(ANCHOR, OTHER)
        cli = [sys.executable, '-B', '-m', 'tools.ranked_pipeline', str(self.root), '--offline']
        closed = subprocess.run(cli, capture_output=True, text=True, check=True, timeout=10)
        result = json.loads(closed.stdout)
        self.assertEqual(result['requests'], 0)
        self.assertEqual(result['unique_stored_tracks'], 1)
        self.assertFalse((self.folder / 'fetch-cache' / (OTHER + '.json')).exists())
        fetch_replays(self.folder, [url(LAST)], download_only=True, downloader=lambda _: page(LAST, partial=True))
        result = self.inventory(offline=True)
        self.assertEqual(result['cache'], {'already_indexed': 1, 'partial': 1})
        self.assertEqual(result['issues'][0]['status'], 'partial')
        self.assertEqual(self.inventory(offline=True)['cache'], {'already_indexed': 1, 'already_partial': 1})
        self.download.assert_not_called()

    def test_interruption_recovery_and_invalid_input_never_requests(self):
        bad = self.root / 'invalid.txt'
        bad.write_text(url(OTHER) + '\nhttps://example.org/invalid\n')
        with self.assertRaisesRegex(ValueError, 'line 2'):
            self.inventory(url(ANCHOR), url_files=[bad])
        for options in ({'interval': 0}, {'interval': float('nan')}, {'workers': 5}, {'offline': True}):
            with self.assertRaises(ValueError):
                pipeline.run(self.root, [url(ANCHOR)], downloader=self.download, **options)
        self.download.assert_not_called()
        self.download.side_effect = lambda link: page(replay_id(link))
        with patch.object(RankedStore, 'ingest_report', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.inventory(url(ANCHOR))
        self.assertEqual(self.inventory(offline=True)['unique_stored_tracks'], 1)
        self.download.assert_called_once()

    def test_conflicting_pending_manifest_and_existing_report_never_qualify(self):
        self.cache(ANCHOR)
        raw = report(ANCHOR)
        raw['timeline']['players'][0]['actions'][0][1] = 999
        other = self.root / 'other.json'
        other.write_text(json.dumps(raw))
        with RankedStore(self.database) as store:
            store.ingest_report(other, url(ANCHOR))
        result = self.inventory(offline=True)
        self.assertEqual(result['unique_stored_tracks'], 0)
        self.assertEqual(result['issues'][0]['status'], 'needs_review')
        self.download.assert_not_called()

    def test_conflict_added_after_initial_index_remains_an_issue(self):
        self.cache(ANCHOR)
        self.assertEqual(self.inventory(offline=True)['unique_stored_tracks'], 1)
        raw = report(ANCHOR)
        raw['timeline']['players'][0]['actions'][0][1] = 999
        other = self.root / 'other.json'
        other.write_text(json.dumps(raw))
        with RankedStore(self.database) as store:
            store.ingest_report(other, url(ANCHOR))
        for _ in range(2):
            result = self.inventory(offline=True)
            self.assertEqual(result['cache'], {'needs_review': 1})
            self.assertEqual(result['issues'][0]['status'], 'needs_review')
            self.assertEqual(result['unique_stored_tracks'], 0)
        self.download.assert_not_called()

    def test_one_failed_cache_import_is_not_repeated_by_seeds_or_siblings(self):
        self.cache(ANCHOR, OTHER)
        self.cache(OTHER, ANCHOR)
        original = RankedStore.ingest_report
        failed = []

        def import_one(store, path, link):
            if replay_id(link) == OTHER:
                failed.append(link)
                raise sqlite3.IntegrityError('temporary')
            return original(store, path, link)

        with patch.object(RankedStore, 'ingest_report', import_one):
            result = self.inventory(url(OTHER))
        self.assertEqual(failed, [url(OTHER)])
        self.assertEqual(result['unique_stored_tracks'], 1)
        self.assertEqual(result['issues'][0]['status'], 'failed')
        self.assertEqual(self.inventory(offline=True)['unique_stored_tracks'], 2)
        self.download.assert_not_called()
