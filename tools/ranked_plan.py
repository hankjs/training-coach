"""Plan public replay downloads from the current verified per-character quotas.

An assignment reserves one slot for this plan only. It never qualifies a game.
Rebuild after importing a batch to account for the actual report and opponents.
"""
import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3

from . import ranked_queue as queue
from .ranked_coverage import CoverageSnapshot, purchased_names
from .ranked_fetch import DB_NAME
from .ranked_inventory import read_local, source_id
from .ranked_listings import BROWSE, SITE, WatchLinks, browse_key
from .ranked_quota import MAX_MATCHES_PER_PLAYER as PER_PLAYER, MAX_PLAYERS_PER_CHARACTER, _augment
from .ranked_store import SFSTATS_CHARACTERS, participant_orders


CHARACTER_IDS = {name: cid for cid, name in SFSTATS_CHARACTERS.items()}
ROSTER = sorted(queue.PURCHASED_NAMES, key=lambda c: (c != 'ingrid', CHARACTER_IDS[c]))
ORDER = {name: i for i, name in enumerate(ROSTER)}


@dataclass(frozen=True)
class Link:
    replay: str
    url: str
    players: tuple
    same_set: bool
    local: bool = False


class Snapshot(queue.ReadOnlyStore, CoverageSnapshot):
    """Use the coverage metadata snapshot with the queue's SHA and parse cache."""

    def __init__(self, database, parse_cache):
        CoverageSnapshot.__init__(self, database)
        self.parse_cache = {} if parse_cache is None else parse_cache


def purchased(folder):
    roster = folder.parent / 'derived' / 'roster.json'
    if not roster.exists():
        return ROSTER
    owned = purchased_names(folder.parent)
    return [name for name in ROSTER if name in owned]


class Listing(WatchLinks):
    def __init__(self):
        super().__init__()
        self.canonicals = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == 'link' and 'canonical' in (dict(attrs).get('rel') or '').lower().split():
            hrefs = [value for name, value in attrs if name == 'href']
            self.canonicals.append(hrefs[0] if len(hrefs) == 1 else None)


def listing_links(folder, cache, characters):
    # Cache only the immutable card observations. Re-hash each page every pass.
    for path in sorted((folder / 'listings').glob('*.html')):
        try:
            payload = read_local(path)
            key = ('watch', source_id(payload))
            if key not in cache:
                parser = Listing()
                parser.feed(payload.decode('utf-8-sig'))
                parser.close()
                entries = tuple(Link(rid, url, tuple((uid, CHARACTER_IDS[char]) for uid, char in pair),
                                     False, local)
                                for rid, url, pair, local in parser.entries() if pair)
                cache[key] = (tuple(parser.canonicals), entries)
            canonicals, entries = cache[key]
            route = BROWSE if path.stem == 'browse' else BROWSE + '?' + path.stem
            scope = browse_key(route)
            if canonicals != (SITE + route,) or not (scope or path.stem == 'rank=ultimatemaster'):
                continue
            cid = uid = None
            if scope and scope[0].isdigit():
                cid = int(scope[0])
            elif scope and scope[0] in ('player', 'character-player'):
                uid = scope[1]
                if len(scope) == 3:
                    cid = int(scope[2])
            if cid and SFSTATS_CHARACTERS[cid] not in characters:
                continue
            for entry in entries:
                # Filters can refer to opposite sides. Only use the bound card
                # slots to associate a character with an account.
                if cid and all(c != cid for _, c in entry.players):
                    continue
                if uid and all(u != uid for u, _ in entry.players):
                    continue
                yield entry
        except (OSError, ValueError, RecursionError):
            continue


def source_evidence(store, folder, exclude):
    blocked = set(exclude)
    blocked.update(rid for rid, in store.db.execute('SELECT replay_id FROM reports'))
    blocked.update(path.stem for path in (folder / 'fetch-cache').glob('*')
                   if path.suffix in ('.json', '.pending', '.html'))
    # An HTML report imported without ingest_page can still contradict a card.
    # Its rows may veto a candidate, but never promote an unrelated set.
    observations = defaultdict(list)
    # Consult only entries whose originals were verified in this pass.
    for row in store.db.execute('SELECT sha256,path,url FROM sources'):
        if not queue.is_replay_source(row):
            continue
        parsed = store.replay_source(row)
        if parsed is None:
            continue
        anchor = queue.source_replay_id(row['url'] or parsed.canonical)
        if not anchor or (parsed.canonical and queue.source_replay_id(parsed.canonical) != anchor):
            continue
        blocked.add(anchor)
        for rid, observation in parsed.matches:
            observations[rid].append(observation)
        for group in parsed.groups:
            for game in group['games']:
                status = game.get('availability')
                if (game.get('queued') is True or
                        isinstance(status, str) and status in queue.BLOCKED_AVAILABILITY):
                    if isinstance(game.get('replayId'), str):
                        blocked.add(game['replayId'])
    return blocked, observations


def opportunities(folder, store, progress, exclude):
    characters = set(progress['characters'])
    siblings = queue.saved_candidates(store, characters, progress)
    blocked, observations = source_evidence(store, folder, exclude)
    links = {}

    def record(link):
        if link.replay in blocked or any(not re.fullmatch('[0-9]{10}', uid) for uid, _ in link.players):
            return
        prior = links.get(link.replay)
        if prior and prior.players != link.players:
            blocked.add(link.replay)
        elif not prior or (not prior.same_set and link.local and not prior.local):
            links[link.replay] = link

    for candidate in siblings:
        record(Link(candidate.replay, candidate.url, candidate.players, True))
    for link in listing_links(folder, store.parse_cache, characters):
        record(link)
    metadata = defaultdict(list)
    for row in store.db.execute('SELECT * FROM metadata'):
        rid = row['replay_id']
        if rid in links and rid not in blocked and store._source_valid(row['source_sha256']):
            metadata[rid].append(json.loads(row['row_json']))

    for rid, link in links.items():
        if rid in blocked:
            continue
        rows = metadata[rid] + observations[rid]
        if not participant_orders(rows + [{'players': link.players, 'side_order_verified': False}]):
            continue
        modes = {row['battle_type_id'] for row in rows if row['battle_type_id'] is not None}
        if link.same_set:
            modes.add(1)
        if len(modes) > 1 or any(mode > 1 for mode in modes):
            continue
        yield link, link.same_set or any(row['battle_type_id'] == 1 for row in metadata[rid])


class Reservations:
    """Keep every selected game while allowing its mirror ownership to move."""

    def __init__(self, counts, references):
        self.options = defaultdict(set)
        self.assigned = {}
        self.owned = {uid: set() for uid in counts}
        for ref in references:
            rid, uid = ref['replay_id'], ref['assigned_fighter_id']
            alternatives = set(ref['eligible_fighter_ids']) & counts.keys()
            if uid not in alternatives or rid in self.assigned:
                raise ValueError('Invalid quota replay assignment.')
            self.owned[uid].add(rid)
            self.options[rid] = alternatives
            self.assigned[rid] = uid
        # When only aggregate counts are available, leave those slots fixed.
        # The private keys cannot collide with alphanumeric replay IDs.
        for uid, n in counts.items():
            missing = n - len(self.owned[uid])
            if missing < 0:
                raise ValueError('More assigned games than player quota counts.')
            self.owned[uid].update(f'{uid}:{i}' for i in range(missing))

    def reserve(self, link, char):
        # The same augmenting path as formal assignment can shift earlier
        # mirror reservations to free a slot without losing a replay.
        self.options[link.replay] = {u for u, cid in link.players
                                     if u in self.owned and SFSTATS_CHARACTERS[cid] == char}
        return _augment(link.replay, self.options, self.assigned, self.owned, PER_PLAYER)


def interleave(links, progress, limit):
    # Work from the same selected cohort as the final assignment, including
    # players with no matches. An old unbounded progress record is insufficient.
    reservations = {}
    turns = Counter()
    references = defaultdict(list)
    for ref in progress.get('qualified_character_references', ()):
        references[ref['character']].append(ref)
    for char, row in progress['characters'].items():
        roster = row['quota_fighter_ids']
        assigned = row['assigned_player_matches']
        if (len(roster) > MAX_PLAYERS_PER_CHARACTER or not set(assigned) <= set(roster)
                or any(not 0 <= n <= PER_PLAYER for n in assigned.values())):
            raise ValueError('Invalid ranked quota snapshot.')
        reservations[char] = Reservations({uid: assigned.get(uid, 0) for uid in roster}, references[char])
        if limit is not None:
            turns[char] = sum(assigned.values())

    pending = defaultdict(lambda: defaultdict(deque))
    for link, ranked in sorted(links, key=lambda entry: (not entry[1], not entry[0].local, entry[0].replay)):
        for uid, cid in link.players:
            char = SFSTATS_CHARACTERS[cid]
            if char in reservations and uid in reservations[char].owned:
                pending[char][uid].append((link, ranked))

    taken = {rid for state in reservations.values() for rid in state.assigned}
    selected = []
    while pending and (limit is None or len(selected) < limit):
        # A two-sided selection advances both characters' turns.
        char = min(pending, key=lambda name: (turns[name], ORDER[name]))
        choices = []
        for uid, bucket in pending[char].items():
            while bucket and bucket[0][0].replay in taken:
                bucket.popleft()
            if bucket:
                choices.append((not bucket[0][1], len(reservations[char].owned[uid]), uid))
        if not choices:
            del pending[char]
            continue
        _, _, chosen = min(choices)
        link, ranked = pending[char][chosen].popleft()
        if not reservations[char].reserve(link, char):
            # More reservations cannot restore capacity for this player.
            del pending[char][chosen]
            continue
        taken.add(link.replay)
        names = [char]
        for uid, cid in link.players:
            other = SFSTATS_CHARACTERS[cid]
            if (other != char and other in reservations and uid in reservations[other].owned
                    and reservations[other].reserve(link, other)):
                names.append(other)
        turns.update(names)
        selected.append((link, ranked, names))
    return [{'replay_id': link.replay, 'url': link.url, 'ranked': True if ranked else None,
             'assignments': {name: reservations[name].assigned[link.replay] for name in names},
             'source': 'same_set' if link.same_set else 'listing'}
            for link, ranked, names in selected]


def build_plan(ranked, *, limit=None, parse_cache=None, exclude=()):
    """Read one ranked directory and return a fair, globally deduplicated plan.

    Pass the same in-memory dict as ranked_queue.preparse_sources across passes.
    Exclude any replay IDs already dispatched and awaiting cache publication.
    """
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError('Expected a non-negative integer limit.')
    folder = Path(ranked).resolve()
    database = folder / DB_NAME
    if not database.is_file():
        raise ValueError(f'Ranked database does not exist: {database}')
    if limit == 0:
        return []
    with Snapshot(database, parse_cache) as store:
        progress = store.progress(purchased(folder))
        return interleave(opportunities(folder, store, progress, exclude), progress, limit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ranked', type=Path, help='Directory containing ranked.sqlite3 and listings/')
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    try:
        result = build_plan(args.ranked, limit=args.limit)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
