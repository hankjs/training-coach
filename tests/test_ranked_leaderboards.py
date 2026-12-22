"""Offline fixtures for explicit public leaderboard evidence and storage."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import ranked_leaderboards as leaderboard
from tools.ranked_inventory import source_id
from tools.ranked_store import RankedStore


class LeaderboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ranked = self.root / 'ranked'
        self.folder = self.ranked / 'public-leaderboards'
        self.folder.mkdir(parents=True)
        (self.root / 'derived').mkdir()
        roster = {'32': {'name': 'ingrid'}, '20': {'name': 'ehonda'},
                  '22': {'name': 'akuma'}, '26': {'name': 'mbison'}}
        (self.root / 'derived/roster.json').write_text(json.dumps({'characters': roster}))
        self.database = self.ranked / 'ranked.sqlite3'
        self.store = RankedStore(self.database)
        self.addCleanup(self.store.close)
        self.start = datetime.now(timezone.utc) - timedelta(seconds=10)
        self.observed = self.start - timedelta(hours=2)

    def doc(self, *, slug='ingrid', character='Ingrid', cid=32, page=1, stored=False):
        offset = (page - 1) * 20
        fighters = [{'rank': position, 'shortId': str(1000000000 + position),
                     'name': f'Player {position}', 'characterId': cid, 'character': character,
                     'characterTool': slug, 'mr': 2500 - position, 'lp': None if stored else 0,
                     'lastPlayAt': None if stored else (self.observed - timedelta(days=1)).isoformat(),
                     'profileHref': f'/players/player-{position}-{1000000000 + position}'}
                    for position in range(offset + 1, offset + 21)]
        board = {'mode': 'master', 'page': page, 'totalPages': 5, 'totalCount': 100,
                 'characterFilter': 4, 'character': slug, 'seasonType': None, 'fighters': fighters,
                 'fetchedAt': self.observed.isoformat(), 'stale': False}
        if stored:
            board.update(source='stored', movedSince=self.start.isoformat())
        return {'initialQuery': {'page': page, 'characterId': cid, 'country': None},
                'initialDemand': {'state': 'idle', 'freshness': 'fresh', 'availability': 'available',
                                  'hasSavedData': True, 'fetchedAt': self.observed.isoformat()},
                'initialData': board}

    def save(self, doc, *, slug='ingrid', page=1, stem=None, url=None, canonical=None, receipt_changes=None,
             completion=2, receipt_delay=1):
        url = url or 'https://sfstats.app/leaderboard?character=' + slug + (f'&page={page}' if page != 1 else '')
        expected = canonical or url
        path = self.folder / ((stem or f'{slug}-{page}') + '.html')
        html = f'<link rel="canonical" href="{expected}"><script>{json.dumps(doc)}</script>'.encode()
        path.write_bytes(html)
        complete = self.start.timestamp() + completion
        os.utime(path, (complete, complete))
        manifest = {'sha': source_id(html), 'source': 'index.html', 'status': 200, 'url': url,
                    'utc': self.start.isoformat()}
        manifest.update(receipt_changes or {})
        receipt = path.with_suffix('.json')
        receipt.write_text(json.dumps(manifest))
        saved = complete + receipt_delay
        os.utime(receipt, (saved, saved))
        return receipt

    def test_preview_ingest_exact_alias_and_explicit_ties(self):
        doc = self.doc(slug='honda', character='E. Honda', cid=20)
        rows = doc['initialData']['fighters']
        rows[1]['rank'], rows[1]['mr'] = rows[0]['rank'], rows[0]['mr']
        self.save(doc, slug='honda', stem='ehonda-1')
        self.save(self.doc(slug='gouki', character='Akuma', cid=22), slug='gouki')
        self.save(self.doc(slug='vega', character='M. Bison', cid=26), slug='vega')
        original_db = self.database.read_bytes()
        preview = leaderboard.inspect(self.root)
        self.assertEqual(preview['failed'], [])
        self.assertEqual(self.database.read_bytes(), original_db)
        self.assertEqual(len(preview['approved']), 3)
        honda = next(page for page in preview['approved'] if page['character'] == 'ehonda')
        self.assertEqual([row['rank'] for row in honda['top50'][:3]], [1, 1, 3])
        self.assertEqual(honda['observed_at'], self.observed.isoformat())
        result = leaderboard.inspect(self.root, ingest=True)
        self.assertEqual(result['failed'], [])
        self.assertEqual(result['rank_rows_inserted'], 60)
        self.assertEqual(leaderboard.inspect(self.root, ingest=True)['rank_rows_inserted'], 0)
        rows = self.store.db.execute('SELECT fighter_id,rank,observed_at,basis FROM rankings WHERE character="ehonda" ORDER BY fighter_id').fetchall()
        self.assertEqual(tuple(rows[1]), ('1000000002', 1, self.observed.isoformat(), leaderboard.BASIS))

    def test_stored_pages_never_qualify_and_page_three_keeps_explicit_top50(self):
        self.save(self.doc(page=1, stored=True), page=1)
        self.save(self.doc(page=2, stored=True), page=2)
        self.save(self.doc(page=3, stored=True), page=3)
        result = leaderboard.inspect(self.root, ingest=True)
        self.assertEqual(result['failed'], [])
        self.assertEqual(result['approved'], [])
        self.assertEqual([len(row['top50']) for row in result['pending_coverage']], [20, 20, 10])
        self.assertEqual(result['pending_coverage'][2]['top50'][-1]['rank'], 50)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)

    def test_cli_preview_and_exact_rank50_tie_skip_unpurchased(self):
        doc = self.doc(page=3)
        rows = doc['initialData']['fighters']
        rows[10]['rank'], rows[10]['mr'] = rows[9]['rank'], rows[9]['mr']
        self.save(doc, page=3)
        self.save(self.doc(slug='yasmine', character='Yasmine', cid=33), slug='yasmine')
        original = self.database.read_bytes()
        preview = subprocess.run([sys.executable, '-B', '-m', 'tools.ranked_leaderboards', str(self.root)],
                                 capture_output=True, text=True)
        self.assertEqual(preview.returncode, 1)
        result = json.loads(preview.stdout)
        self.assertEqual(len(result['failed']), 1)
        self.assertEqual(len(result['approved'][0]['top50']), 11)
        self.assertEqual([row['rank'] for row in result['approved'][0]['top50'][-2:]], [50, 50])
        self.assertEqual(self.database.read_bytes(), original)
        result = leaderboard.inspect(self.root, ingest=True)
        self.assertEqual(result['rank_rows_inserted'], 11)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings WHERE rank=50').fetchone()[0], 2)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings WHERE character="yasmine"').fetchone()[0], 0)

    def test_invalid_sources_isolate_and_never_index(self):
        for label, mutate, kwargs in (
                ('hash', lambda d: None, {'receipt_changes': {'sha': '0' * 64}}),
                ('canonical', lambda d: None, {'canonical': 'https://sfstats.app/leaderboard'}),
                ('filter', lambda d: d['initialQuery'].update(country=85), {}),
                ('board filter', lambda d: d['initialData'].update(country=85), {}),
                ('url filter', lambda d: None, {'url': 'https://sfstats.app/leaderboard?character=ingrid&country=85'}),
                ('stale', lambda d: d['initialData'].update(stale=True), {}),
                ('future', lambda d: d['initialData'].update(fetchedAt=(self.start + timedelta(days=1)).isoformat()), {}),
                ('player', lambda d: d['initialData']['fighters'][0].update(profileHref='/players/bad-9999999999'), {}),
                ('escaping', lambda d: d['initialData']['fighters'][0].update(profileHref='/players/a%2Fb-1000000001'), {}),
                ('fake tie', lambda d: d['initialData']['fighters'][1].update(rank=1), {}),
                ('duplicate', lambda d: d['initialData']['fighters'].__setitem__(1, d['initialData']['fighters'][0]), {}),
                ('source disguised', lambda d: d['initialData']['fighters'][0].update(lp=None), {}),
                ('page', lambda d: d['initialData'].update(page=2), {}),
                ('overflow', lambda d: d['initialData'].update(fetchedAt='9999-12-31T23:59:59-23:59'), {}),
                ('mtime order', lambda d: None, {'receipt_delay': -1}),
                ('duration', lambda d: None, {'completion': 31}),
        ):
            with self.subTest(label=label):
                doc = self.doc()
                mutate(doc)
                self.save(doc, **kwargs)
                result = leaderboard.inspect(self.root, ingest=True)
                self.assertEqual(len(result['failed']), 1)
                self.assertEqual(result['rank_rows_inserted'], 0)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)

    def test_conflicting_pages_and_unverified_boundary_ties(self):
        doc = self.doc(page=2)
        doc['initialData']['fighters'][0].update(rank=20)
        self.save(doc, page=2)
        preview = leaderboard.inspect(self.root)
        self.assertEqual(len(preview['pending_coverage']), 1)
        self.assertEqual(preview['failed'], [])
        first = self.doc()
        first['initialData']['fighters'][-1]['mr'] = doc['initialData']['fighters'][0]['mr']
        self.save(first)
        self.assertEqual(len(leaderboard.inspect(self.root)['approved']), 2)
        doc['initialData']['fighters'][0]['rank'] = 21
        self.save(doc, page=2)
        self.assertEqual(len(leaderboard.inspect(self.root)['failed']), 2)
        duplicate = dict(first['initialData']['fighters'][-1])
        duplicate['rank'] = 20
        doc['initialData']['fighters'][0] = duplicate
        self.save(doc, page=2)
        preview = leaderboard.inspect(self.root, ingest=True)
        self.assertEqual(len(preview['failed']), 2)
        self.assertEqual(preview['rank_rows_inserted'], 0)

    def test_ingest_revalidates_receipt_and_original_inside_transaction(self):
        receipt = self.save(self.doc())
        verify = leaderboard.verify_page
        calls = 0

        def changed(path, roster):
            nonlocal calls
            calls += 1
            if calls == 2:
                receipt.with_suffix('.html').write_text('<html>changed</html>')
            return verify(path, roster)

        with patch.object(leaderboard, 'verify_page', side_effect=changed):
            result = leaderboard.inspect(self.root, ingest=True)
        self.assertEqual(calls, 2)
        self.assertEqual(result['rank_rows_inserted'], 0)
        self.assertEqual(len(result['failed']), 1)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)

    def test_failed_preceding_page_cannot_support_boundary_tie_ingestion(self):
        first = self.doc()
        second = self.doc(page=2)
        second['initialData']['fighters'][0].update(rank=20, mr=first['initialData']['fighters'][-1]['mr'])
        receipt = self.save(first)
        self.save(second, page=2)
        verify = leaderboard.verify_page
        calls = 0

        def changed(path, roster):
            nonlocal calls
            calls += 1
            if calls == 3:
                receipt.with_suffix('.html').write_text('<html>changed</html>')
            return verify(path, roster)

        with patch.object(leaderboard, 'verify_page', side_effect=changed):
            result = leaderboard.inspect(self.root, ingest=True)
        self.assertEqual(result['rank_rows_inserted'], 0)
        self.assertEqual(len(result['failed']), 1)
        self.assertEqual(len(result['pending_coverage']), 1)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM rankings').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
