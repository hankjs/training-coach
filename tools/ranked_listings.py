"""Find exact, published watch or browse links in local SF Stats listings.

A listing can prioritize known players or suggest new ones. Only a downloaded
report plus the ranked store's independent checks can qualify a match.
Use --next-pages for adjacent purchased-character pages, --players for pure
player listings, or --character-players for exact player and character filters.
Save downloaded HTML under ranked/listings.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from .ranked_fetch import FetchFailure, open_store, replay_id
from .ranked_inventory import read_local, source_id
from .ranked_queue import PURCHASED_NAMES
from .ranked_store import SFSTATS_CHARACTERS, normalized_name


SITE = 'https://sfstats.app'
BROWSE = '/replays/browse'
CHARACTERS = {str(cid) for cid, name in SFSTATS_CHARACTERS.items() if name in PURCHASED_NAMES}


def valid_source(valid, sha, path):
    if sha not in valid:
        try:
            valid[sha] = source_id(read_local(Path(path))) == sha
        except (OSError, ValueError):
            valid[sha] = False
    return valid[sha]


def known_ranks(root, wanted=None):
    # Fetch one snapshot and release the SQLite reader before hashing raw pages.
    with open_store(root, download_only=True) as store:
        rows = store.db.execute('''SELECT r.fighter_id,r.character,r.source_sha256,s.path
            FROM rankings r JOIN sources s ON s.sha256=r.source_sha256
            WHERE r.rank BETWEEN 1 AND 50 AND s.url IS NOT NULL AND s.url != ''
              AND r.basis NOT LIKE '%-marked-outdated' ''').fetchall()
    valid = {}
    known = set()
    for uid, character, sha, path in rows:
        if (character not in PURCHASED_NAMES or (uid, character) in known
                or (wanted is not None and uid not in wanted)):
            continue
        if valid_source(valid, sha, path):
            known.add((uid, character))
    return known


def browse_key(link):
    """Allow only observed public routes. Never repair a URL or strip a filter."""
    if not isinstance(link, str):
        return None
    if link.startswith(SITE):
        link = link[len(SITE):]
    if link == BROWSE:
        return ('browse', None)
    if not link.startswith(BROWSE + '?'):
        return None
    query = link[len(BROWSE) + 1:]
    parts = query.split('&')
    if len(parts) > 2:
        return None
    params = {}
    for part in parts:
        key, _, value = part.partition('=')
        if key not in ('character', 'page', 'player') or key in params:
            return None
        if not re.fullmatch(r'[0-9]{10}' if key == 'player' else r'[1-9][0-9]{0,8}', value):
            return None
        params[key] = value
    if set(params) == {'player'}:
        return ('player', params['player'])
    if params.get('character') in CHARACTERS:
        if 'player' in params:
            return ('character-player', params['player'], params['character'])
        return (params['character'], int(params.get('page', 1)))
    return None


class BrowseLinks(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.canonicals = []
        self.hrefs = []
        self.feed(read_local(page).decode('utf-8-sig'))
        self.close()

    def handle_starttag(self, tag, attrs):
        hrefs = [value for name, value in attrs if name == 'href']
        href = hrefs[0] if len(hrefs) == 1 else None
        if tag == 'link' and dict(attrs).get('rel') == 'canonical':
            self.canonicals.append(browse_key(href))
        elif tag == 'a' and href:
            self.hrefs.append(href)


def browse_links(pages, *, kind='page'):
    """Extract exact listing URLs, prior to checking the player cohort."""
    saved = set()
    candidates = {}
    for page in pages:
        saved.add(browse_key(BROWSE + '?' + page.stem))
        links = BrowseLinks(page)
        if len(links.canonicals) != 1 or not links.canonicals[0]:
            continue
        current = links.canonicals[0]
        saved.add(current)
        for href in links.hrefs:
            key = browse_key(href)
            if not key:
                continue
            if kind != 'page':
                if key[0] != kind:
                    continue
            elif current[0] not in CHARACTERS or key != (current[0], current[1] + 1):
                continue
            candidates.setdefault(key, SITE + href if href.startswith('/') else href)
    return [url for key, url in candidates.items() if key not in saved]


def player_links(root, pages, *, character=False):
    urls = browse_links(pages, kind='character-player' if character else 'player')
    keys = {url: browse_key(url) for url in urls}
    known = known_ranks(root, {k[1] for k in keys.values()})
    if character:
        return [url for url, k in keys.items() if (k[1], SFSTATS_CHARACTERS[int(k[2])]) in known]
    players = {uid for uid, _ in known}
    return [url for url, k in keys.items() if k[1] in players]


def player_hint(link):
    # Listing filters may describe the opponent. Keep only the account ID.
    if not link.startswith(BROWSE + '?') or '#' in link:
        return None
    players = [part for part in link.split('?', 1)[1].split('&') if part.startswith('player=')]
    if len(players) == 1 and re.fullmatch(r'player=[0-9]{10}', players[0]):
        return players[0][7:]
    return None


@dataclass
class Card:
    tag: str
    characters: list = field(default_factory=list)
    slots: list = field(default_factory=list)
    local: bool = False
    watches: int = 0
    closed: bool = False


class WatchLinks(HTMLParser):
    """Resolve only direct anchors and unambiguous streamed slots in one card."""

    def __init__(self):
        super().__init__()
        self.card = None
        self.watches = []
        self.divs = []
        self.fragment_ids = Counter()
        self.fragment_links = defaultdict(list)
        self.placeholders = Counter()
        self.bindings = defaultdict(list)
        self.uses = Counter()
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        identifier = attr.get('id') or ''
        if tag == 'script':
            self.in_script = True
        elif tag == 'div':
            fragment = identifier if 'hidden' in attr and identifier.startswith('S:') else None
            self.divs.append(fragment)
            if fragment:
                self.fragment_ids[fragment] += 1
        elif tag in ('li', 'article'):
            self.card = Card(tag)
        elif tag == 'span' and self.card and attr.get('role') == 'img':
            self.card.characters.append(normalized_name(attr.get('aria-label')))
        elif tag == 'template' and identifier.startswith('P:'):
            self.placeholders[identifier] += 1
            if self.card:
                self.card.slots.append((len(self.card.characters), identifier))
        elif tag == 'a':
            hrefs = [value for name, value in attrs if name == 'href']
            link = hrefs[0] if len(hrefs) == 1 and hrefs[0] else ''
            player = player_hint(link)
            if player:
                if self.card:
                    self.card.slots.append((len(self.card.characters), player))
                if self.divs and self.divs[-1]:
                    self.fragment_links[self.divs[-1]].append(player)
            if attr.get('data-slot') == 'watch':
                if self.card:
                    self.card.watches += 1
                if link.startswith('/replays/'):
                    url = SITE + link
                    try:
                        self.watches.append((replay_id(url), url, self.card))
                    except FetchFailure:
                        pass

    def handle_data(self, data):
        if self.in_script:
            # Read literal slot references. Never run page scripts.
            match = re.fullmatch(r'\$RS\("(S:[0-9a-f]+)","(P:[0-9a-f]+)"\);?', data.strip())
            if match:
                self.bindings[match[2]].append(match[1])
                self.uses[match[1]] += 1
        elif self.card and data.startswith('Local copy · expires in '):
            self.card.local = True

    def handle_endtag(self, tag):
        if tag == 'div' and self.divs:
            self.divs.pop()
        elif tag == 'script':
            self.in_script = False
        elif self.card and tag == self.card.tag:
            self.card.closed = True
            self.card = None

    def pair(self, card):
        if len(card.characters) != 2 or any(c not in SFSTATS_CHARACTERS.values() for c in card.characters):
            return ()
        sides = defaultdict(list)
        for side, slot in card.slots:
            if slot.startswith('P:'):
                if self.placeholders[slot] != 1 or len(self.bindings[slot]) != 1:
                    return ()
                fragment = self.bindings[slot][0]
                if self.uses[fragment] != 1 or self.fragment_ids[fragment] != 1:
                    return ()
                sides[side].extend(self.fragment_links[fragment])
            else:
                sides[side].append(slot)
        if (len(sides[1]) != 1 or len(sides[2]) != 1 or sides[1] == sides[2]
                or any(k not in (1, 2) and v for k, v in sides.items())):
            return ()
        return tuple(sorted((sides[i][0], card.characters[i-1]) for i in (1, 2)))

    def entries(self):
        for rid, url, card in self.watches:
            if card and card.closed and card.watches == 1:
                yield rid, url, self.pair(card), card.local
            else:
                yield rid, url, (), False


def discover(pages, known):
    # A card can prioritize a report but never qualify it for the sample store.
    result = {}
    pairs = defaultdict(set)
    local = set()
    for page in pages:
        parser = WatchLinks()
        parser.feed(read_local(page).decode('utf-8-sig'))
        parser.close()
        for rid, url, pair, recent in parser.entries():
            result.setdefault(rid, url)
            if pair:
                pairs[rid].add(pair)
            if recent:
                local.add(rid)

    def priority(rid):
        pair = next(iter(pairs[rid])) if len(pairs[rid]) == 1 else ()
        return -sum((u, c) in known or u in known for u, c in pair), rid not in local

    return [result[r] for r in sorted(result, key=priority)]


def ranked_candidates(root, urls):
    """Exclude only explicit, uncontradicted non-ranked evidence with valid SHA."""
    with open_store(root, download_only=True) as store:
        rows = store.db.execute('''SELECT m.replay_id,m.row_json,m.source_sha256,s.path
            FROM metadata m JOIN sources s ON s.sha256=m.source_sha256''').fetchall()
    wanted = {replay_id(url) for url in urls}
    modes = defaultdict(set)
    paths = defaultdict(dict)
    for rid, row, sha, path in rows:
        if rid in wanted:
            mode = json.loads(row).get('battle_type_id')
            # A metadata row describing only slots/rounds provides no mode.
            # It can neither contradict a mode nor validate another row's SHA.
            if mode is None:
                continue
            modes[rid].add(mode if type(mode) is int else None)
            paths[rid][sha] = path
    valid = {}
    excluded = set()
    for rid, values in modes.items():
        # 2 = Casual (saved BG4WE7GP8 and 6XDR5MXND pages show both the
        # battleTypeId and the visible mode), 3 = Battle Hub, 4 = Custom.
        if len(values) != 1 or not values.issubset({2, 3, 4}):
            continue
        for sha, path in paths[rid].items():
            if valid_source(valid, sha, path):
                excluded.add(rid)
                break
    return [url for url in urls if replay_id(url) not in excluded]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ranked', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--next-pages', action='store_true', help='Only same-character next pages')
    mode.add_argument('--players', action='store_true', help='Only known top-50 player listings')
    mode.add_argument('--character-players', action='store_true', help='Only matching top-50 player/character links')
    mode.add_argument('--ranked-only-candidates', action='store_true',
                      help='Skip explicit verified non-ranked replays, retaining unknowns and conflicts')
    args = parser.parse_args()
    root = args.ranked.resolve()
    pages = sorted((root/'listings').glob('*.html'),
                   key=lambda f: (not f.name.startswith(('character=32.', 'character=32&')), f.name))
    if not pages:
        parser.error('Expected local public HTML pages in ranked/listings')
    if args.next_pages:
        urls = browse_links(pages)
    elif args.players or args.character_players:
        urls = player_links(root, pages, character=args.character_players)
    else:
        urls = discover(pages, known_ranks(root))
        if args.ranked_only_candidates:
            urls = ranked_candidates(root, urls)
    for link in urls:
        print(link)


if __name__ == '__main__':
    main()
