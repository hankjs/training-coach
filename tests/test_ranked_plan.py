"""Offline-only fixtures for the per-player round-robin replay planner."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import ranked_plan, ranked_queue
from tools.ranked_fetch import DB_NAME, write_record
from tools.ranked_store import RankedStore, SFSTATS_CHARACTERS
from tests.test_ranked_queue import game, group, url, link
from tests.test_ranked_store import match, player, report, URL


A, B, C, D = ('1000000001', '1000000002', '1000000003', '1000000004')


def card(rid, first=(A, 32), second=(B, 10), slug='direct', local=False):
    def side(uid, cid):
        return (f'<span role="img" aria-label="{SFSTATS_CHARACTERS[cid]}"></span>'
                f'<a href="/replays/browse?player={uid}&amp;character=32"></a>')
    badge = 'Local copy · expires in 3 days' if local else ''
    return (f'<li>{side(*first)}{side(*second)}<span>{badge}</span>'
            f'<a data-slot="watch" href="{link(rid, slug)}">Watch</a></li>')


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'ranked'
        self.root.mkdir()
        self.pages = self.root / 'listings'
        self.pages.mkdir()
        self.cache = self.root / 'fetch-cache'
        self.cache.mkdir()
        self.store = RankedStore(self.root / DB_NAME)
        self.addCleanup(self.store.close)

    def plan(self, **kwargs):
        return ranked_plan.build_plan(self.root, **kwargs)

    def file(self, filename, obj):
        path = self.root / filename
        path.write_text(json.dumps(obj))
        return path

    def listing(self, cards, name='browse', canonical=None):
        canonical = canonical or ('https://sfstats.app/replays/browse' +
                                  ('?' + name if name != 'browse' else ''))
        (self.pages / (name + '.html')).write_text(f'<link rel="canonical" href="{canonical}">' + cards)

    def ladder(self, uid, cid=32, rank=1):
        path = self.file(f'ladder-{uid}-{cid}.json', {'fighterId': uid,
                         'ladderPositions': {'characters': [{'characterId': cid, 'rank': rank}]}})
        self.store.ingest_ranking(path, 'https://sfstats.app/players/player-' + uid)
        return path

    def metadata(self, rid, first=(A, 32), second=(B, 10), mode=1):
        path = self.file(rid + '.json', match(rid, player(*first), player(*second), mode=mode))
        self.store.ingest_page(path, URL)
        return path

    def sibling(self, anchor, others):
        doc = group([game(anchor)] + others)
        html = f'<link rel="canonical" href="{url(anchor)}"><script>{json.dumps(doc)}</script>'
        path = self.root / (anchor + '.html')
        path.write_text(html)
        self.store.ingest_page(path, url(anchor))
        return path

    def test_rotates_characters_players_reserves_both_sides_and_deduplicates(self):
        for uid, cid in [(A, 32), (B, 10), (C, 32), (D, 1)]:
            self.ladder(uid, cid)
        self.metadata('ZZZZZZZZZ')
        self.listing(card('AAAAAAAAA', (A, 32), (B, 1)) +
                     card('BBBBBBBBB', (C, 32), (D, 10)) +
                     card('CCCCCCCCC', (D, 1), (B, 1)) +
                     card('DDDDDDDDD', (B, 10), (A, 1)) +
                     card('ZZZZZZZZZ') + card('ZZZZZZZZZ', (B, 10), (A, 32), 'alias'))
        plan = self.plan()
        self.assertEqual([row['replay_id'] for row in plan],
                         ['ZZZZZZZZZ', 'CCCCCCCCC', 'BBBBBBBBB', 'DDDDDDDDD', 'AAAAAAAAA'])
        self.assertEqual(plan[0]['assignments'], {'ingrid': A, 'ken': B})
        self.assertEqual(plan[1]['assignments'], {'ryu': D})
        self.assertEqual(plan[2]['assignments'], {'ingrid': C})
        self.assertIs(plan[0]['ranked'], True)
        self.assertIsNone(plan[1]['ranked'])
        self.assertEqual(self.plan(limit=2), plan[:2])
        self.assertEqual(self.plan(limit=0), [])
        self.assertNotIn('ZZZZZZZZZ', {r['replay_id'] for r in self.plan(exclude={'ZZZZZZZZZ'})})
        for value in (-1, True, 1.5):
            with self.assertRaises(ValueError):
                self.plan(limit=value)

    def test_existing_quota_and_mirror_no_more_than_one_game_per_character(self):
        self.ladder(A)
        self.ladder(C)
        for i in range(9):
            rid = f'PLAY{i:05}'
            self.metadata(rid)
            self.store.ingest_report(self.file('report-' + rid, report(rid)), URL)
        self.listing(''.join(
            card(f'MIRROR{i:03}', (A, 32), (C, 32)) for i in range(26)))
        plan = self.plan()
        self.assertEqual(len(plan), 11)
        self.assertEqual(len({row['replay_id'] for row in plan}), 11)
        self.assertTrue(all(set(row['assignments']) == {'ingrid'} for row in plan))
        self.assertEqual(Counter(row['assignments']['ingrid'] for row in plan), {A: 1, C: 10})

    def test_augmenting_mirror_turns_reassign_planned_games_only(self):
        progress = {'characters': {'ingrid': {'quota_fighter_ids': [A, B, C],
                                              'assigned_player_matches': {A: 9, B: 9, C: 9}}}}
        pairs = [('AAAA00001', A, B), ('BBBB00001', B, C), ('CCCC00001', A, B)]
        links = [(ranked_plan.Link(rid, url(rid), ((left, 32), (right, 32)), True), True)
                 for rid, left, right in pairs]
        plan = ranked_plan.interleave(links, progress, None)
        self.assertEqual([row['replay_id'] for row in plan], [rid for rid, _, _ in pairs])
        self.assertEqual([row['assignments'] for row in plan],
                         [{'ingrid': A}, {'ingrid': C}, {'ingrid': B}])
        self.assertEqual(progress['characters']['ingrid']['assigned_player_matches'], {A: 9, B: 9, C: 9})

    def test_one_at_a_time_balances_from_official_counts_unlimited_starts_ingrid(self):
        entries = {f'INGRID00{i}': (A, 32) for i in range(1, 4)}
        entries.update(RYU000001=(D, 1), KEN000001=(B, 10))
        other = ('1234567890', 3)
        for uid, cid in set(entries.values()):
            self.ladder(uid, cid)
        self.listing(''.join(card(rid, pair, other) for rid, pair in entries.items()))
        sent = []
        for _ in range(3):
            row, = self.plan(limit=1)
            rid = row['replay_id']
            sent.append(rid)
            self.metadata(rid, entries[rid], other)
            self.store.ingest_report(self.file('raw-' + rid, report(rid, (entries[rid][1], 3))), URL)
            self.assertEqual(self.plan()[0]['assignments'], {'ingrid': A})
        self.assertEqual(sent, ['INGRID001', 'RYU000001', 'KEN000001'])

    def test_actual_existing_mirror_can_move_without_losing_any_reports(self):
        self.ladder(A)
        self.ladder(C)
        for i, uid in enumerate((A, C)):
            for n in range(9):
                rid = f'FIXED{i}{n:03}'
                self.metadata(rid, (uid, 32))
                self.store.ingest_report(self.file('raw-' + rid, report(rid)), URL)
        self.metadata('MIRROR001', (A, 32), (C, 32))
        self.store.ingest_report(self.file('raw-MIRROR001', report('MIRROR001', (32, 32))), URL)
        before = self.store.progress(['ingrid'])
        self.assertEqual(before['characters']['ingrid']['assigned_player_matches'], {A: 10, C: 9})
        self.listing(card('ONLYA0001') + card('ONLYA0002'))
        plan = self.plan()
        self.assertEqual([row['assignments'] for row in plan], [{'ingrid': A}])
        self.assertEqual(self.store.progress(['ingrid']), before)
        rid = plan[0]['replay_id']
        self.metadata(rid)
        self.store.ingest_report(self.file('raw-' + rid, report(rid)), URL)
        after = self.store.progress(['ingrid'])
        self.assertEqual(after['characters']['ingrid']['assigned_player_matches'], {A: 10, C: 10})
        self.assertEqual(after['unique_quota_selected_replays'], 20)
        self.assertEqual(next(r['assigned_fighter_id'] for r in after['qualified_character_references']
                              if r['replay_id'] == 'MIRROR001'), C)
        self.assertEqual(self.plan(), [])

    def test_report_only_metadata_vetoes_conflicting_listing_and_nonranked(self):
        self.ladder(A)
        self.ladder(C)
        paths = []
        for i, uid in enumerate((A, C), 1):
            anchor = f'ANCHOR00{i}'
            sets = [group([game(anchor), game('CONFLICT1')], first=player(uid, 32, 1))]
            if i == 1:
                sets += [group([game('OTHER0001'), game('UNRELATED')])]
            doc = {'sets': sets, 'report': report(anchor)}
            path = self.root / (anchor + '.html')
            path.write_text(f'<link rel="canonical" href="{url(anchor)}"><script>{json.dumps(doc)}</script>')
            self.store.ingest_report(path, url(anchor))
            paths.append(path)
        anchor = 'ANCHOR003'
        doc = {'sets': [group([game(anchor), game('CASUAL001')], mode=2)], 'report': report(anchor)}
        path = self.root / (anchor + '.html')
        path.write_text(f'<link rel="canonical" href="{url(anchor)}"><script>{json.dumps(doc)}</script>')
        self.store.ingest_report(path, url(anchor))
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM metadata').fetchone()[0], 0)
        self.listing(card('CONFLICT1') + card('CASUAL001') + card('UNRELATED'))
        cache = {}
        plan = self.plan(parse_cache=cache)
        self.assertEqual([row['replay_id'] for row in plan], ['UNRELATED'])
        self.assertIsNone(plan[0]['ranked'])
        paths[1].write_text('changed')
        self.assertEqual([r['replay_id'] for r in self.plan(parse_cache=cache)], ['CONFLICT1', 'UNRELATED'])

    def test_caps_each_player_and_character_even_when_more_players_have_rank_evidence(self):
        cards = []
        for i in range(53):
            uid = str(3000000000 + i)
            self.ladder(uid, 32, 1 + i % 50)
            cards.extend(card(f'F{i:04}{j:04}', (uid, 32)) for j in range(12))
        self.listing(''.join(cards))
        plan = self.plan()
        counts = Counter(row['assignments']['ingrid'] for row in plan)
        self.assertEqual((len(plan), len(counts), set(counts.values())), (500, 50, {10}))
        self.assertEqual(len({r['assignments']['ingrid'] for r in plan[:50]}), 50)

    def test_listing_and_same_set_agree_only_once_no_blocked_or_cached_resurrection(self):
        anchor = 'ANCHOR001'
        ids = ('AVAILABLE', 'FAILED001', 'PARTIAL01', 'CACHED001', 'PENDING01', 'BLOCKED01',
               'QUEUED001', 'CONFLICT1', 'MIRRORED1')
        self.sibling(anchor, [game(rid) for rid in ids])
        self.sibling('ANCHOR002', [game('BLOCKED01', availability='restricted'),
                                   dict(game('QUEUED001'), queued=True)])
        write_record(self.cache/'FAILED001.json', 'FAILED001', url('FAILED001'), 'failed', reason='gone')
        write_record(self.cache/'CACHED001.json', 'CACHED001', url('CACHED001'), 'page_cached', sha256='0'*64)
        (self.cache / 'PENDING01.pending').write_text('{}')
        self.store.ingest_report(self.file('partial.json', dict(report('PARTIAL01'), truncated=True)), URL)
        self.listing(''.join(card(rid) for rid in (anchor,) + ids)
                     + card('CONFLICT1', (A, 1)))
        self.metadata('MIRRORED1', (A, 32), (B, 32))
        self.assertEqual(self.plan(), [{'replay_id': 'AVAILABLE', 'url': url('AVAILABLE'),
                                       'ranked': True, 'assignments': {'ingrid': A, 'ken': B},
                                       'source': 'same_set'}])

    def test_no_guessing_unavailable_ranks_player_ids_or_modes(self):
        self.ladder(A)
        self.ladder(C, 32, 51)
        self.ladder(D, 33)
        self.listing(card('UNOWNED01', (D, 33)) + card('UNRANKED1', (C, 32)) +
                     card('WRONGCHAR', (A, 10)) + card('INVALID01', (A, 32), ('bad', 10)) +
                     card('AMBIGUOUS', (A, 32), (A, 10)) + card('CONFLICT1') +
                     card('CONFLICT1', (B, 32), (A, 10)) +
                     card('CONFLICT2') + card('CANDIDATE') +
                     '<a data-slot="watch" href="/replays/bare-UNBOUND01">Watch</a>' +
                     ''.join(card(f'NONRANK0{i}') for i in (2, 3, 4, 9)))
        for i in (2, 3, 4, 9):
            self.metadata(f'NONRANK0{i}', mode=i)
        self.metadata('CONFLICT2', (A, 32), (C, 10))
        plan = self.plan()
        self.assertEqual([row['replay_id'] for row in plan], ['CANDIDATE'])
        self.assertEqual(plan[0]['url'], url('CANDIDATE', 'direct'))
        self.assertIsNone(plan[0]['ranked'])

    def test_cache_reuses_only_parsing_and_revalidates_source_and_listing(self):
        rank = self.ladder(A)
        self.listing(card('UNKNOWN01'))
        cache = {}
        with patch.object(ranked_plan, 'Listing', wraps=ranked_plan.Listing) as parse:
            first = self.plan(parse_cache=cache)
            self.assertEqual(len(first), 1)
            self.assertEqual(self.plan(parse_cache=cache), first)
            self.assertEqual(parse.call_count, 1)
            self.listing(card('UNKNOWN02'))
            self.assertEqual(self.plan(parse_cache=cache)[0]['replay_id'], 'UNKNOWN02')
            self.assertEqual(parse.call_count, 2)
            rank.write_text('{}')
            self.assertEqual(self.plan(parse_cache=cache), [])
            self.ladder(A)
            with self.store.db:
                self.store.db.execute("UPDATE rankings SET basis='old-marked-outdated'")
            self.assertEqual(self.plan(parse_cache=cache), [])
        self.sibling('ANCHOR003', [game('SAMESET01')])
        ranked_queue.preparse_sources(self.root, cache)
        with patch.object(ranked_queue, 'parse_source', side_effect=AssertionError('redecoded')):
            self.assertEqual(len(self.plan(parse_cache=cache)), 2)
        (self.root / 'ANCHOR003.html').unlink()
        self.assertEqual(self.plan(parse_cache=cache), [])

    def test_verified_listing_scope_roster_changes_and_opposite_side_filters(self):
        self.ladder(A)
        self.ladder(B, 10)
        self.listing(card('GOOD00001'), 'character=32&page=2')
        self.listing(card('MIXED0001'), 'player=' + B + '&character=32')
        self.listing(card('OTHER0001'), 'character=10')
        self.listing(card('UNOWNED01'), 'character=33')
        self.listing(card('MISMATCH1'), 'character=1')
        self.listing(card('FOREIGN01'), 'character=32',
                     canonical='https://wrong.example/replays/browse?character=32')
        self.listing(card('WRONGPAGE'), 'character=32&page=3',
                     canonical='https://sfstats.app/replays/browse?character=32&page=4')
        self.listing(card('TWOCANONS') + '<link rel="canonical" href="https://sfstats.app/replays/browse">')
        (self.pages / 'character=32&page=5.html').write_text(card('NOCANON01'))
        derived = self.root.parent / 'derived'
        derived.mkdir()
        roster = derived / 'roster.json'
        roster.write_text(json.dumps({'characters': {'32': {'name': 'Ingrid'}}}))
        cache = {}
        first = self.plan(parse_cache=cache)
        self.assertEqual([row['replay_id'] for row in first], ['GOOD00001', 'MIXED0001'])
        self.assertEqual([row['assignments'] for row in first], [{'ingrid': A}, {'ingrid': A}])
        roster.write_text(json.dumps({'characters': {'10': {'name': 'Ken'}}}))
        changed = self.plan(parse_cache=cache)
        self.assertEqual([row['replay_id'] for row in changed], ['OTHER0001'])
        self.assertEqual(changed[0]['assignments'], {'ken': B})

    def test_preview_cli_read_only_and_no_reader_held_during_source_checks(self):
        self.ladder(A)
        self.listing(card('UNKNOWN01'))
        database = self.root / DB_NAME
        with self.store.db:
            self.store.db.execute('CREATE TABLE ranked_tracks(payload BLOB)')
            self.store.db.execute('INSERT INTO ranked_tracks VALUES (zeroblob(1024))')
        with ranked_plan.Snapshot(database, {}) as snapshot:
            self.assertIsNone(snapshot.db.execute(
                "SELECT name FROM sqlite_master WHERE name='ranked_tracks'").fetchone())
        before = database.read_bytes()
        original = ranked_queue.read_local

        def read(path):
            with closing(sqlite3.connect(database, timeout=.05)) as writer:
                writer.execute('BEGIN EXCLUSIVE')
                writer.rollback()
            return original(path)

        with patch.object(ranked_queue, 'read_local', side_effect=read) as check:
            expected = self.plan()
            self.assertTrue(check.called)
        run = subprocess.run([sys.executable, '-B', '-m', 'tools.ranked_plan', str(self.root), '--limit', '1'],
                             capture_output=True, text=True, timeout=15, check=True)
        self.assertEqual(json.loads(run.stdout), expected)
        self.assertEqual(database.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
