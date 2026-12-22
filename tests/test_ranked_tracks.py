import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Lock, get_ident
import unittest
from unittest.mock import patch
import zlib

from tools import ranked_tracks
from tools.ranked_tracks import materialize, RankedStore, refresh
if __package__:
    from .test_ranked_store import match, player, report, URL
else:
    from test_ranked_store import match, player, report, URL


class TracksTest(unittest.TestCase):
    def test_mirror_only_assigned_account_enters_training_references(self):
        with tempfile.TemporaryDirectory() as tmp, RankedStore(Path(tmp)/'index.db') as store:
            page, raw = Path(tmp)/'matches.json', Path(tmp)/'report.json'
            page.write_text(json.dumps(match('FIRST', player('1000000001', 32, 1),
                                               player('1000000002', 32, 2))))
            raw.write_text(json.dumps(report('FIRST', (32, 32))))
            store.ingest_page(page, URL)
            store.ingest_report(raw, URL)
            ref, = materialize(store, ['ingrid'])['qualified_character_references']
            self.assertEqual(len(ref['participant_source_sides']), 2)
            uid = ref['assigned_fighter_id']
            saved, = store.db.execute('SELECT player_sides_json FROM ranked_refs')
            self.assertEqual(json.loads(saved[0]), {uid: ref['participant_source_sides'][uid]})

    def test_shared_cache_repair_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp, RankedStore(Path(tmp)/'index.db') as store:
            page, raw = Path(tmp)/'matches.json', Path(tmp)/'report.json'
            page.write_text(json.dumps(match()))
            raw.write_text(json.dumps(report()))
            store.ingest_page(page, URL)
            store.ingest_report(raw, URL)
            names = ['ingrid', 'ken']
            self.assertEqual(materialize(store, names)['unique_stored_tracks'], 1)
            self.assertEqual(store.db.execute('SELECT count(*) FROM ranked_refs').fetchone()[0], 2)
            with patch('tools.import_sfstats.import_bytes', side_effect=AssertionError):
                materialize(store, names)
            with store.db:
                store.db.execute("UPDATE ranked_tracks SET observations_zlib=x'00'")
            materialize(store, names)
            payload = store.db.execute('SELECT observations_zlib FROM ranked_tracks').fetchone()[0]
            doc = json.loads(zlib.decompress(payload))
            self.assertEqual(doc['observations']['timeline']['source'], report()['timeline'])
            self.assertFalse(doc['evidence']['auto_execution_allowed'])
            with store.db:
                store.db.execute('UPDATE sources SET url=? WHERE path=?', (URL+'?tab=match', str(raw.resolve())))
            materialize(store, names)
            blob = store.db.execute('SELECT observations_zlib FROM ranked_tracks').fetchone()[0]
            self.assertEqual(json.loads(zlib.decompress(blob))['source']['url'], URL)
            with store.db:
                store.db.execute('UPDATE sources SET url=NULL WHERE path=?', (str(raw.resolve()),))
            materialize(store, names)
            blob = store.db.execute('SELECT observations_zlib FROM ranked_tracks').fetchone()[0]
            self.assertIsNone(json.loads(zlib.decompress(blob))['source']['url'])
            raw.unlink()
            self.assertEqual(materialize(store, names)['unique_stored_tracks'], 0)
            self.assertEqual(store.db.execute('SELECT count(*) FROM ranked_refs').fetchone()[0], 0)
            self.assertEqual(store.db.execute('SELECT count(*) FROM reports').fetchone()[0], 1)

    def test_parallel_sha_matches_serial_and_reads_each_relevant_source_once(self):
        with tempfile.TemporaryDirectory() as tmp, RankedStore(Path(tmp)/'index.db') as store:
            root = Path(tmp)

            def write(name, value):
                path = root / name
                path.write_text(json.dumps(value))
                return path

            # One source participates in metadata, rankings and reports.
            shared = write('shared.json', [match(), report()])
            store.ingest_page(shared, URL)
            store.ingest_report(shared, URL)
            broken_page = write('changed.json', match('CHANGED01'))
            missing_report = write('missing.json', report('MISSING01'))
            missing_page = write('missing-page.json', match('MISSING01'))
            changed_report = write('changed-report.json', report('CHANGED01'))
            for page in (broken_page, missing_page):
                store.ingest_page(page, URL)
            for raw in (missing_report, changed_report):
                store.ingest_report(raw, URL)
            broken_page.write_text('{}')
            missing_report.unlink()
            unused = write('candidate.json', {'replayId': 'UNKNOWN01'})
            store.ingest_page(unused, URL)
            rank_only = write('ranks.json', {'fighterId': '1000000003',
                       'ladderPositions': {'characters': [{'characterId': 32, 'rank': 2}]}})
            store.ingest_ranking(rank_only, URL)
            names = ['ingrid', 'ken']
            expected = materialize(store, names)
            self.assertEqual(expected['unique_stored_tracks'], 1)
            self.assertEqual(expected['unique_replays_by_status'], {'missing_or_conflicting_mode': 2,
                             'missing_or_changed_report': 1, 'qualified_source': 1})
            tracks = [tuple(row) for row in store.db.execute('SELECT * FROM ranked_tracks ORDER BY replay_id')]
            refs = [tuple(row) for row in store.db.execute('SELECT * FROM ranked_refs ORDER BY character,replay_id')]
            # The first refresh produced the valid track. The second should
            # read each distinct source once even across metadata/ranks/reports.
            reader = ranked_tracks.read_local
            main_thread = get_ident()
            lock, gate = Lock(), Event()
            paths, queries = [], []
            active = peak = 0

            def read(path):
                nonlocal active, peak
                self.assertNotEqual(get_ident(), main_thread)
                with lock:
                    paths.append(path)
                    active += 1
                    peak = max(peak, active)
                    if active >= 2:
                        gate.set()
                try:
                    self.assertTrue(gate.wait(5))
                    return reader(path)
                finally:
                    with lock:
                        active -= 1

            store.db.set_trace_callback(queries.append)
            try:
                with patch.object(ranked_tracks, 'read_local', read):
                    actual = materialize(store, names, sha_workers=4)
            finally:
                store.db.set_trace_callback(None)
            self.assertEqual(actual, expected)
            self.assertCountEqual(paths, [path.resolve() for path in
                                  (shared, broken_page, missing_page, missing_report, changed_report, rank_only)])
            self.assertGreaterEqual(peak, 2)
            self.assertLessEqual(peak, 4)
            self.assertEqual(sum('SELECT sha256,path,url,received_utc FROM sources' in query
                                 for query in queries), 1)
            self.assertFalse(any('SELECT path FROM sources WHERE sha256=' in query for query in queries))
            self.assertEqual([tuple(row) for row in store.db.execute('SELECT * FROM ranked_tracks ORDER BY replay_id')], tracks)
            self.assertEqual([tuple(row) for row in store.db.execute('SELECT * FROM ranked_refs ORDER BY character,replay_id')], refs)
            shared.write_text('{}')
            serial = materialize(store, names)
            self.assertEqual(serial['unique_stored_tracks'], 0)
            self.assertEqual(materialize(store, names, sha_workers=2), serial)

    def test_parallel_sha_rechecks_changed_source_before_export_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp, RankedStore(Path(tmp)/'index.db') as store:
            root = Path(tmp)
            page, raw = root/'page.json', root/'report.json'
            page.write_text(json.dumps(match()))
            raw.write_text(json.dumps(report()))
            store.ingest_page(page, URL)
            store.ingest_report(raw, URL)
            reader = ranked_tracks.read_local
            main_thread = get_ident()

            def changed_after_hash(path):
                payload = reader(path)
                if path == raw.resolve() and get_ident() != main_thread:
                    path.write_text('{}')
                return payload

            with patch.object(ranked_tracks, 'read_local', changed_after_hash), self.assertRaisesRegex(
                    ValueError, 'Source changed during export'):
                materialize(store, ['ingrid', 'ken'], sha_workers=2)
            self.assertEqual(store.db.execute('SELECT count(*) FROM ranked_tracks').fetchone()[0], 0)
            self.assertEqual(store.db.execute('SELECT count(*) FROM ranked_refs').fetchone()[0], 0)
            self.assertFalse(store.db.in_transaction)

    def test_sha_workers_validation(self):
        with tempfile.TemporaryDirectory() as tmp, RankedStore(Path(tmp)/'index.db') as store:
            for workers in (0, 5, True, 2.0):
                with self.subTest(workers=workers), self.assertRaises(ValueError):
                    materialize(store, ['ingrid'], sha_workers=workers)
            self.assertIsNone(store.db.execute("SELECT name FROM sqlite_master WHERE name='ranked_tracks'").fetchone())

    def test_one_refresh_for_both_controls_and_invalidated_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'ranked').mkdir()
            (root/'derived').mkdir()
            (root/'derived/roster.json').write_text(json.dumps({'characters': {
                '32': {'name': 'ingrid'}, '10': {'name': 'ken'}}}))
            page, raw = root/'matches.json', root/'report.json'
            page.write_text(json.dumps(match()))
            raw.write_text(json.dumps(report()))
            with RankedStore(root/'ranked/ranked.sqlite3') as store:
                store.ingest_page(page, URL)
                store.ingest_report(raw, URL)
            snapshot = refresh(root)
            self.assertEqual(snapshot['controls']['unique_tracks'], 1)
            self.assertEqual(snapshot['controls']['source_sides'], 2)
            self.assertEqual(len(snapshot['qualified_character_references']), 2)
            before = (root/'ranked/progress.json').read_bytes()
            timings = {}
            self.assertEqual(refresh(root, timings=timings, sha_workers=3), snapshot)
            stages = {'lock_wait_seconds', 'store_open_seconds', 'materialize_setup_seconds',
                      'progress_verify_seconds', 'track_update_seconds', 'track_commit_seconds',
                      'controls_seconds', 'publish_seconds'}
            self.assertEqual(set(timings), stages)
            self.assertTrue(all(value >= 0 for value in timings.values()))
            self.assertEqual((root/'ranked/progress.json').read_bytes(), before)
            cli = [sys.executable, '-B', '-m', 'tools.ranked_tracks', str(root)]
            ordinary = subprocess.run(cli, capture_output=True, text=True, check=True, timeout=10)
            timed = subprocess.run(cli + ['--timings', '--sha-workers', '2'],
                                   capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(timed.stdout, ordinary.stdout)
            self.assertEqual(ordinary.stderr, '')
            self.assertEqual(set(json.loads(timed.stderr)), stages)
            self.assertEqual((root/'ranked/progress.json').read_bytes(), before)
            raw.unlink()
            self.assertEqual(refresh(root)['controls']['unique_tracks'], 0)
            self.assertEqual(json.loads((root/'ranked/progress.json').read_bytes())['unique_stored_tracks'], 0)
