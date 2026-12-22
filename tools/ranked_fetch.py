"""Cache public SFStats replay pages and index their validated offline reports."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import fcntl
import http.client
import json
from pathlib import Path
import re
import sqlite3
import ssl
from threading import Event
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
import zlib

from .archive_io import digest, encode, save
from .import_sfstats import MAX_BYTES, ImportFailure
from .ranked_inventory import read_local
from .ranked_store import RankedStore, page_rows, report_info


DB_NAME = 'ranked.sqlite3'
CACHE_SCHEMA = 1
DEFAULT_WORKERS = 2
MAX_WORKERS = 4
REPLAY_URL = re.compile(
    r'https://sfstats\.app/(?:zh-cn/)?replays/((?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})+)-([A-Z0-9]{9})'
)


class FetchFailure(ValueError):
    """The public response could not provide a report suitable for import."""


def replay_id(url):
    match = REPLAY_URL.fullmatch(url)
    if not match:
        raise FetchFailure('Expected a public HTTPS SFStats replay slug ending in a nine-character ID.')
    try:
        slug = unquote(match[1], errors='strict')
    except UnicodeDecodeError as exc:
        raise FetchFailure('Invalid encoded replay slug.') from exc
    if any(character in '/\\?#%' or not character.isprintable() for character in slug):
        raise FetchFailure('Invalid encoded replay slug.')
    return match[2]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_page(url):
    """Fetch a single exact public page, with no redirects or unbounded bodies."""
    return _download_page(url, allow_gzip=False)


def download_page_gzip(url):
    """Opt in to gzip transport, returning the verified, uncompressed HTML."""
    return _download_page(url, allow_gzip=True)


def _decode_gzip(payload):
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        decoded = decoder.decompress(payload, MAX_BYTES + 1)
    except zlib.error as exc:
        raise FetchFailure(f'Invalid gzip response: {exc}') from exc
    if len(decoded) > MAX_BYTES or decoder.unconsumed_tail:
        raise FetchFailure('Decompressed response exceeds the 32 MiB limit.')
    if not decoder.eof:
        raise FetchFailure('Incomplete gzip response.')
    if decoder.unused_data:
        raise FetchFailure('Unexpected data after the gzip member.')
    return decoded


def _download_page(url, *, allow_gzip):
    replay_id(url)
    request = Request(url, method='GET', headers={
        'Accept': 'text/html',
        'Accept-Encoding': 'gzip, identity' if allow_gzip else 'identity',
        'User-Agent': 'training-coach-ranked-fetch/1.0',
    })
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(request, timeout=30) as response:
            if response.status == 429:
                raise FetchFailure('HTTP 429: Too Many Requests')
            if response.status != 200 or response.geturl() != url:
                raise FetchFailure('Expected HTTP 200 at the exact requested URL.')
            if hasattr(response.headers, 'get_all'):
                for name in ('Content-Encoding', 'Content-Length'):
                    if len(response.headers.get_all(name, [])) > 1:
                        raise FetchFailure(f'Ambiguous {name}.')
            encoding = response.headers.get('Content-Encoding', 'identity').strip().lower()
            if encoding != 'identity' and not (allow_gzip and encoding == 'gzip'):
                raise FetchFailure('Unsupported compressed response.')
            length = response.headers.get('Content-Length')
            if length is not None:
                if not length.isascii() or not length.isdecimal():
                    raise FetchFailure('Invalid Content-Length.')
                digits = length.lstrip('0') or '0'
                if len(digits) > len(str(MAX_BYTES)) or int(digits) > MAX_BYTES:
                    raise FetchFailure('Response exceeds the 32 MiB limit.')
                length = int(digits)
            payload = response.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES:
                raise FetchFailure('Response exceeds the 32 MiB limit.')
            if length is not None and len(payload) != length:
                raise FetchFailure('Incomplete HTTP response.')
            return _decode_gzip(payload) if encoding == 'gzip' else payload
    except HTTPError as exc:
        exc.close()
        raise FetchFailure(f'HTTP {exc.code}: {exc.reason}') from exc
    except (URLError, OSError, http.client.HTTPException) as exc:
        raise FetchFailure(str(exc)) from exc


def verified_report(payload, expected_id):
    if len(payload) > MAX_BYTES:
        raise FetchFailure('Response exceeds the 32 MiB limit.')
    try:
        actual_id, info = report_info(payload)
        if actual_id != expected_id:
            raise FetchFailure(f'Report ID {actual_id} differs from requested ID {expected_id}.')
        _, matches, ranks = page_rows(payload)
        # Check the values that will be bound directly to SQLite, including
        # UTF-8 encodability of the metadata JSON.
        if any(rank >= 2 ** 63 for _, _, rank, _, _ in ranks):
            raise FetchFailure('Character rank exceeds the SQLite integer range.')
        encode([matches, ranks]).encode('utf-8')
    except (ValueError, TypeError, OverflowError, KeyError, AttributeError, IndexError, RecursionError) as exc:
        raise FetchFailure(f'Invalid or unavailable report: {exc}') from exc
    return info


def read_record(path, expected_id):
    try:
        record = json.loads(read_local(path))
        if (not isinstance(record, dict) or record.get('schema') != CACHE_SCHEMA
                or record.get('replay_id') != expected_id or replay_id(record['url']) != expected_id
                or record.get('status') not in ('page_cached', 'failed')):
            return None
        if record['status'] == 'page_cached' and not re.fullmatch(
                r'[0-9a-f]{64}', record.get('sha256', '')):
            return None
        if record['status'] == 'failed' and not isinstance(record.get('reason'), str):
            return None
        return record
    except (FileNotFoundError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _save_record(path, record):
    save(path, (encode(record) + '\n').encode('utf-8'))
    return record


def write_record(path, expected_id, url, status, **fields):
    return _save_record(path, {'schema': CACHE_SCHEMA, 'replay_id': expected_id, 'url': url,
                               'status': status, 'checked_utc': datetime.now(timezone.utc).isoformat(), **fields})


def _record_failure(path, record, kind, url, **fields):
    """A failed operation must not invalidate an independently verified page."""
    failure = {'schema': CACHE_SCHEMA, 'replay_id': record['replay_id'], 'url': url,
               'status': 'failed', 'checked_utc': datetime.now(timezone.utc).isoformat(), **fields}
    _save_record(path, {**record, kind: failure})
    return failure


def cached_page(cache, record, expected_id):
    path = cache / 'pages' / (record['sha256'] + '.html')
    try:
        payload = read_local(path)
        if digest(payload) != record['sha256']:
            return None
        info = verified_report(payload, expected_id)
    except (FileNotFoundError, ImportFailure, FetchFailure):
        return None
    return path, info


def _recover_pages(cache):
    """Finish interrupted page publications under the exclusive cache lock."""
    for pending in cache.glob('*.pending'):
        if not re.fullmatch(r'[A-Z0-9]{9}', pending.stem):
            continue
        record = read_record(pending, pending.stem)
        if record and record['status'] == 'page_cached' and cached_page(cache, record, pending.stem):
            pending.replace(pending.with_suffix('.json'))
        else:
            # The body was never committed. An older manifest remains authoritative.
            pending.unlink()


def report_result(report, disposition, **details):
    if report.get('needs_review'):
        status = 'needs_review'
    elif report['needs_complete_report']:
        status = 'partial'
    else:
        status = disposition
    return {'replay_id': report['replay_id'], 'status': status, 'disposition': disposition,
            'report': report, **details}


def indexed_result(store, report):
    """Recover metadata from a valid local report page imported by another tool."""
    candidate = store.db.execute(
        'SELECT 1 FROM candidates WHERE replay_id=? AND source_sha256=?',
        (report['replay_id'], report['source_sha256'])).fetchone()
    if candidate or report.get('needs_review'):
        return report_result(report, 'reused')
    try:
        path = Path(report['local_path'])
        verified_report(read_local(path), report['replay_id'])
        page = store.ingest_page(path, report['source_url'])
    except (ValueError, TypeError, OverflowError, sqlite3.DataError, sqlite3.IntegrityError) as exc:
        return {**report_result(report, 'reused'), 'status': 'needs_review', 'reason': str(exc)}
    return report_result(report, 'reused', page=page)


def ingest(store, path, record, state_path, expected_id, disposition):
    try:
        page = store.ingest_page(path, record['url'])
        report = store.ingest_report(path, record['url'])
        if report['replay_id'] != expected_id or not report['can_reuse']:
            raise FetchFailure('Indexed report could not be verified.')
    except (ValueError, TypeError, OverflowError, sqlite3.DataError, sqlite3.IntegrityError) as exc:
        failure = _record_failure(state_path, record, 'import_failure', record['url'],
                                  sha256=record['sha256'], reason=f'Could not import verified page: {exc}')
        return {'replay_id': expected_id, 'status': 'failed', 'failure': failure,
                'report': store.reuse(expected_id)}
    if 'import_failure' in record:
        del record['import_failure']
        _save_record(state_path, record)
    return report_result(report, disposition, page=page)


class _ReadOnlyStore(RankedStore):
    """Download-only mode must not migrate or populate the local index."""

    def __init__(self, db_path):
        self.db = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, timeout=30)
        self.db.row_factory = sqlite3.Row


@contextmanager
def index_lock(folder):
    """Wait for ranked_tracks before a short database operation. Never cover HTTP."""
    with (folder / 'refresh.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def open_store(folder, download_only=False):
    db = folder / DB_NAME
    if download_only:
        return _ReadOnlyStore(db)
    # RankedStore may revalidate and migrate old report metadata on open.
    with index_lock(folder):
        return RankedStore(db)


def _cache_result(record, complete, disposition):
    return {'replay_id': record['replay_id'], 'status': 'page_cached' if complete else 'partial',
            'disposition': disposition, 'cache': record}


def _prepare(store, cache, expected_id, retry_failed, download_only):
    """Resolve local evidence first. Return an immediate result or a network job."""
    with nullcontext() if download_only else index_lock(cache.parent):
        return _check_cache(store, cache, expected_id, retry_failed, download_only)


def _check_cache(store, cache, expected_id, retry_failed, download_only):
    existing = store.reuse(expected_id)

    def reused():
        return report_result(existing, 'reused') if download_only else indexed_result(store, existing)

    if existing.get('needs_review'):
        return reused(), None

    state_path = cache / (expected_id + '.json')
    record = read_record(state_path, expected_id)
    if existing['can_reuse'] and not existing['needs_complete_report']:
        current = reused()
        # A separate importer may have indexed a different full report while
        # this page was awaiting offline consumption. Let the store compare tracks.
        if (not download_only and record and record['status'] == 'page_cached'
                and record['sha256'] != existing['source_sha256']):
            cached = cached_page(cache, record, expected_id)
            if cached and cached[1]['source_complete']:
                return ingest(store, cached[0], record, state_path, expected_id, 'restored_cache'), None
        return current, None

    keep_partial = None
    if record and record['status'] == 'page_cached':
        cached = cached_page(cache, record, expected_id)
        if cached and not cached[1]['source_complete']:
            # Keep this manifest even if the partial report is already indexed.
            keep_partial = record
        if cached and (not existing['can_reuse'] or cached[1]['source_complete']):
            if download_only:
                complete = cached[1]['source_complete']
                if complete or not retry_failed:
                    return _cache_result(record, complete, 'reused_cache'), None
            else:
                result = ingest(store, cached[0], record, state_path, expected_id, 'restored_cache')
                if result['status'] != 'partial' or not retry_failed:
                    return result, None
                existing = result['report']
    elif record and not retry_failed:
        if existing['can_reuse']:
            return {**reused(), 'failure': record}, None
        return {'replay_id': expected_id, 'status': 'cached_failure', 'failure': record}, None
    if existing['can_reuse'] and not retry_failed:
        return reused(), None
    return None, (existing, keep_partial)


def _download(cache, url, expected_id, job, downloader, stop):
    """Only bounded worker threads hold response bodies. Never share a SQLite handle."""
    if stop.is_set():
        return {'replay_id': expected_id, 'status': 'deferred', 'reason': 'HTTP 429: batch stopped'}
    existing, keep_partial = job
    state_path = cache / (expected_id + '.json')
    payload = None
    try:
        payload = downloader(url)
        info = verified_report(payload, expected_id)
    except (FetchFailure, OSError, http.client.HTTPException) as exc:
        limited = (isinstance(exc, HTTPError) and exc.code == 429
                   or isinstance(exc, FetchFailure) and re.match(r'HTTP 429\b', str(exc)))
        if limited:
            stop.set()
        if isinstance(exc, HTTPError):
            exc.close()
        fields = {'reason': str(exc)}
        if payload is not None:
            fields['sha256'] = digest(payload)
        if keep_partial:
            failure = _record_failure(state_path, keep_partial, 'upgrade_failure', url, **fields)
        else:
            failure = write_record(state_path, expected_id, url, 'failed', **fields)
        return {'replay_id': expected_id, 'status': 'failed', 'failure': failure,
                'report': existing}

    sha = digest(payload)
    # Keep the previous manifest usable until its replacement body is durable.
    pending = state_path.with_suffix('.pending')
    record = write_record(pending, expected_id, url, 'page_cached', sha256=sha)
    save(cache / 'pages' / (sha + '.html'), payload)
    pending.replace(state_path)
    return _cache_result(record, info['source_complete'], 'downloaded')


def _consume(store, cache, result):
    if 'cache' not in result:
        return result
    record = result['cache']
    expected_id = record['replay_id']
    path = cache / 'pages' / (record['sha256'] + '.html')
    if digest(read_local(path)) != record['sha256']:
        raise FetchFailure(f'Cached page changed before import: {expected_id}')
    with index_lock(cache.parent):
        return ingest(store, path, record, cache / (expected_id + '.json'), expected_id, 'imported')


def fetch_one(store, cache, url, expected_id, retry_failed, downloader):
    """Compatibility entry point for a caller already holding the cache lock."""
    result, job = _prepare(store, cache, expected_id, retry_failed, False)
    if result is not None:
        return result
    return _consume(store, cache, _download(cache, url, expected_id, job, downloader, Event()))


def _batch(store, cache, requested, retry_failed, downloader, workers, download_only, offline):
    results = {}
    stop = Event()

    def stop_on_error(future):
        if future.exception() is not None:
            stop.set()

    # Only this thread touches store. Completed jobs hold compact cache metadata,
    # so workers can keep writing pages while the consumer parses earlier ones.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            pending = []
            for expected_id, url in requested.items():
                result, job = _prepare(store, cache, expected_id, retry_failed, download_only)
                if result is not None:
                    results[expected_id] = result
                elif offline:
                    results[expected_id] = {'replay_id': expected_id, 'status': 'cache_miss'}
                else:
                    future = pool.submit(_download, cache, url, expected_id, job, downloader, stop)
                    future.add_done_callback(stop_on_error)
                    pending.append(future)
            for future in as_completed(pending):
                result = future.result()
                results[result['replay_id']] = result if download_only else _consume(store, cache, result)
        except BaseException:
            # Finish any active atomic writes before releasing the process lock.
            stop.set()
            raise
    return [results[key] for key in requested]


def fetch_replays(root, urls=(), *, retry_failed=False, downloader=download_page,
                  workers=DEFAULT_WORKERS, download_only=False, offline=False):
    """Fetch by unique ID, optionally separating durable collection and offline import."""
    if type(workers) is not int or not 1 <= workers <= MAX_WORKERS:
        raise FetchFailure(f'Expected 1 to {MAX_WORKERS} workers.')
    if offline and (retry_failed or download_only):
        raise FetchFailure('Offline import cannot download or retry requests.')
    requested = {}
    for url in urls:
        requested.setdefault(replay_id(url), url)
    root = Path(root).resolve()
    db = root / DB_NAME
    if not db.is_file():
        raise FetchFailure(f'Ranked database does not exist: {db}')
    cache = root / 'fetch-cache'
    cache.mkdir(exist_ok=True)
    (cache / 'pages').mkdir(exist_ok=True)
    with (cache / 'fetch.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _recover_pages(cache)
        if offline and not requested:
            for path in sorted(cache.glob('*.json')):
                if not re.fullmatch(r'[A-Z0-9]{9}', path.stem):
                    continue
                record = read_record(path, path.stem)
                if record is None or record['status'] == 'page_cached':
                    requested[path.stem] = None
        with open_store(root, download_only) as store:
            return _batch(store, cache, requested, retry_failed, downloader, workers, download_only, offline)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Directory containing ranked.sqlite3')
    parser.add_argument('urls', metavar='URL', nargs='*',
                        help='Exact public replay links; repeated IDs are fetched once')
    parser.add_argument('--workers', type=int, default=DEFAULT_WORKERS, choices=range(1, MAX_WORKERS + 1),
                        help='Concurrent public requests (default: %(default)s)')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--download-only', action='store_true', help='Save validated pages without importing')
    mode.add_argument('--offline', action='store_true',
                      help='Import without network access; omit URLs to scan all cached pages')
    parser.add_argument('--retry-failed', action='store_true',
                        help='Recheck IDs with cached failures or incomplete reports')
    parser.add_argument('--gzip', action='store_true', help='Negotiate gzip transport for public requests')
    args = parser.parse_intermixed_args()
    if not args.urls and not args.offline:
        parser.error('Supply at least one URL or use --offline.')
    try:
        results = fetch_replays(args.root, args.urls, retry_failed=args.retry_failed, workers=args.workers,
                                download_only=args.download_only, offline=args.offline,
                                downloader=download_page_gzip if args.gzip else download_page)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
    return 1 if any(result['status'] in ('failed', 'cached_failure', 'partial', 'needs_review',
                                        'cache_miss', 'deferred') for result in results) else 0


if __name__ == '__main__':
    raise SystemExit(main())
