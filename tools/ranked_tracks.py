"""Materialize qualified source-clock observations once, shared by both characters."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import sys
import time
import zlib
from urllib.parse import urlsplit

from .archive_io import digest, encode, save
from . import import_sfstats
from .ranked_store import RankedStore, read_local

MAX_SHA_WORKERS = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS ranked_tracks(
 replay_id TEXT PRIMARY KEY REFERENCES reports(replay_id),
 source_sha TEXT NOT NULL REFERENCES sources(sha256),
 parser_sha TEXT NOT NULL, payload_sha TEXT NOT NULL, observations_zlib BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS ranked_refs(
 character TEXT, replay_id TEXT REFERENCES ranked_tracks(replay_id) ON DELETE CASCADE,
 player_sides_json TEXT NOT NULL, PRIMARY KEY(character,replay_id)
);
"""


@contextmanager
def _timed(timings, stage):
    if timings is None:
        yield
        return
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[stage] = time.perf_counter() - start


def _validate_workers(workers):
    if type(workers) is not int or not 1 <= workers <= MAX_SHA_WORKERS:
        raise ValueError(f'Expected 1 to {MAX_SHA_WORKERS} SHA workers.')


def _check_source(source):
    sha, path = source
    try:
        return sha, digest(read_local(Path(path))) == sha
    except (OSError, ValueError):
        return sha, False


def _verify_sources(db, workers):
    # Collect exactly the source paths used by progress within its write
    # transaction. Only the main thread uses SQLite; workers retain no payloads.
    sources = {sha: (path, url, received) for sha, path, url, received in db.execute('''
        SELECT sha256,path,url,received_utc FROM sources
        WHERE sha256 IN (SELECT source_sha256 FROM metadata UNION SELECT source_sha256 FROM reports)
           OR (COALESCE(url, '') <> '' AND sha256 IN (SELECT source_sha256 FROM rankings WHERE rank<=50))
        ORDER BY rowid''')}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        validity = dict(pool.map(_check_source, ((sha, source[0]) for sha, source in sources.items())))
    return sources, validity


class _VerifiedProgressStore(RankedStore):
    """Single progress pass borrowing the transaction and its verified SHA results."""

    def __init__(self, db, validity):
        self.db = db
        self.validity = validity

    def _source_valid(self, sha):
        return self.validity.get(sha, False)


def materialize(store, characters, *, sha_workers=1, timings=None):
    """Refresh all purchased characters together. Remove only obsolete derived rows."""
    _validate_workers(sha_workers)
    db = store.db
    if not characters or db.in_transaction:
        raise ValueError('Expected full roster and idle database')
    with db:
        with _timed(timings, 'materialize_setup_seconds'):
            parser_sha = digest(Path(import_sfstats.__file__).read_bytes())
            db.executescript(SCHEMA)
            db.execute('BEGIN IMMEDIATE')
        with _timed(timings, 'progress_verify_seconds'):
            sources = None
            if sha_workers == 1:
                result = store.progress(characters)
            else:
                sources, validity = _verify_sources(db, sha_workers)
                result = _VerifiedProgressStore(db, validity).progress(characters)
        with _timed(timings, 'track_update_seconds'):
            refs = result['qualified_character_references']
            desired = {ref['replay_id']: ref['report_source_sha256'] for ref in refs}
            db.execute('DELETE FROM ranked_refs')
            for rid, in db.execute('SELECT replay_id FROM ranked_tracks').fetchall():
                if rid not in desired:
                    db.execute('DELETE FROM ranked_tracks WHERE replay_id=?', (rid,))
            for rid, sha in desired.items():
                source = (sources[sha] if sources is not None else db.execute(
                    'SELECT path,url,received_utc FROM sources WHERE sha256=?', (sha,)).fetchone())
                url = urlsplit(source[1])._replace(query='', fragment='').geturl() if source[1] else None
                version = digest(encode([parser_sha, url, source[2]]).encode())
                cached = db.execute('''SELECT observations_zlib,payload_sha FROM ranked_tracks
                    WHERE replay_id=? AND source_sha=? AND parser_sha=?''', (rid, sha, version)).fetchone()
                if cached and digest(cached[0]) == cached[1]:
                    continue
                raw = read_local(Path(source[0]))
                if digest(raw) != sha:
                    raise ValueError('Source changed during export')
                doc = import_sfstats.import_bytes(raw, source_url=url, received_utc=source[2])
                if doc['identity']['replay_id'] != rid:
                    raise ValueError('Replay mismatch')
                payload = zlib.compress(encode(doc).encode())
                db.execute('INSERT OR REPLACE INTO ranked_tracks VALUES (?,?,?,?,?)',
                           (rid, sha, version, digest(payload), payload))
            # Preserve both participants in the track and the evidence report.
            # Only the allocated account contributes a ranked training example.
            for ref in refs:
                uid = ref['assigned_fighter_id']
                sides = {uid: ref['participant_source_sides'][uid]}
                db.execute('INSERT INTO ranked_refs VALUES (?,?,?)',
                           (ref['character'], ref['replay_id'], encode(sides)))
            result['unique_stored_tracks'] = len(desired)
        with _timed(timings, 'track_commit_seconds'):
            db.commit()
    return result


def refresh(root, *, sha_workers=1, timings=None):
    """Refresh shared tracks and both control views in a single offline operation."""
    from .ranked_controls import materialize as index_controls

    _validate_workers(sha_workers)
    roster = json.loads((root / 'derived/roster.json').read_bytes())['characters']
    names = [v['name'] for k, v in roster.items() if k != 'common']
    folder = root / 'ranked'
    database = folder / 'ranked.sqlite3'
    if not database.is_file():
        raise ValueError('Missing ranked database')
    evidence = []
    for file in ('control-evidence.json', 'normal-control-evidence.json'):
        path = root / 'derived' / file
        if path.is_file():
            rows = json.loads(path.read_bytes())
            if not isinstance(rows, list):
                raise ValueError('Expected an evidence list')
            evidence.extend(rows)
    with (folder / 'refresh.lock').open('a+b') as lock:
        with _timed(timings, 'lock_wait_seconds'):
            fcntl.flock(lock, fcntl.LOCK_EX)
        with _timed(timings, 'store_open_seconds'):
            store = RankedStore(database)
        with store:
            result = materialize(store, names, sha_workers=sha_workers, timings=timings)
        with _timed(timings, 'controls_seconds'):
            result['controls'] = index_controls(database, folder / 'controls.sqlite3',
                                                condition_evidence=evidence, characters=names)
        with _timed(timings, 'publish_seconds'):
            if result['controls']['unique_tracks'] != result['unique_stored_tracks']:
                raise ValueError('Shared replay count changed during refresh')
            save(folder / 'progress.json', json.dumps(result, ensure_ascii=False, indent=2).encode())
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Build archive with derived/roster.json and ranked/')
    parser.add_argument('--sha-workers', type=int, choices=range(1, MAX_SHA_WORKERS + 1), default=1,
                        help='Concurrent read-only source hash checks (default: 1)')
    parser.add_argument('--timings', action='store_true', help='Report stage durations in seconds on stderr')
    args = parser.parse_args()
    timings = {} if args.timings else None
    try:
        result = refresh(args.root.resolve(), sha_workers=args.sha_workers, timings=timings)
    finally:
        if timings is not None:
            print(json.dumps(timings), file=sys.stderr)
    print(result['unique_replays_by_status'])
    print(result['controls']['classifications'])


if __name__ == '__main__':
    main()
