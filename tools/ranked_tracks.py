"""Materialize qualified source-clock observations once, shared by both characters."""
import argparse
import fcntl
import json
from pathlib import Path
import zlib
from urllib.parse import urlsplit

from .archive_io import digest, encode, save
from . import import_sfstats
from .ranked_store import RankedStore, read_local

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


def materialize(store, characters):
    """Refresh all purchased characters together. Remove only obsolete derived rows."""
    db = store.db
    if not characters or db.in_transaction:
        raise ValueError('Expected full roster and idle database')
    parser_sha = digest(Path(import_sfstats.__file__).read_bytes())
    db.executescript(SCHEMA)
    with db:
        db.execute('BEGIN IMMEDIATE')
        result = store.progress(characters)
        refs = result['qualified_character_references']
        desired = {ref['replay_id']: ref['report_source_sha256'] for ref in refs}
        db.execute('DELETE FROM ranked_refs')
        for rid, in db.execute('SELECT replay_id FROM ranked_tracks').fetchall():
            if rid not in desired:
                db.execute('DELETE FROM ranked_tracks WHERE replay_id=?', (rid,))
        for rid, sha in desired.items():
            source = db.execute('SELECT path,url,received_utc FROM sources WHERE sha256=?', (sha,)).fetchone()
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
        db.executemany('INSERT INTO ranked_refs VALUES (?,?,?)',
                       [(r['character'], r['replay_id'], encode(r['participant_source_sides'])) for r in refs])
        result['unique_stored_tracks'] = len(desired)
    return result


def refresh(root):
    """Refresh shared tracks and both control views in a single offline operation."""
    from .ranked_controls import materialize as index_controls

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
        fcntl.flock(lock, fcntl.LOCK_EX)
        with RankedStore(database) as store:
            result = materialize(store, names)
        result['controls'] = index_controls(database, folder / 'controls.sqlite3',
                                            condition_evidence=evidence, characters=names)
        if result['controls']['unique_tracks'] != result['unique_stored_tracks']:
            raise ValueError('Shared replay count changed during refresh')
        save(folder / 'progress.json', json.dumps(result, ensure_ascii=False, indent=2).encode())
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Build archive with derived/roster.json and ranked/')
    result = refresh(parser.parse_args().root.resolve())
    print(result['unique_replays_by_status'])
    print(result['controls']['classifications'])


if __name__ == '__main__':
    main()
