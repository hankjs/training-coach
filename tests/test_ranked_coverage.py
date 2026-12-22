"""Offline coverage checks without querying or mutating a live archive."""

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

from tools import ranked_store
from tools.ranked_coverage import coverage
from tools.ranked_fetch import DB_NAME
from tools.ranked_store import RankedStore
from tests.test_ranked_store import match, player, report


class CoverageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'ranked').mkdir()
        (self.root / 'derived').mkdir()
        roster = {'32': {'name': 'ingrid'}, '10': {'name': 'ken'}, '1': {'name': 'ryu'}}
        (self.root / 'derived/roster.json').write_text(json.dumps({'characters': roster}))
        self.database = self.root / 'ranked' / DB_NAME
        self.store = RankedStore(self.database)
        self.addCleanup(self.store.close)

    def save(self, name, value):
        file = self.root / name
        file.write_text(json.dumps(value))
        return file

    def add(self, replay, p1, p2, *, mode=1, partial=False, characters=None, metadata=True):
        if metadata:
            self.store.ingest_page(self.save(replay + '-metadata.json', match(replay, p1, p2, mode=mode)),
                                   'https://sfstats.app/best-matches')
        raw = report(replay, characters or (p1['characterId'], p2['characterId']))
        if partial:
            raw['timeline']['truncated'] = True
        path = self.save(replay + '-report.json', raw)
        self.store.ingest_report(path, f'https://sfstats.app/replays/{replay}')
        return path

    def test_raw_ranked_identity_top50_and_official_layers_distinct(self):
        ingrid = player('1000000001', 32, 1)
        ken = player('1000000002', 10, 2)
        other_ken = player('1000000003', 10)
        other_ingrid = player('1000000004', 32, 5)
        self.add('DOUBLE001', ingrid, ken)
        self.add('PARTIAL01', ingrid, other_ken, partial=True)
        self.add('MIRROR001', ingrid, other_ingrid)
        self.add('CASUAL001', ingrid, ken, mode=2)
        self.add('UNKNOWN01', ingrid, ken, metadata=False)
        self.add('CONFLCT01', ingrid, ken, characters=(32, 1))
        self.add('WRONG0001', player(ingrid['fighterId'], 10), player('1000000005', 1))
        self.add('CHANGED01', ingrid, ken).write_text('{}')
        self.add('UNOWNED01', player('1000000006', 33), player('1000000007', 34))

        result = coverage(self.root)
        self.assertTrue(result['source_hashes_checked'])
        ic = result['characters']['ingrid']
        self.assertEqual(ic['valid_report_appearances'], 6)
        self.assertEqual(ic['partial_report_appearances'], 1)
        self.assertEqual(ic['ranked_mode_verified_appearances'], 4)
        self.assertEqual(ic['ranked_identity_verified_appearances'], 3)
        self.assertEqual(ic['top50_ranked_report_appearances'], 3)
        self.assertEqual(ic['top50_ranked_distinct_players'], 2)
        self.assertEqual(ic['qualified_source_matches'], 2)
        self.assertEqual(ic['player_coverage']['1000000001']['top50_ranked_report_appearances'], 3)
        self.assertEqual(ic['player_coverage']['1000000004']['top50_ranked_report_appearances'], 1)
        kc = result['characters']['ken']
        self.assertEqual(kc['valid_report_appearances'], 5)
        self.assertEqual(kc['ranked_mode_verified_appearances'], 3)
        self.assertEqual(kc['top50_ranked_report_appearances'], 1)
        self.assertEqual(kc['qualified_source_matches'], 1)
        self.assertNotIn(ingrid['fighterId'], kc['player_coverage'])
        self.assertEqual(result['characters']['ryu']['top50_ranked_report_appearances'], 0)
        self.assertEqual(result['unique_replays']['valid_reports_all_characters'], 8)
        self.assertEqual(result['unique_replays']['valid_reports_with_purchased_character'], 7)
        self.assertEqual(result['unique_replays']['top50_ranked_reports'], 3)
        self.assertEqual(result['unique_replays']['quota_assigned_matches'], 2)
        self.assertNotIn('yasmine', result['characters'])

    def test_source_hashes_shared_and_snapshot_reader_released_before_io(self):
        self.add('FIRST0001', player('1000000001', 32, 1), player('1000000002', 10, 1))
        seen = Counter()
        original = ranked_store.read_local

        def read(path):
            with closing(sqlite3.connect(self.database, timeout=0)) as db:
                db.execute('BEGIN EXCLUSIVE')
                db.rollback()
            seen[path] += 1
            return original(path)

        before = self.database.read_bytes()
        with patch.object(ranked_store, 'read_local', side_effect=read):
            self.assertEqual(coverage(self.root)['unique_replays']['quota_assigned_matches'], 1)
        self.assertEqual(list(seen.values()), [1, 1])
        self.assertEqual(self.database.read_bytes(), before)

    def test_snapshot_excludes_commits_made_during_source_hashing(self):
        p1, p2 = player('1000000001', 32, 1), player('1000000002', 10, 1)
        self.add('FIRST0001', p1, p2)
        original = ranked_store.read_local
        new_commit = False

        def read(path):
            nonlocal new_commit
            if not new_commit:
                new_commit = True
                with patch.object(ranked_store, 'read_local', original):
                    self.add('LATE00001', p1, p2)
            return original(path)

        with patch.object(ranked_store, 'read_local', side_effect=read):
            self.assertEqual(coverage(self.root)['unique_replays']['quota_assigned_matches'], 1)
        self.assertTrue(new_commit)
        self.assertEqual(coverage(self.root)['unique_replays']['quota_assigned_matches'], 2)

    def test_conflicting_original_retains_raw_appearance_only(self):
        replay = 'CONFLICT1'
        self.add(replay, player('1000000001', 32, 1), player('1000000002', 10, 2))
        other = report(replay)
        other['timeline']['players'][0]['actions'][0][1] = 999
        path = self.save('other-report.json', other)
        self.store.ingest_report(path, f'https://sfstats.app/replays/{replay}')
        result = coverage(self.root)['characters']['ingrid']
        self.assertEqual(result['valid_report_appearances'], 1)
        self.assertEqual(result['conflicting_report_appearances'], 1)
        self.assertEqual(result['ranked_mode_verified_appearances'], 1)
        self.assertEqual(result['ranked_identity_verified_appearances'], 0)
        self.assertEqual(result['top50_ranked_report_appearances'], 0)
        self.assertEqual(result['qualified_source_matches'], 0)

    def test_official_per_player_quota_and_verified_excess(self):
        ingrid = player('1000000001', 32, 1)
        for index in range(12):
            self.add(f'QUOTA{index:04d}', ingrid, player(str(1000000100 + index), 10))
        no_games = self.save('zero-games-rank.json', player('1000000009', 32, 2))
        self.store.ingest_ranking(no_games, 'https://sfstats.app/players/zero-1000000009')
        coverage_result = coverage(self.root)
        self.assertEqual(coverage_result['quota_player_limit'], 50)
        self.assertEqual(coverage_result['quota_matches_per_player'], 10)
        result = coverage_result['characters']['ingrid']
        self.assertEqual(result['valid_report_appearances'], 12)
        self.assertEqual(result['top50_ranked_report_appearances'], 12)
        self.assertEqual(result['verified_source_matches'], 12)
        self.assertEqual(result['qualified_source_matches'], 10)
        self.assertEqual(result['over_quota_source_matches'], 2)
        selected = result['player_coverage']['1000000001']
        self.assertEqual(selected['verified_source_matches'], 12)
        self.assertEqual(selected['assigned_quota_matches'], 10)
        self.assertEqual(selected['quota_remaining'], 0)
        empty = result['player_coverage']['1000000009']
        self.assertTrue(empty['quota_selected'])
        self.assertEqual(empty['verified_source_matches'], 0)
        self.assertEqual(empty['assigned_quota_matches'], 0)
        self.assertEqual(empty['quota_remaining'], 10)
        self.assertEqual(coverage_result['unique_replays']['verified_source_matches'], 12)
        self.assertEqual(coverage_result['unique_replays']['quota_assigned_matches'], 10)
        self.assertEqual(coverage_result['unique_replays']['verified_matches_excluded_by_quota'], 2)

    def test_cli_reports_zeroes_and_keeps_database_read_only(self):
        before = self.database.read_bytes()
        process = subprocess.run([sys.executable, '-B', '-m', 'tools.ranked_coverage', str(self.root)],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(process.stderr, '')
        result = json.loads(process.stdout)
        self.assertEqual(result['characters']['ingrid']['valid_report_appearances'], 0)
        self.assertEqual(result['characters']['ingrid']['qualified_source_matches'], 0)
        self.assertEqual(result['unique_replays']['quota_assigned_matches'], 0)
        self.assertEqual(self.database.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
