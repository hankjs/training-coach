"""Verify saved SFStats world Master leaderboards and index explicit top-50 rows.

No networking. Stored-site fallback results are retained in the preview for
review, since their coverage can differ substantially from the live ladder.
"""

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qsl, urlsplit

from .import_sfstats import ImportFailure, dictionaries
from .ranked_fetch import DB_NAME, index_lock
from .ranked_inventory import integer, page_values, read_local, source_id
from .ranked_profiles import profile_id
from .ranked_store import RankedStore, SFSTATS_CHARACTERS, normalized_name


SLUGS = {'ehonda': 'honda', 'akuma': 'gouki', 'mbison': 'vega'}
PAGE_SIZE = 20
DOWNLOAD_SECONDS = 30
BASIS = 'sfstats-world-master-leaderboard'
DEFAULT_FIELDS = {'mode', 'page', 'totalPages', 'totalCount', 'characterFilter', 'character',
                  'seasonType', 'fighters', 'fetchedAt', 'stale'}


class Canonical(HTMLParser):
    def __init__(self, payload):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.feed(payload.decode('utf-8-sig'))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'link' and 'canonical' in attrs.get('rel', '').lower().split():
            self.urls.append(attrs.get('href'))


@dataclass
class Page:
    receipt: Path
    source_path: Path
    sha: str
    url: str
    character: str
    page: int
    observed_at: str
    receipt_sha: str
    download_started: str
    download_completed: str
    total_count: int
    source_kind: str
    rows: list
    payload: bytes = field(repr=False, compare=False)

    def summary(self):
        return {'file': self.receipt.name, 'source_sha256': self.sha, 'url': self.url,
                'character': self.character, 'page': self.page, 'observed_at': self.observed_at,
                'receipt_sha256': self.receipt_sha, 'download_started': self.download_started,
                'download_completed': self.download_completed,
                'total_count': self.total_count, 'source_kind': self.source_kind,
                'top50': [row for row in self.rows if row['rank'] <= 50]}


def timestamp(value):
    if not isinstance(value, str):
        raise ImportFailure('Missing source timestamp.')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            raise ImportFailure('Source timestamp must specify a timezone.')
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ImportFailure('Invalid source timestamp.') from exc


def stable_file(path):
    if path.is_symlink() or not path.is_file():
        raise ImportFailure('Missing original regular file.')
    before = path.stat()
    payload = read_local(path)
    after = path.stat()
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    if any(getattr(before, key) != getattr(after, key) for key in fields):
        raise ImportFailure('Source changed during verification.')
    return payload, after.st_mtime


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ImportFailure('Ambiguous download receipt fields.')
    return fields


def page_url(url):
    if not isinstance(url, str):
        raise ImportFailure('Missing public leaderboard URL.')
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'sfstats.app' or parsed.path != '/leaderboard'
            or parsed.fragment):
        raise ImportFailure('Expected the exact public SFStats leaderboard route.')
    query = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
    params = dict(query)
    if len(params) != len(query) or not set(params) <= {'character', 'page'}:
        raise ImportFailure('Ambiguous or filtered leaderboard URL.')
    slug = params.get('character')
    page = params.get('page', '1')
    if not re.fullmatch(r'[1-9][0-9]*', page) or len(page) > 6:
        raise ImportFailure('Invalid leaderboard page number.')
    return slug, int(page)


def purchased_characters(root):
    roster = json.loads(read_local(Path(root) / 'derived' / 'roster.json'))['characters']
    names = {normalized_name(row['name']) for cid, row in roster.items() if cid != 'common'}
    if not names or not names <= set(SFSTATS_CHARACTERS.values()):
        raise ImportFailure('Missing or unrecognized purchased roster.')
    return {SLUGS.get(name, name): name for name in names}


def scoped_board(payload):
    props = [row for row in dictionaries(page_values(payload)) if
             {'initialQuery', 'initialDemand', 'initialData'} <= row.keys()]
    if len(props) != 1:
        raise ImportFailure('Missing or ambiguous leaderboard data scope.')
    query, demand, board = (props[0][key] for key in ('initialQuery', 'initialDemand', 'initialData'))
    if not all(isinstance(value, dict) for value in (query, demand, board)):
        raise ImportFailure('Invalid leaderboard data scope.')
    return query, demand, board


def rank_rows(board, character, slug, cid, page, *, direct, observed):
    count, total_pages = integer(board.get('totalCount'), 1), integer(board.get('totalPages'), 1)
    fighters = board.get('fighters')
    offset = (page - 1) * PAGE_SIZE
    if (not count or total_pages != (count + PAGE_SIZE - 1) // PAGE_SIZE or page > total_pages
            or not isinstance(fighters, list) or len(fighters) != min(PAGE_SIZE, count - offset)):
        raise ImportFailure('Invalid leaderboard pagination or incomplete page.')
    rows = []
    accounts = set()
    previous_rank, previous_mr = None, None
    for position, fighter in enumerate(fighters, offset + 1):
        if not isinstance(fighter, dict):
            raise ImportFailure('Invalid fighter row.')
        uid, href = fighter.get('shortId'), fighter.get('profileHref')
        rank, mr = integer(fighter.get('rank'), 1), integer(fighter.get('mr'), 1)
        if (not isinstance(uid, str) or not re.fullmatch(r'[0-9]{10}', uid)
                or profile_id(href) != uid or uid in accounts
                or integer(fighter.get('characterId'), 1) != cid
                or normalized_name(fighter.get('character')) != character
                or fighter.get('characterTool') != slug
                or not isinstance(fighter.get('name'), str) or not fighter['name'].strip()):
            raise ImportFailure('Missing, duplicate or conflicting fighter identity.')
        if direct and (type(fighter.get('lp')) is not int or fighter['lp'] != 0
                       or timestamp(fighter.get('lastPlayAt')) > observed):
            raise ImportFailure('Missing or inconsistent default world ladder row evidence.')
        if (not rank or rank > position or not mr or (previous_rank is not None and
                (rank < previous_rank or (rank != previous_rank and rank != position)))
                or previous_mr is not None and (mr > previous_mr
                    or (rank == previous_rank and mr != previous_mr)
                    or (direct and mr == previous_mr and rank != previous_rank))):
            raise ImportFailure('Invalid explicit rank or leaderboard row order.')
        accounts.add(uid)
        previous_rank, previous_mr = rank, mr
        rows.append({'rank': rank, 'fighter_id': uid, 'name': fighter['name'],
                     'profile_href': href, 'mr': mr})
    return count, rows


def verify_page(receipt, roster):
    receipt = Path(receipt)
    path = receipt.with_suffix('.html')
    manifest_bytes, manifest_time = stable_file(receipt)
    manifest = json.loads(manifest_bytes, object_pairs_hook=unique_fields)
    if (not isinstance(manifest, dict) or type(manifest.get('status')) is not int
            or manifest['status'] != 200 or not isinstance(manifest.get('sha'), str)
            or not re.fullmatch(r'[0-9a-f]{64}', manifest['sha'])):
        raise ImportFailure('Invalid successful download receipt.')
    start = timestamp(manifest.get('utc')).timestamp()
    payload, file_time = stable_file(path)
    if not start <= file_time <= manifest_time <= start + DOWNLOAD_SECONDS:
        raise ImportFailure('Download receipt and original completion times disagree.')
    if manifest_time > datetime.now(timezone.utc).timestamp():
        raise ImportFailure('Download receipt is dated in the future.')
    sha = source_id(payload)
    if sha != manifest['sha']:
        raise ImportFailure('Original leaderboard SHA does not match its receipt.')
    url = manifest.get('url')
    slug, page = page_url(url)
    if Canonical(payload).urls != [url]:
        raise ImportFailure('Missing or conflicting exact canonical leaderboard URL.')
    if slug is None:
        if receipt.stem != 'index' or page != 1:
            raise ImportFailure('Unfiltered all-character index cannot establish a character rank.')
        return None
    character = roster.get(slug)
    if character is None:
        raise ImportFailure('Leaderboard character does not belong to the purchased roster.')
    if receipt.stem not in (f'{slug}-{page}', f'{character}-{page}'):
        raise ImportFailure('Receipt filename conflicts with leaderboard character or page.')
    cid = next(key for key, name in SFSTATS_CHARACTERS.items() if name == character)
    query, demand, board = scoped_board(payload)
    if (set(query) != {'page', 'characterId', 'country'} or query['country'] is not None
            or integer(query['page'], 1) != page or integer(query['characterId'], 1) != cid
            or board.get('mode') != 'master' or integer(board.get('page'), 1) != page
            or board.get('character') != slug or integer(board.get('characterFilter'), 1) != 4
            or 'seasonType' not in board or board['seasonType'] is not None):
        raise ImportFailure('Leaderboard scope differs from the unfiltered world Master character ranking.')
    if not DEFAULT_FIELDS <= board.keys() or not board.keys() <= DEFAULT_FIELDS | {'source', 'movedSince'}:
        raise ImportFailure('Unsupported or filtered world leaderboard data fields.')
    if (board.get('stale') is not False or demand.get('freshness') != 'fresh'
            or demand.get('availability') != 'available' or demand.get('hasSavedData') is not True
            or demand.get('state') != 'idle'):
        raise ImportFailure('Leaderboard is outdated, unavailable or has no saved fresh data.')
    observed = timestamp(board.get('fetchedAt'))
    if (observed != timestamp(demand.get('fetchedAt')) or observed.timestamp() > file_time):
        raise ImportFailure('Source snapshot time conflicts with its demand or completion time.')
    kind = board.get('source', 'default')
    if 'source' not in board:
        kind = 'unverified-moved-window' if 'movedSince' in board else 'default'
    elif kind == 'default':
        # Only the observed default shape (absent source) establishes coverage.
        kind = 'explicit-default-unverified'
    if not isinstance(kind, str) or not kind:
        raise ImportFailure('Unknown leaderboard source type.')
    count, rows = rank_rows(board, character, slug, cid, page, direct=kind == 'default', observed=observed)
    return Page(receipt, path, sha, url, character, page, observed.isoformat(), source_id(manifest_bytes),
                datetime.fromtimestamp(start, timezone.utc).isoformat(),
                datetime.fromtimestamp(file_time, timezone.utc).isoformat(), count, kind, rows, payload)


def ingest_page(store, page, roster):
    """Publish explicit source-backed ranks under the caller's index lock."""
    if page.source_kind != 'default':
        raise ImportFailure('Leaderboard coverage is pending review.')
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        refreshed = verify_page(page.receipt, roster)
        if refreshed != page:
            raise ImportFailure('Leaderboard changed after preview verification.')
        page = refreshed
        prior = store.db.execute('SELECT url FROM sources WHERE sha256=?', (page.sha,)).fetchone()
        if prior and prior['url'] not in (None, page.url):
            raise ImportFailure('Previously indexed source URL conflicts with canonical leaderboard URL.')
        sha = store._source(page.source_path, page.payload, page.url)
        if sha != page.sha:
            raise ImportFailure('Source changed before rank index publication.')
        rows = [(row['fighter_id'], page.character, row['rank'], page.observed_at, BASIS)
                for row in page.rows if row['rank'] <= 50]
        before = store.db.total_changes
        store._ranks(sha, rows)
        return store.db.total_changes - before


def inspect(root, *, ingest=False):
    root = Path(root).resolve()
    folder = root / 'ranked' / 'public-leaderboards'
    roster = purchased_characters(root)
    if not folder.is_dir():
        raise ImportFailure('Missing public leaderboard archive.')
    result = {'ingest': ingest, 'approved': [], 'pending_coverage': [], 'failed': [],
              'duplicate': [], 'index_only': [], 'rank_rows_inserted': 0,
              'rank_scope': 'Explicit snapshot membership; rank at match time unverified.'}
    approved = []
    seen = set()
    for receipt in sorted(folder.glob('*.json')):
        try:
            page = verify_page(receipt, roster)
            if page is None:
                result['index_only'].append(receipt.name)
                continue
            if page.sha in seen:
                result['duplicate'].append(page.summary())
                continue
            seen.add(page.sha)
            if page.source_kind != 'default':
                result['pending_coverage'].append(page.summary())
                continue
            approved.append(page)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
            result['failed'].append({'file': receipt.name, 'reason': str(exc)})
    for path in sorted(folder.glob('*.html')):
        if not path.with_suffix('.json').is_file():
            result['failed'].append({'file': path.name, 'reason': 'Missing download receipt.'})

    snapshots = defaultdict(list)
    for page in approved:
        snapshots[(page.character, page.observed_at)].append(page)
    verified = []
    for pages in snapshots.values():
        if not consistent_snapshot(pages):
            result['failed'].extend({'file': page.receipt.name, 'reason': 'Conflicting same-time leaderboard snapshots.'}
                                    for page in pages)
        else:
            by_number = {}
            for page in sorted(pages, key=lambda item: item.page):
                first = page.rows[0]
                previous = by_number.get(page.page - 1)
                if first['rank'] < (page.page - 1) * PAGE_SIZE + 1 and (previous is None or
                        (previous.rows[-1]['rank'], previous.rows[-1]['mr']) != (first['rank'], first['mr'])):
                    result['pending_coverage'].append({**page.summary(),
                        'reason': 'Page starts with an unverified tie across the preceding page.'})
                else:
                    verified.append(page)
                    by_number[page.page] = page
    if ingest:
        database = root / 'ranked' / DB_NAME
        if not database.is_file():
            raise ImportFailure('Missing ranked database.')
        with index_lock(database.parent), RankedStore(database) as store:
            published = set()
            for page in verified:
                if (page.rows[0]['rank'] < (page.page - 1) * PAGE_SIZE + 1
                        and (page.character, page.observed_at, page.page - 1) not in published):
                    result['pending_coverage'].append({**page.summary(),
                        'reason': 'Preceding tied page was not successfully revalidated for ingestion.'})
                    continue
                try:
                    result['rank_rows_inserted'] += ingest_page(store, page, roster)
                    result['approved'].append(page.summary())
                    published.add((page.character, page.observed_at, page.page))
                except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError,
                        RecursionError, sqlite3.Error) as exc:
                    result['failed'].append({'file': page.receipt.name, 'reason': str(exc)})
    else:
        result['approved'] = [page.summary() for page in verified]
    return result


def consistent_snapshot(pages):
    by_number = {}
    for page in pages:
        if page.total_count != pages[0].total_count:
            return False
        if page.page in by_number and page.rows != by_number[page.page].rows:
            return False
        by_number[page.page] = page
    accounts = set()
    previous = None
    previous_number = None
    for page in sorted(by_number.values(), key=lambda item: item.page):
        current = {row['fighter_id'] for row in page.rows}
        if accounts & current:
            return False
        accounts.update(current)
        first = page.rows[0]
        if previous:
            if first['rank'] < previous['rank'] or first['mr'] > previous['mr']:
                return False
            if previous_number + 1 == page.page and ((first['rank'] == previous['rank']) !=
                                                     (first['mr'] == previous['mr'])):
                return False
        previous = page.rows[-1]
        previous_number = page.page
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Build archive root containing derived/roster.json and ranked/')
    parser.add_argument('--ingest', action='store_true', help='Index only verified world-ladder sources')
    args = parser.parse_args()
    try:
        result = inspect(args.root, ingest=args.ingest)
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return int(bool(result['failed']))


if __name__ == '__main__':
    raise SystemExit(main())
