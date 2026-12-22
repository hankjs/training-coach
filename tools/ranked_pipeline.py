"""Import local ranked pages, drain eligible public sibling links and refresh the archive."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
from threading import Event, Lock, Thread
import time

from . import ranked_fetch as fetch, ranked_parse_cache, ranked_queue, ranked_tracks
from .ranked_store import SFSTATS_CHARACTERS, normalized_name


DEFAULT_INTERVAL = 1.0
MIN_INTERVAL = 0.5
PREPARSE_INTERVAL = 120.0


def seed_links(urls, files):
    """Validate the entire seed list before taking locks or starting any requests."""
    links = {}
    for url in urls:
        links.setdefault(fetch.replay_id(url), url)
    for file in files:
        with Path(file).open(encoding='utf-8-sig') as stream:
            for line_number, line in enumerate(stream, 1):
                url = line.strip()
                if not url or url.startswith('#'):
                    continue
                try:
                    links.setdefault(fetch.replay_id(url), url)
                except fetch.FetchFailure as exc:
                    raise ValueError(f'{file}, line {line_number}: {exc}') from exc
    return links


class _Requests:
    """One start interval across all workers and discovery passes in this run."""

    def __init__(self, downloader, interval):
        self.downloader = downloader
        self.interval = interval
        self.lock = Lock()
        self.next_start = 0
        self.stop = Event()
        self.sent = 0

    def collect(self, cache, replay, url, job):
        with self.lock:
            delay = max(0, self.next_start - time.monotonic())
            if self.stop.wait(delay):
                return {'replay_id': replay, 'status': 'deferred', 'reason': 'HTTP 429: batch stopped'}
            self.next_start = time.monotonic() + self.interval

        try:
            return fetch._download(cache, url, replay, job, self.downloader, self.stop)
        except BaseException:
            self.stop.set()
            raise


def _quota_history(store, cache, stats, paths, workers):
    """Verify already indexed receipts concurrently, serially repair the rest.

    The collector holds fetch.lock. Take a short metadata snapshot and release
    SQLite before reading any pages. Planning and publication recheck sources.
    """
    with fetch.index_lock(cache.parent):
        known = {rid: (sha, source, json.loads(row)) for rid, sha, source, row in store.db.execute("""
            SELECT replay_id,source_sha256,sources.path,reports.row_json
            FROM reports JOIN candidates USING(replay_id,source_sha256)
            JOIN sources ON sources.sha256=reports.source_sha256""")}

    def inspect(path):
        rid = path.stem
        if rid not in known:
            return None
        sha, source, report = known[rid]
        if report.get('conflicting_source_hashes'):
            return None
        record = fetch.read_record(path, rid)
        if (not record or record['status'] != 'page_cached' or record.get('import_failure')
                or record['sha256'] != sha or not ranked_tracks._check_source((sha, source))[1]):
            return None
        return 'already_indexed' if report['source_complete'] else 'already_partial'

    pending = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for path, status in zip(paths, pool.map(inspect, paths)):
            if status:
                stats[status] += 1
            else:
                pending.append(path)
    return pending


def _cached(store, cache, stats, paths):
    """Consume only the pre-download snapshot, never a worker's new manifest."""
    for path in paths:
        replay = path.stem
        if not re.fullmatch(r'[A-Z0-9]{9}', replay):
            continue
        record = fetch.read_record(path, replay)
        if not record:
            yield {'replay_id': replay, 'status': 'cache_miss', 'reason': 'invalid cache manifest'}, None
            continue
        if record['status'] == 'failed':
            stats['cached_failure'] += 1
            continue
        with fetch.index_lock(cache.parent):
            row = store.db.execute('''SELECT 1 FROM reports JOIN candidates USING(replay_id,source_sha256)
                WHERE replay_id=? AND source_sha256=?''', (replay, record['sha256'])).fetchone()
            if row and not record.get('import_failure'):
                existing = store.reuse(replay)
                if existing['can_reuse'] and not existing['needs_review']:
                    stats['already_partial' if existing['needs_complete_report'] else 'already_indexed'] += 1
                    continue
        result, _ = fetch._prepare(store, cache, replay, False, False)
        if result is None:
            result = {'replay_id': replay, 'status': 'cache_miss', 'reason': 'cached page missing or invalid'}
        yield result, record['url']


def _collect(store, cache, links, requester, workers, retry_failed):
    """Use ranked_fetch's cache protocol under the outer lock, with one SQLite consumer."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {}
        try:
            for replay, url in links:
                result, job = fetch._prepare(store, cache, replay, retry_failed, False)
                if result:
                    yield result, url
                else:
                    future = pool.submit(requester.collect, cache, replay, url, job)
                    pending[future] = url
            for future in as_completed(pending):
                result = future.result()
                if result['status'] != 'deferred':
                    requester.sent += 1
                yield fetch._consume(store, cache, result), pending[future]
        except BaseException:
            requester.stop.set()
            raise


@contextmanager
def _preparse_during(folder, parse_cache, enabled):
    """Warm a caller-owned cache during longer seed runs and hand it back joined."""
    if not enabled:
        yield
        return
    stop = Event()

    def warm():
        # Short seed batches finish before the first scan. Only touch source
        # files outside the index lock, and leave final validation to build_queue.
        while not stop.wait(PREPARSE_INTERVAL):
            try:
                ranked_queue.preparse_sources(folder, parse_cache, stop=stop)
            except Exception as exc:
                logging.getLogger(__name__).warning('Ranked source preparse stopped: %s', exc)
                return

    thread = Thread(target=warm, name='ranked-preparse')
    started = False
    try:
        thread.start()
        started = True
        yield
    finally:
        # A signal may interrupt start() after the OS thread was launched.
        # Stop even an unconfirmed bootstrap; join only a confirmed start.
        should_join = started or thread.is_alive()
        stop.set()
        if should_join:
            thread.join()


def _quota_batch(folder, parse_cache, seen):
    from .ranked_plan import build_plan

    # The planner reserves both eligible sides against one global replay ID.
    # Keep its interleaved order and independently enforce the ID at dispatch.
    links = {}
    for item in build_plan(folder, parse_cache=parse_cache, exclude=frozenset(seen)):
        url = item['url']
        replay = fetch.replay_id(url)
        if item['replay_id'] != replay:
            raise ValueError('Quota plan URL and replay ID disagree.')
        if replay not in seen:
            links.setdefault(replay, url)
    return links


def run(root, urls=(), *, url_files=(), offline=False, workers=fetch.DEFAULT_WORKERS,
        interval=DEFAULT_INTERVAL, retry_failed=False, downloader=None, preparse=False,
        per_player=False, sha_workers=1):
    """Use the build archive root containing derived/roster.json and ranked/."""
    if type(workers) is not int or not 1 <= workers <= fetch.MAX_WORKERS:
        raise ValueError(f'Expected 1 to {fetch.MAX_WORKERS} workers.')
    if not math.isfinite(interval) or interval < MIN_INTERVAL:
        raise ValueError(f'Expected a request interval of at least {MIN_INTERVAL} seconds.')
    if type(sha_workers) is not int or not 1 <= sha_workers <= ranked_tracks.MAX_SHA_WORKERS:
        raise ValueError('Invalid SHA worker count.')
    if per_player and (offline or urls or url_files or retry_failed):
        raise ValueError('Per-player collection uses verified local candidates only. '
                         'Omit explicit seeds, --offline and --retry-failed.')
    seeds = seed_links(urls, url_files)
    if offline and (seeds or retry_failed):
        raise ValueError('Offline mode scans the local cache only. Omit URLs and --retry-failed.')
    root = Path(root).resolve()
    folder = root / 'ranked'
    db = folder / fetch.DB_NAME
    if not db.is_file():
        raise ValueError(f'Ranked database does not exist: {db}')
    roster = json.loads((root / 'derived/roster.json').read_bytes())['characters']
    names = sorted({normalized_name(row['name']) for cid, row in roster.items() if cid != 'common'})
    if not names or not set(names) <= set(SFSTATS_CHARACTERS.values()):
        raise ValueError('Expected purchased characters with recognized names.')
    cache = folder / 'fetch-cache'
    cache.mkdir(exist_ok=True)
    (cache / 'pages').mkdir(exist_ok=True)
    requester = _Requests(downloader or fetch.download_page, interval)
    counts = Counter()
    cache_stats = Counter()
    issues = {}
    passes = []
    seen = set()

    def record(result, url):
        replay, status = result['replay_id'], result['status']
        counts[status] += 1
        if status in ('reused', 'imported', 'restored_cache'):
            issues.pop(replay, None)
            return
        reason = result.get('reason') or result.get('failure', {}).get('reason')
        report = result.get('report') or {}
        issues[replay] = {'replay_id': replay, 'status': status, 'url': url,
                          'reason': reason or report.get('missing') or report.get('status') or status}

    # Keep one collector per cache. The per-operation index lock is released
    # between pages, including while workers are downloading and rate limiting.
    with (cache / 'fetch.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with fetch.open_store(folder) as store:
            fetch._recover_pages(cache)
            history = sorted(cache.glob('*.json'))
            if per_player and sha_workers > 1:
                history = _quota_history(store, cache, cache_stats, history, sha_workers)

            def seed_jobs():
                # Submit only new IDs before the expensive historical checks.
                # _collect keeps downloading while this thread imports old pages.
                if seeds:
                    existing = {path.stem for path in history}
                    existing.update(row[0] for row in store.db.execute('SELECT replay_id FROM reports'))
                    for replay, url in seeds.items():
                        if replay not in existing:
                            seen.add(replay)
                            yield replay, url
                for result, url in _cached(store, cache, cache_stats, history):
                    cache_stats[result['status']] += 1
                    record(result, url)
                    # Don't repeat import failures. A seed can repair a cache miss.
                    if result['status'] != 'cache_miss' and not (retry_failed and result['status'] == 'partial'):
                        seen.add(result['replay_id'])
                for replay, url in seeds.items():
                    if replay not in seen:
                        seen.add(replay)
                        yield replay, url

            def collect(stage, jobs):
                batch = Counter()
                for result, url in _collect(store, cache, jobs, requester, workers,
                                            retry_failed and stage == 'seeds'):
                    batch[result['status']] += 1
                    record(result, url)
                if batch:
                    passes.append({'stage': stage, 'statuses': dict(batch)})

            parse_cache = {}
            persist_parsing = per_player and preparse
            if persist_parsing:
                try:
                    parse_cache = ranked_parse_cache.load(folder)
                except (OSError, ValueError, sqlite3.Error) as exc:
                    logging.getLogger(__name__).warning('Rebuilding ranked parse cache: %s', exc)
            with _preparse_during(folder, parse_cache, preparse and not offline and (bool(seeds) or per_player)):
                collect('seeds', seed_jobs())
            while per_player and not requester.stop.is_set():
                # The planner closes its read snapshot before source parsing.
                # Never run the unfiltered sibling search for a quota pass.
                links = _quota_batch(folder, parse_cache, seen)
                if persist_parsing:
                    # Only write after a full plan, with the warmer joined.
                    try:
                        ranked_parse_cache.save(folder, parse_cache)
                    except (OSError, ValueError, sqlite3.Error) as exc:
                        logging.getLogger(__name__).warning('Could not save ranked parse cache: %s', exc)
                if not links:
                    break
                seen.update(links)
                with _preparse_during(folder, parse_cache, preparse):
                    collect('per_player', links.items())
            while not offline and not per_player and not requester.stop.is_set():
                links = {}
                # build_queue holds a read transaction through its scan.
                # Avoid blocking a simultaneous SQLite refresh commit.
                with fetch.index_lock(folder):
                    discovered = ranked_queue.build_queue(folder, character_ids=names, order='diversity',
                                                          parse_cache=parse_cache)
                for url in discovered:
                    replay = fetch.replay_id(url)
                    if replay not in seen:
                        links.setdefault(replay, url)
                if not links:
                    break
                seen.update(links)
                collect('siblings', links.items())
        progress = ranked_tracks.refresh(root, sha_workers=sha_workers)
    return {'offline': offline, 'seeds': len(seeds), 'requests': requester.sent,
            'rate_limited': requester.stop.is_set(), 'cache': dict(cache_stats),
            'passes': passes, 'operation_counts': dict(counts),
            'issues': [issues[key] for key in sorted(issues)],
            'unique_stored_tracks': progress['unique_stored_tracks'],
            'qualified_character_references': len(progress['qualified_character_references']),
            'controls': progress['controls']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Build archive containing ranked/ and derived/roster.json')
    parser.add_argument('urls', metavar='URL', nargs='*', help='Optional exact public seed links')
    parser.add_argument('--url-file', type=Path, action='append', default=[],
                        help='UTF-8 list of public seed links, one per line (repeatable)')
    parser.add_argument('--workers', type=int, default=fetch.DEFAULT_WORKERS, choices=range(1, fetch.MAX_WORKERS + 1))
    parser.add_argument('--interval', type=float, default=DEFAULT_INTERVAL,
                        help='Seconds between request starts (default 1.0, minimum 0.5)')
    parser.add_argument('--offline', action='store_true', help='Only consume local cache and refresh indexes')
    parser.add_argument('--retry-failed', action='store_true', help='Retry failed/partial explicit seeds only')
    parser.add_argument('--preparse', action='store_true', help='Warm source parsing during long seed downloads')
    parser.add_argument('--gzip', action='store_true', help='Negotiate gzip transport for public requests')
    parser.add_argument('--per-player', action='store_true',
                        help='Interleave purchased characters and refill only verified top-50 player gaps')
    parser.add_argument('--sha-workers', type=int, default=1, choices=range(1, ranked_tracks.MAX_SHA_WORKERS + 1))
    args = parser.parse_intermixed_args()
    try:
        summary = run(args.root, args.urls, url_files=args.url_file, offline=args.offline,
                      workers=args.workers, interval=args.interval, retry_failed=args.retry_failed,
                      preparse=args.preparse, downloader=fetch.download_page_gzip if args.gzip else None,
                      per_player=args.per_player, sha_workers=args.sha_workers)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
    return int(bool(summary['issues'] or summary['rate_limited']))


if __name__ == '__main__':
    raise SystemExit(main())
