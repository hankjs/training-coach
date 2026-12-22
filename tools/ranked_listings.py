"""Find exact, published watch links in locally cached SF Stats browse pages.

A listing can prioritize known players or suggest new ones. Only a downloaded
report plus the ranked store's independent checks can qualify a match.
"""
import argparse
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
import re

from .ranked_fetch import DB_NAME, FetchFailure, replay_id
from .ranked_queue import PURCHASED_NAMES, ReadOnlyStore, ranked_keys


class WatchLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.players = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag != 'a':
            return
        anchor = dict(attrs)
        link = anchor.get('href') or ''
        player = re.fullmatch(r'/replays/browse\?player=([0-9]+)(?:&[^#]+)?', link)
        if player:
            self.players.append(player[1])
        if anchor.get('data-slot') != 'watch':
            return
        pair, self.players = self.players[-2:], []
        if not link.startswith('/replays/'):
            return
        url = 'https://sfstats.app' + link
        try:
            rid = replay_id(url)
        except FetchFailure:
            return
        self.rows.append((rid, url, pair))


def discover(pages, known):
    # Fighter IDs are for ordering only. The character played in this specific
    # match and the current ladder evidence are checked during report import.
    result = {}
    priorities = defaultdict(int)
    for page in pages:
        parser = WatchLinks()
        parser.feed(page.read_text(encoding='utf-8'))
        parser.close()
        for rid, url, players in parser.rows:
            result.setdefault(rid, url)
            priorities[rid] = max(priorities[rid], len(set(players) & known))
    return [result[r] for r in sorted(result, key=lambda rid: -priorities[rid])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ranked', type=Path)
    args = parser.parse_args()
    root = args.ranked.resolve()
    with ReadOnlyStore(root / DB_NAME) as store:
        known = {uid for uid, char in ranked_keys(store) if char in PURCHASED_NAMES}
    pages = sorted((root/'listings').glob('*.html'), key=lambda f: (f.name != 'character=32.html', f.name))
    if not pages:
        parser.error('Expected local public HTML pages in ranked/listings')
    for link in discover(pages, known):
        print(link)


if __name__ == '__main__':
    main()
