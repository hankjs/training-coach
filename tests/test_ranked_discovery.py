import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.ranked_discovery import select_urls, run


def url(account, character):
    return f'https://sfstats.app/replays/browse?player={account}&character={character}'


class RankedDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ranked = Path(self.tmp.name)
        self.folder = self.ranked / 'listings'
        self.folder.mkdir()
        self.coverage = {'characters': {
            'ingrid': {'player_coverage': {'1000000000': {'quota_remaining': 5},
                                          '1000000001': {'quota_remaining': 10},
                                          '1000000002': {'quota_remaining': 0}}},
            'ryu': {'player_coverage': {'2000000000': {'quota_remaining': 10}}}}}

    def test_interleaving_deduplication_and_receipts(self):
        first, second = url('1000000000', 32), url('1000000001', 32)
        ryu = url('2000000000', 1)
        urls = [first, second, first, url('1000000002', 32), ryu]
        self.assertEqual(select_urls(urls, self.folder, self.coverage), [first, ryu, second])
        (self.folder / 'character=32&player=1000000000.json').write_text('{}')
        self.assertEqual(select_urls(urls, self.folder, self.coverage), [second, ryu])

    def test_forbidden_stops_new_requests_and_keeps_others_deferred(self):
        import json
        (self.ranked / 'coverage.json').write_text(json.dumps(self.coverage))
        with patch('tools.ranked_discovery.fetch_listing', return_value={'status': 403}) as fetch:
            result = run(self.ranked, [url('1000000000', 32), url('2000000000', 1)], workers=1)
        self.assertEqual(result, {'403': 1, 'deferred': 1})
        self.assertEqual(fetch.call_count, 1)
