"""Cache public SFStats replay pages and index their validated offline reports."""

import argparse
from datetime import datetime, timezone
import fcntl
import http.client
import json
from pathlib import Path
import re
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .archive_io import digest, encode, save
from .import_sfstats import MAX_BYTES, ImportFailure
from .ranked_inventory import read_local
from .ranked_store import RankedStore, page_rows, report_info


DB_NAME = 'ranked.sqlite3'
CACHE_SCHEMA = 1
REPLAY_URL = re.compile(
    r'https://sfstats\.app/replays/((?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})+)-([A-Z0-9]{9})'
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
    replay_id(url)
    request = Request(url, method='GET', headers={
        'Accept': 'text/html',
        'Accept-Encoding': 'identity',
        'User-Agent': 'training-coach-ranked-fetch/1.0',
    })
    opener = build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=30) as response:
            if response.status != 200 or response.geturl() != url:
                raise FetchFailure('Expected HTTP 200 at the exact requested URL.')
            if response.headers.get('Content-Encoding', 'identity').lower() != 'identity':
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
            return payload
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


def write_record(path, expected_id, url, status, **fields):
    record = {'schema': CACHE_SCHEMA, 'replay_id': expected_id, 'url': url,
              'status': status, 'checked_utc': datetime.now(timezone.utc).isoformat(), **fields}
    save(path, (encode(record) + '\n').encode('utf-8'))
    return record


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
        failure = write_record(state_path, expected_id, record['url'], 'failed',
                               sha256=record['sha256'], reason=f'Invalid page or report metadata: {exc}')
        return {'replay_id': expected_id, 'status': 'failed', 'failure': failure,
                'report': store.reuse(expected_id)}
    return report_result(report, disposition, page=page)


def fetch_one(store, cache, url, expected_id, retry_failed, downloader):
    existing = store.reuse(expected_id)
    if existing.get('needs_review'):
        return report_result(existing, 'reused')
    if existing['can_reuse'] and not existing['needs_complete_report']:
        return indexed_result(store, existing)

    state_path = cache / (expected_id + '.json')
    record = read_record(state_path, expected_id)
    if record and record['status'] == 'page_cached':
        cached = cached_page(cache, record, expected_id)
        if cached and (not existing['can_reuse'] or cached[1]['source_complete']):
            result = ingest(store, cached[0], record, state_path, expected_id, 'restored_cache')
            if result['status'] not in ('partial', 'failed') or not retry_failed:
                return result
            existing = result['report']
    elif record and not retry_failed:
        if existing['can_reuse']:
            return {**indexed_result(store, existing), 'failure': record}
        return {'replay_id': expected_id, 'status': 'cached_failure', 'failure': record}
    if existing['can_reuse'] and not retry_failed:
        return indexed_result(store, existing)

    payload = None
    try:
        payload = downloader(url)
        verified_report(payload, expected_id)
    except (FetchFailure, OSError, http.client.HTTPException) as exc:
        fields = {'reason': str(exc)}
        if payload is not None:
            fields['sha256'] = digest(payload)
        failure = write_record(state_path, expected_id, url, 'failed', **fields)
        return {'replay_id': expected_id, 'status': 'failed', 'failure': failure,
                'report': existing}

    sha = digest(payload)
    path = cache / 'pages' / (sha + '.html')
    # The hash-addressed path can be repaired atomically if the old copy was damaged.
    save(path, payload)
    record = write_record(state_path, expected_id, url, 'page_cached', sha256=sha)
    return ingest(store, path, record, state_path, expected_id, 'imported')


def fetch_replays(root, urls, *, retry_failed=False, downloader=download_page):
    """Deduplicate by replay ID and serialize cache, source verification and import."""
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
    # The cache directory and lock are shared by every process using this root.
    with (cache / 'fetch.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with RankedStore(db) as store:
            return [fetch_one(store, cache, url, expected_id, retry_failed, downloader)
                    for expected_id, url in requested.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Directory containing ranked.sqlite3')
    parser.add_argument('urls', metavar='URL', nargs='+',
                        help='Exact public replay links; repeated IDs are fetched once')
    parser.add_argument('--retry-failed', action='store_true',
                        help='Recheck IDs with cached failures or incomplete reports')
    args = parser.parse_args()
    try:
        results = fetch_replays(args.root, args.urls, retry_failed=args.retry_failed)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
    return 1 if any(result['status'] in ('failed', 'cached_failure', 'partial', 'needs_review')
                    for result in results) else 0


if __name__ == '__main__':
    raise SystemExit(main())
