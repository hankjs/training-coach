"""Offline SFStats character ranking evidence for complete ranked replay gaps.

python3 -m tools.ranked_profiles ROOT prints the exact public profile URLs.
Save unmodified responses atomically to ROOT/profiles/<10-digit fighter ID>.html.
Run with --ingest to check these local pages and index targeted character ranks.
File timestamps and ingestion times are never treated as rank observation times.
"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote

from .import_sfstats import dictionaries
from .ranked_fetch import index_lock, open_store
from .ranked_inventory import consensus, integer, page_values, read_local, source_id
from .ranked_queue import PURCHASED_NAMES, exact_url, group_match, source_replay_id
from .ranked_store import SFSTATS_CHARACTERS, normalized_name, participant_orders, player_id


SITE = 'https://sfstats.app'
PROFILE = re.compile(r'/players/(?:[a-zA-Z0-9_~.-]|%[a-fA-F0-9]{2})+-([0-9]{10})')


def profile_id(href):
    match = PROFILE.fullmatch(href) if isinstance(href, str) else None
    if not match:
        return None
    try:
        slug = unquote(href.split('/')[-1], errors='strict')
    except UnicodeError:
        return None
    if not slug.isprintable() or any(ch in slug for ch in '/\\%?#'):
        return None
    return match[1]


class Links(HTMLParser):
    def __init__(self, payload):
        super().__init__()
        self.anchors = set()
        self.canonicals = []
        self.feed(payload.decode('utf-8-sig'))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.anchors.add(attrs.get('href'))
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonicals.append(attrs.get('href'))


@dataclass
class Target:
    uid: str
    href: str
    name: str
    games: dict = field(default_factory=lambda: defaultdict(set))
    primary: set = field(default_factory=set)

    @property
    def url(self):
        return SITE + self.href


def matching_set(group, replay, pair, players):
    if group is None:
        return True
    if (not isinstance(group, dict) or integer(group.get('battleTypeId')) != 1
            or not all(isinstance(group.get(s), dict) for s in ('a', 'b'))
            or not isinstance(group.get('games'), list)):
        return False
    games = [g for g in group['games'] if isinstance(g, dict) and g.get('replayId') == replay]
    if len(games) != 1 or ('href' in games[0] and not exact_url(games[0])):
        return False
    row = group_match(group, games[0])
    if not row or row['players'] not in (pair, pair[::-1]):
        return False
    by_account = {player_id(group[s]['fighterId']): group[s] for s in ('a', 'b')}
    # Sets can display a tournament alias instead of the CFN account name.
    # Compare the account links here and the actual battle name on the profile.
    return all(by_account[uid].get('profileHref', p['href']) == p['href']
               for p, (uid, _) in zip(players, pair))


def participants(payload, replay, orders):
    """Battle participants are unordered, identity and character must agree."""
    links = Links(payload)
    if len(links.canonicals) != 1 or source_replay_id(links.canonicals[0]) != replay:
        return
    battles = [o for o in dictionaries(page_values(payload))
               if o.get('replayId') == replay
               and isinstance(o.get('battle'), dict)
               and o['battle'].get('replayId', replay) == replay]
    if len(battles) != 1 or integer(battles[0]['battle'].get('battleTypeId')) != 1:
        return
    players = battles[0]['battle'].get('players')
    if not isinstance(players, list) or len(players) != 2 or not all(isinstance(p, dict) for p in players):
        return
    pair = tuple((profile_id(p.get('href')), integer(p.get('characterId'), 1)) for p in players)
    if pair not in orders and pair[::-1] not in orders:
        return
    if not matching_set(battles[0].get('set'), replay, pair, players):
        return
    for p, (uid, cid) in zip(players, pair):
        character = SFSTATS_CHARACTERS.get(cid)
        name = p.get('name')
        if (p['href'] in links.anchors and character in PURCHASED_NAMES
                and isinstance(name, str) and name.strip()
                and ('fighterId' not in p or player_id(p['fighterId']) == uid)
                and ('character' not in p or normalized_name(p['character']) == character)):
            yield uid, p['href'], name, cid


def find_targets(root):
    # Release the SQLite read snapshot before hashing files or parsing replay HTML.
    with open_store(root, download_only=True) as store:
        db = store.db
        db.execute('BEGIN')
        sources = {r['sha256']: r for r in db.execute('SELECT * FROM sources')}
        reports = db.execute('SELECT * FROM reports').fetchall()
        metadata = db.execute('SELECT * FROM metadata').fetchall()
        ranks = db.execute('SELECT * FROM rankings WHERE rank BETWEEN 1 AND 50').fetchall()
    validity = {}

    def valid(sha):
        if sha not in validity:
            try:
                validity[sha] = sha in sources and source_id(read_local(Path(sources[sha]['path']))) == sha
            except (ValueError, OSError):
                validity[sha] = False
        return validity[sha]

    ranked = {(r['fighter_id'], r['character']) for r in ranks
              if not r['basis'].endswith('-marked-outdated') and valid(r['source_sha256'])
              and sources[r['source_sha256']]['url']}
    by_game = defaultdict(list)
    for r in metadata:
        by_game[r['replay_id']].append(r)
    targets = {}
    conflicts = set()
    for r in reports:
        report = json.loads(r['row_json'])
        if not report['source_complete'] or report.get('conflicting_source_hashes'):
            continue
        replay, sha = r['replay_id'], r['source_sha256']
        src = sources.get(sha)
        if not src or source_replay_id(src['url']) != replay:
            continue
        rows = [json.loads(m['row_json']) for m in by_game[replay] if valid(m['source_sha256'])]
        if (consensus(m['battle_type_id'] for m in rows) != 1
                or consensus(m['round_count'] for m in rows) != report['source_round_count']):
            continue
        orders = [order for order in participant_orders(rows)
                  if [c for _, c in order] == report['character_ids']]
        if not orders:
            continue
        purchased = {(u, c) for u, c in orders[0] if SFSTATS_CHARACTERS.get(c) in PURCHASED_NAMES}
        missing = {(u, c) for u, c in purchased if (u, SFSTATS_CHARACTERS[c]) not in ranked}
        if not missing:
            continue
        try:
            payload = read_local(Path(src['path']))
            if source_id(payload) != sha:
                continue
            for uid, href, name, cid in participants(payload, replay, orders):
                if (uid, cid) not in missing:
                    continue
                target = targets.setdefault(uid, Target(uid, href, name))
                if (target.href, target.name) != (href, name):
                    conflicts.add(uid)
                target.games[cid].add(replay)
                if missing == purchased:
                    target.primary.add(replay)
        except (ValueError, OSError, RecursionError):
            continue
    for uid in conflicts:
        del targets[uid]
    return sorted(targets.values(), key=lambda t: (-len(t.primary), -sum(map(len, t.games.values())), t.uid))


def profile_rows(payload, target):
    """Accept only the main viewer's character ladder, never a nested opponent."""
    if Links(payload).canonicals != [target.url]:
        raise ValueError('profile_canonical_mismatch')
    mains = [p for p in dictionaries(page_values(payload)) if 'baseHref' in p and 'ladderPositions' in p]
    if len(mains) != 1:
        raise ValueError('missing_or_ambiguous_profile')
    main = mains[0]
    identity = main.get('initialIdentity')
    if (main['baseHref'] != target.href or profile_id(target.href) != target.uid
            or player_id(main.get('fighterId')) != target.uid or not isinstance(identity, dict)
            or identity.get('name') != target.name):
        raise ValueError('profile_identity_mismatch')
    ladder = main['ladderPositions']
    if not isinstance(ladder, dict) or not isinstance(ladder.get('characters'), list):
        raise ValueError('missing_character_ladder')
    ranks = {}
    for entry in ladder['characters']:
        cid = integer(entry.get('characterId'), 1) if isinstance(entry, dict) else None
        if cid not in target.games or SFSTATS_CHARACTERS.get(cid) not in PURCHASED_NAMES:
            continue
        rank = integer(entry.get('rank'), 1)
        if not rank or rank >= 2**63:
            raise ValueError('invalid_character_rank')
        observed = entry.get('observedAt')
        if observed is not None:
            if not isinstance(observed, str):
                raise ValueError('invalid_observation_time')
            date = datetime.fromisoformat(observed.replace('Z', '+00:00'))
            if date.tzinfo is None:
                raise ValueError('invalid_observation_time')
        if cid in ranks and ranks[cid] != (rank, observed):
            raise ValueError('conflicting_character_rank')
        ranks[cid] = (rank, observed)
    return [(target.uid, SFSTATS_CHARACTERS[cid], rank, observed, 'sfstats-player-character-ladder')
            for cid, (rank, observed) in sorted(ranks.items())]


def profile_path(root, target):
    return root / 'profiles' / (target.uid + '.html')


def pending_urls(root, limit=None):
    return [t.url for t in find_targets(root) if not profile_path(root, t).exists()][:limit]


def ingest_profiles(root):
    targets = find_targets(root)
    counts = Counter()
    details = []
    with open_store(root) as store:
        for t in targets:
            path = profile_path(root, t)
            if not path.exists():
                counts['not_downloaded'] += 1
                continue
            item = {'fighter_id': t.uid, 'url': t.url, 'characters': sorted(
                SFSTATS_CHARACTERS[c] for c in t.games)}
            details.append(item)
            counts['downloaded'] += 1
            try:
                payload = read_local(path)
                item['sha256'] = source_id(payload)
                item['file_mtime_utc'] = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
                rows = profile_rows(payload, t)
                with index_lock(root), store.db:
                    if source_id(read_local(path)) != item['sha256']:
                        raise ValueError('profile_changed_during_ingest')
                    sha = store._source(path, payload, t.url)
                    store._ranks(sha, rows)
            except (ValueError, OSError, RecursionError) as exc:
                counts['rejected'] += 1
                item['error'] = str(exc)
                continue
            counts['verified_profiles'] += 1
            counts['no_matching_rank'] += int(not rows)
            counts['top50_character_rows'] += sum(rank <= 50 for _, _, rank, _, _ in rows)
            counts['unknown_observed_at'] += sum(obs is None for _, _, _, obs, _ in rows)
            item['rankings'] = [{'character': c, 'rank': n, 'observed_at': obs}
                                for _, c, n, obs, _ in rows]
    return {'target_accounts': len(targets), 'counts': dict(counts), 'profiles': details,
            'rank_at_match_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--limit', type=int)
    mode.add_argument('--ingest', action='store_true')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 0:
        parser.error('--limit must be nonnegative')
    root = args.root.resolve()
    if args.ingest:
        print(json.dumps(ingest_profiles(root), indent=2, ensure_ascii=False))
    else:
        for url in pending_urls(root, args.limit):
            print(url)


if __name__ == '__main__':
    main()
