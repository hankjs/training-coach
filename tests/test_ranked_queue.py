"""Offline queue fixtures with actual relative replay hrefs and a read-only DB."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from tools import ranked_queue
from tools.ranked_queue import Candidate, build_queue, prioritize
from tools.ranked_store import RankedStore
from tools.ranked_fetch import DB_NAME, write_record
from tools.ranked_inventory import source_id
from tests.test_ranked_store import match, player, report


ANCHOR = 'ANCHOR001'
OTHER = 'OTHER0001'


def link(replay, slug='player-a-vs-player-b'):
    return '/replays/' + slug + '-' + replay


def url(replay, slug='player-a-vs-player-b'):
    return 'https://sfstats.app' + link(replay, slug)


def game(replay, *, availability='available', href=None, chars=(32, 10)):
    return {'replayId': replay, 'aCharacterId': chars[0], 'bCharacterId': chars[1],
            'rounds': 2, 'availability': availability, 'href': href if href is not None else link(replay)}


def group(games, *, mode=1, first=None, second=None):
    return {'battleTypeId': mode, 'a': first or player('1000000001', 32, 1),
            'b': second or player('1000000002', 10, 2), 'games': games}


class RankedQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db_path = self.root / DB_NAME
        self.store = RankedStore(self.db_path)
        self.addCleanup(self.store.close)

    def page(self, anchor, groups, *, ready=False):
        doc = {'sets': groups}
        if ready:
            doc['report'] = report(anchor)
        html = ('<link rel="canonical" href="' + url(anchor) + '">' +
                '<script>' + json.dumps(doc) + '</script>')
        path = self.root / (anchor + '.html')
        path.write_text(html)
        self.store.ingest_page(path, url(anchor))
        if ready:
            self.store.ingest_report(path, url(anchor))
        return path

    def test_only_exact_available_links_in_ranked_same_group(self):
        candidates = [game(ANCHOR), game(OTHER), game('OLD000001', availability='old'),
                      game('REQUEST01', availability='requestable'),
                      game('MISMATCH1', href=link('OTHER0002')),
                      game('EXTERNAL1', href='https://evil.example' + link('EXTERNAL1')),
                      game('TRAVERSE1', href='/replays/x%2Fy-TRAVERSE1'),
                      game('BARE00001', href='/replays/BARE00001'),
                      game('SWITCH001', chars=(8, 7))]
        self.page(ANCHOR, [group(candidates), group([game('UNREL0001'), game('UNREL0002')]),
                           group([game(ANCHOR), game('CASUAL001')], mode=2)])
        # The extra non-ranked anchor evidence conflicts with the ranked set;
        # neither set may establish a ranked anchor until the conflict clears.
        self.assertEqual(build_queue(self.root), [])
        self.page(ANCHOR, [group(candidates), group([game('UNREL0001'), game('UNREL0002')])])
        self.assertEqual(build_queue(self.root), [url(OTHER)])
        self.assertEqual(build_queue(self.root, character_ids=['32']), [url(OTHER)])
        self.assertEqual(build_queue(self.root, character_ids=['jp']), [])

    def test_skip_already_sampled_cached_failure_and_dedup_by_id(self):
        same_group = group([game(ANCHOR), game(OTHER), game('SAMPLED01'), game('FAILED001'), game('ANCHOR002')])
        self.page(ANCHOR, [same_group], ready=True)
        self.page('ANCHOR002', [same_group], ready=True)
        collected = self.root / 'collected.json'
        collected.write_text(json.dumps(report('SAMPLED01')))
        self.store.ingest_report(collected)
        cache = self.root / 'fetch-cache'
        cache.mkdir()
        write_record(cache / 'FAILED001.json', 'FAILED001', url('FAILED001', 'previous-name'),
                     'failed', reason='Unavailable report')
        # The queue reads the database and cache but cannot modify either.
        before = {p.name: source_id(p.read_bytes()) for p in self.root.iterdir() if p.is_file()}
        self.assertEqual(build_queue(self.root), [url(OTHER)])
        self.assertEqual({p.name: source_id(p.read_bytes()) for p in self.root.iterdir() if p.is_file()}, before)

    def test_unranked_anchor_and_conflicting_candidate_metadata_excluded(self):
        unranked = group([game(ANCHOR), game(OTHER)], first=player('1000000001', 32),
                         second=player('1000000002', 10))
        self.page(ANCHOR, [unranked], ready=True)
        cache = {}
        self.assertEqual(build_queue(self.root, parse_cache=cache), [])
        ladder = self.root / 'ranks.json'
        ladder.write_text(json.dumps({'fighterId': '1000000001',
                                     'ladderPositions': {'characters': [{'characterId': 32, 'rank': 2}]}}))
        self.store.ingest_ranking(ladder, 'https://sfstats.app/players/player-a-1000000001')
        self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
        contradictory = self.root / 'conflict.json'
        contradictory.write_text(json.dumps(match(OTHER, p1=player('1000000003', 32, 3))))
        self.store.ingest_page(contradictory, 'https://sfstats.app/best-matches')
        self.assertEqual(build_queue(self.root, parse_cache=cache), [])

    def test_parse_cache_avoids_redecode_but_hashes_and_filters_every_pass(self):
        anchor = self.page(ANCHOR, [group([game(ANCHOR), game(OTHER)])], ready=True).resolve()
        original = anchor.read_bytes()
        cache = {}
        with (patch.object(ranked_queue, 'read_local', wraps=ranked_queue.read_local) as read,
              patch.object(ranked_queue, 'parse_source', wraps=ranked_queue.parse_source) as parse):
            self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
            self.assertEqual([call.args[0] for call in read.call_args_list], [anchor])
            self.assertEqual(parse.call_count, 1)
            read.reset_mock()
            self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
            self.assertEqual([call.args[0] for call in read.call_args_list], [anchor])
            self.assertEqual(parse.call_count, 1)

            # A cached parse must never authenticate a changed source.
            anchor.write_text('<html></html>')
            self.assertEqual(build_queue(self.root, parse_cache=cache), [])
            anchor.write_bytes(original)
            self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
            self.assertEqual(parse.call_count, 1)

            # Availability is recomputed from all currently verified sources.
            blocked = self.page('ANCHOR002', [group([game('ANCHOR002'), game(OTHER, availability='old')])])
            self.assertEqual(build_queue(self.root, parse_cache=cache), [])
            self.assertEqual(parse.call_count, 2)
            blocked.unlink()
            self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
            self.assertEqual(parse.call_count, 2)

            # Omitting the caller's cache is the independent full-parse path.
            self.assertEqual(build_queue(self.root), [url(OTHER)])
            self.assertEqual(parse.call_count, 3)

    def test_preparse_snapshot_is_closed_and_warms_only_new_verified_sources(self):
        anchor = self.page(ANCHOR, [group([game(ANCHOR), game(OTHER)])], ready=True)
        original = anchor.read_bytes()
        changed = self.page('CHANGED01', [group([game('CHANGED01'), game(OTHER)])])
        changed.write_text('<html></html>')
        ladder = self.root / 'ranks.json'
        ladder.write_text(json.dumps({'fighterId': '1000000001',
                                     'ladderPositions': {'characters': [{'characterId': 32, 'rank': 2}]}}))
        self.store.ingest_ranking(ladder, 'https://sfstats.app/players/player-a-1000000001')
        cache = {}
        connections = []
        connect = sqlite3.connect
        read_local = ranked_queue.read_local

        def opened(*args, **kwargs):
            db = connect(*args, **kwargs)
            connections.append(db)
            return db

        def read(path):
            self.assertEqual(len(connections), 1)
            with self.assertRaises(sqlite3.ProgrammingError):
                connections[0].execute('SELECT 1')
            return read_local(path)

        before = self.db_path.read_bytes()
        with (patch.object(ranked_queue.sqlite3, 'connect', side_effect=opened),
              patch.object(ranked_queue, 'read_local', side_effect=read) as reader):
            self.assertEqual(ranked_queue.preparse_sources(self.root, cache), 1)
            self.assertEqual({call.args[0] for call in reader.call_args_list}, {anchor.resolve(), changed.resolve()})
        self.assertEqual(self.db_path.read_bytes(), before)
        self.assertEqual(set(cache), {source_id(original)})
        with patch.object(ranked_queue, 'parse_source', wraps=ranked_queue.parse_source) as parse:
            self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
            parse.assert_not_called()
            extra = self.page('ANCHOR002', [group([game('ANCHOR002'), game(OTHER, availability='old')])])
            self.assertEqual(ranked_queue.preparse_sources(self.root, cache), 1)
            self.assertEqual(set(cache), {source_id(original), source_id(extra.read_bytes())})
            parse.assert_called_once()
            self.assertEqual(ranked_queue.preparse_sources(self.root, cache), 0)
            self.assertEqual(build_queue(self.root, parse_cache=cache), [])
            extra.unlink()
            self.assertEqual(build_queue(self.root, parse_cache=cache), [url(OTHER)])
            anchor.write_text('<html></html>')
            self.assertEqual(build_queue(self.root, parse_cache=cache), [])
            parse.assert_called_once()

    def test_preparse_cancellation_before_snapshot_and_after_source_read(self):
        self.page(ANCHOR, [group([game(ANCHOR), game(OTHER)])])
        self.page('ANCHOR002', [group([game('ANCHOR002'), game(OTHER)])])
        cache = {}
        stop = Event()
        stop.set()
        with patch.object(ranked_queue.sqlite3, 'connect') as connect:
            self.assertEqual(ranked_queue.preparse_sources(self.root, cache, stop), 0)
            connect.assert_not_called()
        stop.clear()
        read_local = ranked_queue.read_local

        def cancel_after_read(path):
            payload = read_local(path)
            stop.set()
            return payload

        with (patch.object(ranked_queue, 'read_local', side_effect=cancel_after_read) as reader,
              patch.object(ranked_queue, 'parse_source', wraps=ranked_queue.parse_source) as parse):
            self.assertEqual(ranked_queue.preparse_sources(self.root, cache, stop), 0)
            reader.assert_called_once()
            parse.assert_not_called()
        self.assertEqual(cache, {})
        stop.clear()
        self.assertEqual(ranked_queue.preparse_sources(self.root, cache, stop), 2)
        self.assertEqual(len(cache), 2)

    def test_missing_or_changed_saved_source_cannot_seed_queue(self):
        raw_page = self.page(ANCHOR, [group([game(ANCHOR), game(OTHER)])])
        self.assertEqual(build_queue(self.root), [url(OTHER)])
        raw_page.write_text('<html></html>')
        self.assertEqual(build_queue(self.root), [])

    def test_conflicting_availability_and_queued_candidates_withheld(self):
        queued = game('QUEUED001')
        queued['queued'] = True
        partial = game(OTHER, availability='requestable')
        partial.pop('bCharacterId')
        self.page(ANCHOR, [group([game(ANCHOR), game(OTHER),
                                 queued, game('OTHER0002'), game('ANCHOR002'),
                                 game('MALFORM01', availability=[]), partial])])
        self.page('ANCHOR002', [group([game('ANCHOR002'), game('OTHER0002', availability='old')])])
        self.assertEqual(build_queue(self.root), [url('ANCHOR002')])

    def test_anchor_href_conflict_cannot_seed_queue(self):
        self.page(ANCHOR, [group([game(ANCHOR, href=link('OTHER0002')), game(OTHER)])])
        self.assertEqual(build_queue(self.root), [])

    def test_cached_page_missing_index_remains_eligible_for_offline_restore(self):
        self.page(ANCHOR, [group([game(ANCHOR), game(OTHER)])])
        cache = self.root / 'fetch-cache'
        pages = cache / 'pages'
        pages.mkdir(parents=True)
        payload = json.dumps(report(OTHER)).encode()
        sha = source_id(payload)
        (pages / (sha + '.html')).write_bytes(payload)
        write_record(cache / (OTHER + '.json'), OTHER, url(OTHER), 'page_cached', sha256=sha)
        self.assertEqual(build_queue(self.root), [url(OTHER)])

    def test_default_only_purchased_candidates_and_real_slug_dedup(self):
        new_hero = group([game(ANCHOR, chars=(33, 34)), game(OTHER, chars=(33, 34))],
                         first=player('1000000001', 33, 1), second=player('1000000002', 34, 2))
        self.page(ANCHOR, [new_hero])
        self.assertEqual(build_queue(self.root), [])
        self.assertEqual(build_queue(self.root, character_ids=[33]), [url(OTHER)])

    def test_gap_and_player_diversity_ordering(self):
        progress = {'characters': {'ingrid': {'qualified_source_matches': 295,
                                              'assigned_player_matches': {'11': 30}},
                                   'ken': {'qualified_source_matches': 0,
                                           'assigned_player_matches': {}}}}
        candidates = [Candidate('A', 'A', (), {'ingrid': {'11'}}),
                      Candidate('B', 'B', (), {'ingrid': {'12'}}),
                      Candidate('C', 'C', (), {'ken': {'21'}}),
                      Candidate('D', 'D', (), {'ken': {'21'}}),
                      Candidate('E', 'E', (), {'ken': {'22'}})]
        self.assertEqual([c.replay for c in prioritize(candidates, progress, order='gap', limit=3)], ['C', 'E', 'D'])
        self.assertEqual([c.replay for c in prioritize(candidates, progress, order='diversity')], ['C', 'E', 'B', 'D', 'A'])

    def test_cli_pure_urls_and_limit(self):
        self.page(ANCHOR, [group([game(ANCHOR), game(OTHER), game('OTHER0002')])])
        result = subprocess.run([sys.executable, '-m', 'tools.ranked_queue', str(self.root), '--limit', '1'],
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout, url(OTHER) + '\n')
        self.assertEqual(result.stderr, '')
        self.assertEqual(build_queue(self.root, limit=0), [])


if __name__ == '__main__':
    unittest.main()
