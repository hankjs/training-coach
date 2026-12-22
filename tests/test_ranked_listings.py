import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.ranked_fetch import DB_NAME
from tools.ranked_listings import WatchLinks, browse_key, browse_links, discover, known_ranks
from tools.ranked_store import RankedStore
from tests.test_ranked_store import match


class ListingTests(unittest.TestCase):
    def test_watch_only_real_links_merged_by_id_and_prioritized(self):
        with TemporaryDirectory() as tmp:
            a, b = [Path(tmp)/name for name in ('a.html','b.html')]
            a.write_text("""
              <a data-slot="watch" href="/replays/a-vs-b-AAAAAAAAA"></a>
              <li><span role="img" aria-label="Ingrid"></span>
              <a href="/replays/browse?player=1000000001&amp;character=32"></a>
              <span role="img" aria-label="Luke"></span>
              <a href="/replays/browse?player=1000000002"></a>
              <a href="/replays/c-vs-d-BBBBBBBBB" data-slot="watch"></a></li>
              <a href="/replays/no-watch-CCCCCCCCC"></a>
              <a data-slot="watch" href="//evil.example/replays/a-DDDDDDDDD"></a>
              <a data-slot="watch" href="/replays/a%2Fb-EEEEEEEEE"></a>
            """)
            b.write_text('<a data-slot="watch" href="/replays/d-vs-c-BBBBBBBBB"></a>')
            self.assertEqual(discover([a,b], {('1000000001', 'ingrid')}), [
                'https://sfstats.app/replays/c-vs-d-BBBBBBBBB',
                'https://sfstats.app/replays/a-vs-b-AAAAAAAAA'])

    def entries(self, html):
        parser = WatchLinks()
        parser.feed(html)
        parser.close()
        return list(parser.entries())

    CARD = """
        <li><span role="img" aria-label="Ingrid"></span><template id="P:89"></template>
        <span role="img" aria-label="Luke"></span><template id="P:8a"></template>
        <span>Local copy · expires in 5 days</span>
        <a data-slot="watch" href="/replays/mahoraga-vs-ren-GGCXMXAQM">Watch</a></li>"""
    FIRST = """
        <div hidden id="S:89"><a href="/replays/browse?player=1811724515&amp;character=32">Mahoraga</a></div>
        <script>$RS("S:89","P:89")</script>"""
    SECOND = """
        <div hidden id="S:8a"><a href="/replays/browse?player=4280184023&amp;character=32">_REN_</a></div>
        <script>$RS("S:8a","P:8a")</script>"""

    def test_streamed_links_match_their_own_slots_not_query_character_or_adjoining_watch(self):
        other = '<article><a data-slot="watch" href="/replays/other-AAAAAAAAA"></a></article>'
        first, second = self.entries(self.CARD + self.SECOND + self.FIRST + other)
        self.assertEqual(first[2], (('1811724515', 'ingrid'), ('4280184023', 'luke')))
        self.assertTrue(first[3])
        self.assertEqual(second[2], ())
        self.assertFalse(second[3])

    def test_unbound_duplicate_or_ambiguous_rows_keep_the_watch_but_do_not_guess_players(self):
        for bad in ('', self.SECOND + self.SECOND, self.SECOND.replace('P:8a', 'P:89'),
                    self.SECOND.replace('4280184023', '1811724515'),
                    self.SECOND.replace('4280184023', '4280184023&amp;player=1811724515'),
                    self.SECOND.replace('$RS', 'notAnAssignment'), self.SECOND + '<template id="P:89"></template>'):
            entry, = self.entries(self.CARD + self.FIRST + bad)
            self.assertEqual(entry[0], 'GGCXMXAQM')
            self.assertFalse(entry[2], bad)
        bare, = self.entries(self.FIRST + self.SECOND + '<a data-slot="watch" href="/replays/x-AAAAAAAAA"></a>')
        self.assertFalse(bare[2])

    def test_priority_role_correct_then_local_and_conflicting_assignments_are_not_credited(self):
        with TemporaryDirectory() as tmp:
            page = Path(tmp)/'one.html'
            page.write_text('<a data-slot="watch" href="/replays/x-AAAAAAAAA"></a>' +
                            self.CARD + self.FIRST + self.SECOND)
            urls = discover([page], set())
            self.assertTrue(urls[0].endswith('GGCXMXAQM'))
            page.write_text(page.read_text().replace('Local copy · expires in 5 days', 'On YouTube'))
            self.assertTrue(discover([page], {('4280184023', 'ingrid')})[0].endswith('AAAAAAAAA'))
            self.assertTrue(discover([page], {('4280184023', 'luke')})[0].endswith('GGCXMXAQM'))
            other = Path(tmp)/'two.html'
            other.write_text(page.read_text().replace('4280184023', '4280184024'))
            self.assertTrue(discover([page, other], {('4280184023', 'luke')})[0].endswith('AAAAAAAAA'))


class BrowseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / 'listings'
        self.folder.mkdir()
        self.base = 'https://sfstats.app/replays/browse'

    def page(self, filename, query, *links):
        path = self.folder / (filename + '.html')
        path.write_text('<link rel="canonical" href="' + self.base + query + '">' +
                        ''.join('<a href="' + link + '">link</a>' for link in links))
        return path

    def run_cli(self, *args):
        result = subprocess.run([sys.executable, '-B', '-m', 'tools.ranked_listings', str(self.root), *args],
                                capture_output=True, check=True, text=True)
        self.assertEqual(result.stderr, '')
        return result.stdout.splitlines()

    def ranks(self, uid, cid, rank):
        path = self.root / (uid + '.json')
        path.write_text(json.dumps({'fighterId': uid, 'ladderPositions': {
            'characters': [{'characterId': cid, 'rank': rank}]}}))
        with RankedStore(self.root / DB_NAME) as store:
            store.ingest_ranking(path, 'https://sfstats.app/players/player-' + uid)
        return path

    def test_adjacent_only_same_character_with_exact_escaped_link(self):
        valid = '/replays/browse?character=32&amp;page=2'
        page = self.page('character=32', '?character=32', valid, valid,
                         '/replays/browse?character=1&page=2',
                         '/replays/browse?character=32&page=3',
                         '/replays/browse?character=32&page=1',
                         '/replays/browse?character=32&rank=master&page=2',
                         '/replays/browse?character=32&page=02')
        self.page('other', '?character=1', self.base + '?page=2&character=1')
        self.assertEqual(browse_links([page]), [self.base + '?character=32&page=2'])
        self.assertEqual(self.run_cli('--next-pages'),
                         [self.base + '?character=32&page=2', self.base + '?page=2&character=1'])
        self.assertFalse((self.root / DB_NAME).exists())

    def test_skip_existing_by_canonical_or_query_and_follow_actual_next_anchor(self):
        self.page('first', '?character=32', '/replays/browse?character=32&page=2')
        self.page('downloaded', '?page=2&character=32', '/replays/browse?character=32&page=1',
                  '/replays/browse?character=32&page=3')
        self.assertEqual(self.run_cli('--next-pages'), [self.base + '?character=32&page=3'])
        (self.folder / 'character=32&page=3.html').write_text('partial')
        self.assertEqual(self.run_cli('--next-pages'), [])

    def test_unpurchased_mixed_or_foreign_source_and_no_invented_page(self):
        for query in ('?character=33', '?character=23', '?character=2&rank=master',
                      '?character=1&player=1000000001'):
            self.page(query[1:], query, '/replays/browse' + query + '&page=2')
        page = self.page('foreign', '?character=32', '/replays/browse?character=32&page=2')
        page.write_text(page.read_text().replace('https://sfstats.app/', 'https://other.example/'))
        absent = self.page('no-link', '?character=32')
        absent.write_text(absent.read_text() + '<script>"/replays/browse?character=32&page=2"</script>')
        self.assertEqual(self.run_cli('--next-pages'), [])

    def test_only_real_pure_player_anchors_on_allowed_origin(self):
        uid = '1000000001'
        pure = '/replays/browse?player=' + uid
        for invalid in ('//sfstats.app' + pure, 'http://sfstats.app' + pure,
                        'https://sfstats.app.example' + pure, 'https://sfstats.app@other.example' + pure,
                        pure + '#fragment', pure + '&', pure + '&character=33',
                        pure + '&player=' + uid, pure + '&rank=master', pure + '&page=2',
                        pure + '%26page=2', pure + ' ', pure + '0',
                        '/replays/browse?page=2&player=' + uid, '/replays//browse?player=' + uid,
                        '/replays/browse?pla%79er=' + uid):
            self.assertIsNone(browse_key(invalid), invalid)
        self.ranks(uid, 32, 50)
        self.page('browse', '', pure, pure, self.base + '?player=' + uid, pure + '&character=32')
        self.assertEqual(self.run_cli('--players'), [self.base + '?player=' + uid])
        self.page('downloaded', '?player=' + uid)
        self.assertEqual(self.run_cli('--players'), [])

    def test_character_player_requires_correct_character_order_independent_no_extra_filters(self):
        uid = '2327682411'
        self.ranks(uid, 32, 1)
        self.ranks('1000000001', 10, 1)
        direct = '/replays/browse?player=' + uid + '&amp;character=32'
        reverse = '/replays/browse?character=32&amp;player=' + uid
        self.page('character=32&page=2', '?character=32&page=2', reverse, direct,
                  direct.replace(uid, '1000000001'), direct.replace('=32', '=10'),
                  direct + '&page=2', direct + '&rank=master', direct + '&character=32',
                  reverse + '&player=' + uid, reverse + '#extra')
        self.assertEqual(self.run_cli('--players'), [])
        self.assertEqual(self.run_cli('--character-players'), [self.base + '?character=32&player=' + uid])
        self.page('downloaded', '?player=' + uid + '&character=32')
        self.assertEqual(self.run_cli('--character-players'), [])

    def test_stale_unowned_or_changed_ranking_never_qualifies(self):
        ids = [str(1000000000 + i) for i in range(6)]
        self.page('browse', '', *['/replays/browse?player=' + uid for uid in ids])
        self.ranks(ids[0], 32, 50)
        self.ranks(ids[1], 32, 51)
        self.ranks(ids[2], 33, 1)
        self.ranks(ids[3], 10, 1).write_text('{}')
        self.ranks(ids[4], 10, 1)
        with RankedStore(self.root / DB_NAME) as store, store.db:
            store.db.execute("UPDATE rankings SET basis='table-marked-outdated' WHERE fighter_id=?", (ids[4],))
        before = (self.root / DB_NAME).read_bytes()
        self.assertEqual(self.run_cli('--players'), [self.base + '?player=' + ids[0]])
        self.assertEqual((self.root / DB_NAME).read_bytes(), before)

    def test_no_read_lock_during_raw_hash_validation_and_default_watch_mode(self):
        uid = '1000000001'
        self.ranks(uid, 32, 1)
        self.ranks('1000000002', 10, 1)

        def check_lock(path):
            db = sqlite3.connect(self.root / DB_NAME, timeout=0)
            try:
                db.execute('BEGIN EXCLUSIVE')
                db.rollback()
            finally:
                db.close()
            return path.read_bytes()

        with patch('tools.ranked_listings.read_local', side_effect=check_lock) as read:
            self.assertEqual(known_ranks(self.root, {uid}), {(uid, 'ingrid')})
            self.assertEqual(read.call_count, 1)
        self.page('browse', '').write_text('<a data-slot="watch" href="/replays/x-AAAAAAAAA"></a>')
        self.assertEqual(self.run_cli(), ['https://sfstats.app/replays/x-AAAAAAAAA'])

    def test_ranked_filter_skips_only_hash_verified_uncontested_known_nonranked(self):
        modes = [(2,), (3,), (4, None), (1,), (), (1, 4), (3, 2), (None,), (99,), (4, None)]
        urls = ['https://sfstats.app/replays/x-REPLAY00' + str(i) for i in range(len(modes))]
        self.page('browse', '').write_text(''.join(
            '<a data-slot="watch" href="' + url[len('https://sfstats.app'):] + '"></a>' for url in urls))
        with RankedStore(self.root / DB_NAME) as store:
            for i, group in enumerate(modes):
                for mode in group:
                    rid = urls[i][-9:]
                    path = self.root / (rid + '-' + str(mode) + '.json')
                    path.write_text(json.dumps(match(rid, mode=mode)))
                    store.ingest_page(path, urls[i])
                    if i == 9 and mode == 4:
                        path.write_text('{}')
        self.assertEqual(self.run_cli(), urls)
        self.assertEqual(self.run_cli('--ranked-only-candidates'), urls[3:])
