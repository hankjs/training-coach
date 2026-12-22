"""Select exact available SFStats sibling replay links from saved public pages.

The queue is read-only. It checks the ranked database and fetch-cache without
requesting pages, altering sources, or constructing speculative replay links.
Cached pages without an indexed report remain pending for offline restoration.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3

from .import_sfstats import dictionaries
from .ranked_fetch import DB_NAME, FetchFailure, read_record, replay_id
from .ranked_inventory import consensus, integer, page_values, read_local, source_id
from .ranked_store import (RankedStore, SFSTATS_CHARACTERS, SourceHTML, TARGET_MATCHES,
                           TARGET_PLAYERS, page_rows, participant_orders, player_id,
                           selected_character)


PURCHASED_NAMES = {name for cid, name in SFSTATS_CHARACTERS.items() if cid <= 32}
BLOCKED_AVAILABILITY = {'requestable', 'old', 'unavailable', 'expired', 'pending', 'queued', 'restricted'}


@dataclass
class Candidate:
    replay: str
    url: str
    players: tuple
    eligible: dict


@dataclass
class ParsedSource:
    """Source-only facts, without any cohort or availability decision."""

    canonical: str | None
    matches: list
    ranks: list
    groups: list


class ReadOnlyStore(RankedStore):
    def __init__(self, db_path, parse_cache=None):
        uri = Path(db_path).resolve().as_uri() + '?mode=ro'
        self.db = sqlite3.connect(uri, uri=True, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute('BEGIN')
        self.validity = {}
        self.parse_cache = {} if parse_cache is None else parse_cache

    def _source_valid(self, sha):
        if sha not in self.validity:
            row = self.db.execute('SELECT * FROM sources WHERE sha256=?', (sha,)).fetchone()
            if row is None:
                self.validity[sha] = False
                return False
            payload = verified_source(row)
            self.validity[sha] = payload is not None
            if payload is not None and is_replay_source(row):
                cache_source(self.parse_cache, sha, payload)
        return self.validity[sha]

    def replay_source(self, source):
        sha = source['sha256']
        if self._source_valid(sha):
            return self.parse_cache.get(sha)
        return None


def source_replay_id(url):
    """A saved source may use a bare-ID route. Queue links must use real slugs."""
    if not isinstance(url, str):
        return None
    direct = re.fullmatch(r'https://sfstats\.app/replays/([A-Z0-9]{9})', url)
    if direct:
        return direct[1]
    try:
        return replay_id(url)
    except FetchFailure:
        return None


def is_replay_source(source):
    return (Path(source['path']).suffix.lower() in ('.html', '.htm')
            and (not source['url'] or source_replay_id(source['url']) is not None))


def verified_source(source):
    try:
        payload = read_local(Path(source['path']))
        if source_id(payload) == source['sha256']:
            return payload
    except (OSError, ValueError):
        pass
    return None


def cache_source(parse_cache, sha, payload):
    if sha not in parse_cache:
        try:
            parse_cache[sha] = parse_source(payload)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            parse_cache[sha] = None


def parse_source(payload):
    """Retain only fields used by eligibility checks, not the large replay report."""
    _, matches, ranks = page_rows(payload)
    groups = []
    game_fields = ('replayId', 'aCharacterId', 'bCharacterId', 'href', 'availability', 'queued')
    for group in dictionaries(page_values(payload)):
        if (integer(group.get('battleTypeId')) != 1 or not isinstance(group.get('a'), dict)
                or not isinstance(group.get('b'), dict) or not isinstance(group.get('games'), list)):
            continue
        games = [{key: game[key] for key in game_fields if key in game}
                 for game in group['games'] if isinstance(game, dict)]
        groups.append({'a': {'fighterId': group['a'].get('fighterId')},
                       'b': {'fighterId': group['b'].get('fighterId')}, 'games': games})
    return ParsedSource(SourceHTML(payload).canonical, matches, ranks, groups)


def preparse_sources(folder, parse_cache, stop=None):
    """Warm a caller-owned cache from a short read-only snapshot of sources.

    The caller must join the warming thread before sharing the cache with a queue
    build. Cancellation is checked between files and after reading each source.
    The queue independently verifies all source hashes when it uses the cache.
    """
    if stop is not None and stop.is_set():
        return 0
    database = Path(folder).resolve() / DB_NAME
    if not database.is_file():
        raise ValueError(f'Ranked database does not exist: {database}')
    try:
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            sources = db.execute('SELECT sha256,path,url FROM sources ORDER BY sha256').fetchall()
    except sqlite3.OperationalError as exc:
        if getattr(exc, 'sqlite_errorcode', None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return 0
        raise
    added = 0
    for source in sources:
        if stop is not None and stop.is_set():
            break
        sha = source['sha256']
        if sha in parse_cache or not is_replay_source(source):
            continue
        payload = verified_source(source)
        if stop is not None and stop.is_set():
            break
        if payload is not None:
            cache_source(parse_cache, sha, payload)
            added += 1
    return added


def exact_url(game):
    href = game.get('href')
    if not isinstance(href, str) or not href.startswith('/replays/'):
        return None
    url = 'https://sfstats.app' + href
    try:
        if replay_id(url) == game.get('replayId'):
            return url
    except FetchFailure:
        pass
    return None


def group_match(group, game):
    players = tuple((player_id(group[side].get('fighterId')), integer(game.get(field), 1))
                    for side, field in (('a', 'aCharacterId'), ('b', 'bCharacterId')))
    if (not all(uid and char in SFSTATS_CHARACTERS for uid, char in players)
            or players[0][0] == players[1][0]):
        return None
    return {'battle_type_id': 1, 'players': players, 'side_order_verified': False}


def verified_pair(rows):
    if consensus(row['battle_type_id'] for row in rows) != 1:
        return ()
    orders = participant_orders(rows)
    return tuple(sorted(orders[0])) if orders else ()


def eligible_players(players, rank_keys, characters):
    eligible = defaultdict(set)
    for uid, cid in players:
        character = SFSTATS_CHARACTERS.get(cid)
        if character in characters and (uid, character) in rank_keys:
            eligible[character].add(uid)
    return dict(eligible)


def source_candidates(parsed, anchor, metadata, rank_keys, qualified, characters):
    """Only use available games from the same set containing the source replay."""
    candidates = []
    blocked = set()
    local_metadata = defaultdict(list)
    for replay, row in parsed.matches:
        local_metadata[replay].append(row)
    rank_keys = rank_keys | {(uid, char) for uid, char, rank, _, basis in parsed.ranks
                             if 1 <= rank <= 50 and not basis.endswith('-marked-outdated')}

    def pair_for(replay, row):
        return verified_pair(metadata.get(replay, []) + local_metadata[replay] + [row])

    for group in parsed.groups:
        games = group['games']
        anchors = [game for game in games if game.get('replayId') == anchor]
        if len(anchors) != 1 or ('href' in anchors[0] and not exact_url(anchors[0])):
            continue
        anchor_row = group_match(group, anchors[0])
        if not anchor_row:
            continue
        anchor_players = pair_for(anchor, anchor_row)
        if not anchor_players or (anchor not in qualified and not eligible_players(
                anchor_players, rank_keys, set(SFSTATS_CHARACTERS.values()))):
            continue
        for game in games:
            replay = game.get('replayId')
            if replay == anchor or not isinstance(replay, str) or not re.fullmatch(r'[A-Z0-9]{9}', replay):
                continue
            availability = game.get('availability')
            if game.get('queued') is True or (isinstance(availability, str) and availability in BLOCKED_AVAILABILITY):
                blocked.add(replay)
                continue
            row = group_match(group, game)
            if not row:
                continue
            players = pair_for(replay, row)
            if not players:
                continue
            url = exact_url(game)
            if availability != 'available' or not url:
                continue
            eligible = eligible_players(players, rank_keys, characters)
            if eligible:
                candidates.append(Candidate(replay, url, players, eligible))
    return candidates, blocked


def ranked_keys(store):
    return {(row['fighter_id'], row['character']) for row in store.db.execute('''
              SELECT rankings.*, sources.url FROM rankings
              JOIN sources ON sources.sha256=rankings.source_sha256 WHERE rank<=50''')
            if row['url'] and not row['basis'].endswith('-marked-outdated')
            and store._source_valid(row['source_sha256'])}


def saved_candidates(store, characters, progress):
    rank_keys = ranked_keys(store)
    qualified = {row['replay_id'] for row in progress['qualified_character_references']}
    metadata = defaultdict(list)
    for row in store.db.execute('SELECT * FROM metadata'):
        if store._source_valid(row['source_sha256']):
            metadata[row['replay_id']].append(json.loads(row['row_json']))
    by_replay = {}
    conflicts = set()
    blocked = set()
    for source in store.db.execute('SELECT * FROM sources ORDER BY sha256'):
        if not is_replay_source(source):
            continue
        try:
            parsed = store.replay_source(source)
            if parsed is None:
                continue
            canonical = parsed.canonical
            anchor = source_replay_id(source['url'] or canonical)
            if not anchor or (canonical and source_replay_id(canonical) != anchor):
                continue
            candidates, source_blocked = source_candidates(parsed, anchor, metadata, rank_keys, qualified, characters)
            blocked.update(source_blocked)
            for candidate in candidates:
                prior = by_replay.get(candidate.replay)
                if prior is None:
                    by_replay[candidate.replay] = candidate
                elif prior.players != candidate.players:
                    conflicts.add(candidate.replay)
                else:
                    # A different exact slug can appear if the display name was
                    # updated. Preserve one real observed URL deterministically.
                    prior.url = min(prior.url, candidate.url)
                    for char, players in candidate.eligible.items():
                        prior.eligible.setdefault(char, set()).update(players)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            continue
    return [candidate for replay, candidate in by_replay.items() if replay not in conflicts and replay not in blocked]


def prioritize(candidates, progress, *, order='gap', limit=None):
    """Simulate one successful import at a time to spread the queue across players."""
    counts = Counter({char: row['qualified_source_matches']
                      for char, row in progress['characters'].items()})
    player_counts = defaultdict(Counter, {char: Counter(row['assigned_player_matches'])
                                         for char, row in progress['characters'].items()})
    remaining = list(candidates)
    queued = []

    def assignment(candidate):
        # Mirrors contribute one game to a character. Prefer the player with
        # fewer assigned games, including provisional choices earlier in queue.
        return {char: min(players, key=lambda uid: (player_counts[char][uid], uid))
                for char, players in candidate.eligible.items()}

    def score(candidate):
        assigned = assignment(candidate)
        gaps = sum(max(0, TARGET_MATCHES - counts[char]) for char in assigned)
        new_players = sum(not player_counts[char][uid] and len(player_counts[char]) < TARGET_PLAYERS
                          for char, uid in assigned.items())
        load = sum(player_counts[char][uid] for char, uid in assigned.items())
        if order == 'diversity':
            return -new_players, load, -gaps, candidate.replay
        return -gaps, -new_players, load, candidate.replay

    while remaining and (limit is None or len(queued) < limit):
        candidate = min(remaining, key=score)
        remaining.remove(candidate)
        queued.append(candidate)
        for char, uid in assignment(candidate).items():
            counts[char] += 1
            player_counts[char][uid] += 1
    return queued


def build_queue(root, *, character_ids=None, order='gap', limit=None, parse_cache=None):
    """Return replay URLs after checking all source hashes. An optional caller-owned
    in-memory parse cache avoids repeated decoding across discovery passes. Omit it
    to perform a full fresh parse; all file/database operations are reads.
    """
    if order not in ('gap', 'diversity') or (limit is not None and limit < 0):
        raise ValueError('Expected gap/diversity ordering and a non-negative limit.')
    characters = set(PURCHASED_NAMES if character_ids is None else
                     (selected_character(c) for c in character_ids))
    if not characters <= set(SFSTATS_CHARACTERS.values()):
        raise ValueError('Unknown SFStats character.')
    root = Path(root).resolve()
    db_path = root / DB_NAME
    if not db_path.is_file():
        raise ValueError(f'Ranked database does not exist: {db_path}')
    cache = root / 'fetch-cache'
    with ReadOnlyStore(db_path, parse_cache) as store:
        progress = store.progress(sorted(characters))
        candidates = []
        for candidate in saved_candidates(store, characters, progress):
            if store.reuse(candidate.replay)['can_reuse']:
                continue
            record = read_record(cache / (candidate.replay + '.json'), candidate.replay)
            if record and record['status'] == 'failed':
                continue
            candidates.append(candidate)
        return [candidate.url for candidate in prioritize(candidates, progress, order=order, limit=limit)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Directory containing ranked.sqlite3')
    parser.add_argument('--character', action='append', help='SFStats source character ID or name')
    parser.add_argument('--order', choices=('gap', 'diversity'), default='gap')
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    try:
        urls = build_queue(args.root, character_ids=args.character, order=args.order, limit=args.limit)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    for url in urls:
        print(url)


if __name__ == '__main__':
    main()
