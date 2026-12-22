from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.ranked_listings import discover


class ListingTests(unittest.TestCase):
    def test_watch_only_real_links_merged_by_id_and_prioritized(self):
        with TemporaryDirectory() as tmp:
            a, b = [Path(tmp)/name for name in ('a.html','b.html')]
            a.write_text("""
              <a data-slot="watch" href="/replays/a-vs-b-AAAAAAAAA"></a>
              <a href="/replays/browse?player=100&amp;character=32"></a>
              <a href="/replays/browse?player=202"></a>
              <a href="/replays/c-vs-d-BBBBBBBBB" data-slot="watch"></a>
              <a href="/replays/no-watch-CCCCCCCCC"></a>
              <a data-slot="watch" href="//evil.example/replays/a-DDDDDDDDD"></a>
              <a data-slot="watch" href="/replays/a%2Fb-EEEEEEEEE"></a>
            """)
            b.write_text('<a data-slot="watch" href="/replays/d-vs-c-BBBBBBBBB"></a>')
            self.assertEqual(discover([a,b], {'100'}), [
                'https://sfstats.app/replays/c-vs-d-BBBBBBBBB',
                'https://sfstats.app/replays/a-vs-b-AAAAAAAAA'])
