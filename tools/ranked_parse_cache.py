"""Disposable persisted parsing facts for locally indexed ranked replay sources."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile

from . import import_sfstats, ranked_inventory, ranked_queue, ranked_store
from .archive_io import digest, encode
from .ranked_fetch import DB_NAME
from .ranked_queue import ParsedSource


FILENAME = 'parsed-sources.json'
SCHEMA = 1
MAX_BYTES = 64 * 1024 * 1024
SHA = re.compile(r'[0-9a-f]{64}')
MATCH_FIELDS = {'battle_type_id', 'played_at', 'players', 'side_order_verified',
                'round_count', 'site_available'}
GAME_FIELDS = {'replayId', 'aCharacterId', 'bCharacterId', 'href', 'availability', 'queued'}


def version():
    # Include the source parsers and HTML/JSON runtime version; format changes
    # to this module must also invalidate the stored representation.
    modules = (ranked_queue, ranked_store, ranked_inventory, import_sfstats)
    fingerprints = [(module.__name__, digest(Path(module.__file__).read_bytes())) for module in modules]
    fingerprints.append((__name__, digest(Path(__file__).read_bytes())))
    return digest(encode([SCHEMA, list(sys.version_info[:3]), fingerprints]).encode())


try:
    PROCESS_VERSION = version()
except OSError:
    PROCESS_VERSION = None


def source_keys(folder):
    database = (folder / DB_NAME).resolve()
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
        return [sha for sha, in db.execute('SELECT sha256 FROM sources ORDER BY rowid DESC')
                if isinstance(sha, str) and SHA.fullmatch(sha)]


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate cache key')
        obj[key] = value
    return obj


def restore(value):
    """Reverse only the tuples created by page_rows, keeping raw JSON facts."""
    if not isinstance(value, dict) or set(value) != {'canonical', 'matches', 'ranks', 'groups'}:
        raise ValueError('Invalid cached source fields')
    canonical, matches, ranks, groups = (value[key] for key in ('canonical', 'matches', 'ranks', 'groups'))
    if (canonical is not None and not isinstance(canonical, str)) or not all(
            isinstance(rows, list) for rows in (matches, ranks, groups)):
        raise ValueError('Invalid cached source structure')
    restored_matches = []
    for match in matches:
        if not isinstance(match, list) or len(match) != 2:
            raise ValueError('Invalid cached match')
        replay, row = match
        if not ranked_inventory.identity(replay) or not isinstance(row, dict) or set(row) != MATCH_FIELDS:
            raise ValueError('Invalid cached match fields')
        players = row['players']
        if (not isinstance(players, list) or len(players) != 2
                or not all(isinstance(player, list) and len(player) == 2 for player in players)
                or type(row['side_order_verified']) is not bool or type(row['site_available']) is not bool
                or any(row[key] is not None and ranked_inventory.integer(row[key], minimum) is None
                       for key, minimum in (('battle_type_id', 0), ('round_count', 1)))):
            raise ValueError('Invalid cached match slots')
        for uid, character in players:
            if ((uid is not None and (not isinstance(uid, str) or ranked_store.player_id(uid) != uid))
                    or (character is not None and ranked_inventory.integer(character, 1) is None)):
                raise ValueError('Invalid cached participant')
        restored_matches.append((replay, dict(row, players=[tuple(player) for player in players])))

    restored_ranks = []
    for rank in ranks:
        if not isinstance(rank, list) or len(rank) != 5:
            raise ValueError('Invalid cached rank')
        uid, character, number, observed, basis = rank
        if (not isinstance(uid, str) or ranked_store.player_id(uid) != uid
                or character not in ranked_store.SFSTATS_CHARACTERS.values()
                or ranked_inventory.integer(number, 1) is None
                or observed is not None and not isinstance(observed, str)
                or basis not in ('sfstats-character-accolade', 'sfstats-player-character-ladder')):
            raise ValueError('Invalid cached rank fields')
        restored_ranks.append(tuple(rank))

    for group in groups:
        if (not isinstance(group, dict) or set(group) != {'a', 'b', 'games'}
                or not all(isinstance(group[side], dict) and set(group[side]) == {'fighterId'} for side in ('a', 'b'))
                or not isinstance(group['games'], list)
                or not all(isinstance(game, dict) and set(game) <= GAME_FIELDS for game in group['games'])):
            raise ValueError('Invalid cached group')
    return ParsedSource(canonical, restored_matches, restored_ranks, groups)


def load(folder):
    """Load current, checksummed entries. A miss just means parse the source again."""
    folder = Path(folder)
    try:
        with (folder / FILENAME).open('rb') as stream:
            payload = stream.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            return {}
        document = json.loads(payload, object_pairs_hook=unique_object,
                              parse_constant=import_sfstats.reject_constant)
        if (not isinstance(document, dict) or set(document) != {'schema', 'parser_sha256', 'entries_sha256', 'entries'}
                or type(document['schema']) is not int or document['schema'] != SCHEMA
                or not PROCESS_VERSION or document['parser_sha256'] != PROCESS_VERSION
                or version() != PROCESS_VERSION or not isinstance(document['entries'], dict)):
            return {}
        entries = document['entries']
        if document['entries_sha256'] != digest(encode(entries).encode()):
            return {}
        if any(not SHA.fullmatch(sha) for sha in entries):
            return {}
        current = set(source_keys(folder))
        return {sha: restore(value) for sha, value in entries.items() if sha in current}
    except (OSError, ValueError, TypeError, KeyError, RecursionError, sqlite3.Error):
        return {}


def envelope(parser_sha, entries_sha):
    return encode({'schema': SCHEMA, 'parser_sha256': parser_sha, 'entries_sha256': entries_sha}).encode()[:-1] + b',"entries":'


def save(folder, parse_cache):
    """Atomically replace the bounded derived file; never authorize a raw source."""
    folder = Path(folder)
    keys = source_keys(folder)
    parser_sha = version()
    if parser_sha != PROCESS_VERSION:
        raise ValueError('Parser version changed during collection')
    # Account for the fixed envelope, braces, and separating commas. Prefer
    # recently indexed sources when the cache would otherwise exceed its cap.
    remaining = MAX_BYTES - len(envelope(parser_sha, '0' * 64)) - 3
    if remaining < 0:
        return
    entries = {}
    for sha in keys:
        value = parse_cache.get(sha)
        if type(value) is not ParsedSource:
            continue
        facts = {key: getattr(value, key) for key in ('canonical', 'matches', 'ranks', 'groups')}
        try:
            encoded = encode(facts).encode()
        except (ValueError, TypeError, RecursionError):
            continue
        entry = b'"' + sha.encode('ascii') + b'":' + encoded
        cost = len(entry) + bool(entries)
        if cost <= remaining:
            entries[sha] = entry
            remaining -= cost
    data = b'{' + b','.join(entries[sha] for sha in sorted(entries)) + b'}'
    payload = envelope(parser_sha, digest(data)) + data + b'}'
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.parsed-sources-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
        os.replace(temporary, folder / FILENAME)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
