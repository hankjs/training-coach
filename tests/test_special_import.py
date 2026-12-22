from contextlib import closing, redirect_stdout
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from tools import motion_index, special_import
from tools.archive_io import digest
from tests.test_special_trials import trial

BUILD = 'fixture-build'


def capture(name='ingrid-904', wait=16):
    data = trial(name, wait)
    for i, frame in enumerate(data['frames']):
        frame.update(build_label=BUILD, battle_instance='instance', round=1,
                     segment_key='segment', source_frame=100+i, frame=i,
                     recording_playing=False, objects={'known': True, 'count': 0},
                     context={'mode': 2, 'training_verified': True,
                              'network_checked': True, 'network_battle': False})
        for side, p in enumerate(frame['players']):
            p.update(style='modern' if side == 0 else 'classic',
                     facing_right=side == 0, y=0, action_frame=0,
                     state_name='ATCK' if p['action_id'] != 1 else 'FOOTWORK',
                     hp=1000, drive=60000, super=0, hitstop=0, hitstun=0,
                     blockstun=0, boxes={'complete': True, 'errors': 0,
                                         'source': 'collision_infos', 'hurt': [], 'strike': []})
    return data


def movement():
    data = capture()
    steps = [(0, 16)] + [step for _, block in motion_index.BLOCKS for step in block]
    total = sum(n for _, n in steps)
    data['trial'] = {'kind': 'motion', 'wait': 16, 'total': total,
                     'steps': [{'relative_mask': k, 'frames': n} for k, n in steps]}
    frames = []
    for i, (_, _, mask) in enumerate(motion_index.schedule(data['trial'])):
        first = data['frames'][0]
        players = [dict(player, input_relative=mask if side == 1 else 0)
                   for side, player in enumerate(first['players'])]
        frames.append(dict(first, frame=i, source_frame=100+i, paused=i==0, players=players))
    data['frames'] = frames
    return data


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name).resolve()
        self.root, self.spool = folder/'archive', folder/'spool'
        self.raw, self.derived = self.root/'raw', self.root/'derived'
        for directory in (self.raw, self.derived, self.spool):
            directory.mkdir(parents=True)
        self.write(self.derived/'roster.json', {'build': BUILD, 'action_entries': 0,
                   'characters': {'10': {'name': 'ken'}, '32': {'name': 'ingrid'}}})
        self.write(self.derived/'adviser-replay.json', {'records': []})
        for name in ('whiff', 'defense', 'block', 'impact', 'approach'):
            self.write(self.derived/(name+'-trials.json'), {'trials': [], 'pairs': []})
        self.write(self.derived/'lesson_profiles.json', {'reach': []})
        self.write(self.derived/'geometry.json', {'build': BUILD, 'file': 'geometry-aaaa.sqlite3'})
        with closing(sqlite3.connect(self.root/'evidence.sqlite3')) as db:
            db.execute('CREATE TABLE actions(fighter,style,action,sha,build)')
        with closing(sqlite3.connect(self.root/'geometry-aaaa.sqlite3')) as db:
            db.executescript('CREATE TABLE shapes(id,boxes); CREATE TABLE frames(sha,action,lo,end_exclusive,shape,role);')
        with redirect_stdout(io.StringIO()):
            for module in special_import.STAGES:
                module.run(self.root)

    def write(self, path, value):
        path.write_text(json.dumps(value), encoding='utf-8')

    def add(self, file='special-123-456.json', wait=16, data=None):
        source = self.spool/file
        self.write(source, capture(wait=wait) if data is None else data)
        return source

    def run_import(self, save=False, spools=None, force_full=False):
        with redirect_stdout(io.StringIO()):
            return special_import.import_special(self.root, spools or [self.spool], apply=save, force_full=force_full)

    def indexed(self):
        meta = json.loads((self.derived/'motion-index.json').read_bytes())
        with closing(special_import.readonly(self.root/meta['file'])) as db:
            return db.execute('SELECT sha,file FROM captures WHERE kind=\'special\' ORDER BY file').fetchall()

    def test_inspect_publish_reuse_and_duplicate_alias(self):
        source = self.add()
        path = self.raw/source.name
        self.assertTrue(self.run_import()['needs_rebuild'])
        self.assertFalse(path.exists())
        self.assertFalse((self.root/'.special-import.lock').exists())
        report = self.run_import(True)
        self.assertTrue(report['published'])
        self.assertEqual(report['new_files'], [source.name])
        self.assertTrue(path.samefile(source))
        self.assertEqual(self.indexed(), [(digest(source.read_bytes()), source.name)])
        self.assertTrue((self.derived/special_import.COMMITTED).exists())
        self.assertFalse((self.derived/special_import.PENDING).exists())
        self.assertFalse(list(self.root.glob('.special-import-*')))
        alias = self.spool/'special-123-457.json'
        alias.write_bytes(source.read_bytes())
        with patch.object(motion_index, 'run', side_effect=AssertionError('unexpected recomputation')):
            report = self.run_import(True)
        self.assertFalse(report['needs_rebuild'])
        self.assertFalse(report['published'])
        self.assertEqual(report['duplicate_content_aliases'], [alias.name])
        self.assertFalse((self.raw/alias.name).exists())

    def test_retry_after_link_before_index(self):
        source = self.add()
        with patch.object(motion_index, 'run', side_effect=RuntimeError('interruption')):
            with self.assertRaisesRegex(RuntimeError, 'interruption'):
                self.run_import(True)
        self.assertTrue((self.raw/source.name).samefile(source))
        self.assertTrue((self.derived/special_import.PENDING).exists())
        self.assertEqual(self.indexed(), [])
        report = self.run_import()
        self.assertEqual(report['new_files'], [])
        self.assertEqual(report['unindexed_sha256'], [digest(source.read_bytes())])
        self.assertTrue(self.run_import(True)['published'])
        self.assertEqual(len(self.indexed()), 1)

    def test_legacy_complete_archive_caches_without_rebuilding(self):
        source = self.add()
        target = self.raw/source.name
        target.hardlink_to(source)
        with redirect_stdout(io.StringIO()):
            for module in special_import.STAGES:
                module.run(self.root)
        with patch.object(motion_index, 'run', side_effect=AssertionError('unexpected recomputation')):
            self.assertFalse(self.run_import(True)['published'])
        marker = json.loads((self.derived/special_import.COMMITTED).read_bytes())
        self.assertNotIn('pipeline_version', marker)
        self.assertEqual(marker['files'][source.name]['sha256'], digest(source.read_bytes()))
        hash_file = special_import.hash_file

        def check_cached(path):
            self.assertNotEqual(path, target)
            return hash_file(path)

        with patch.object(special_import, 'hash_file', side_effect=check_cached):
            self.assertFalse(self.run_import()['needs_rebuild'])

    def test_retry_after_partial_publication(self):
        source = self.add()
        actual_replace = special_import.os.replace

        def fail_motion_meta(src, dst):
            if Path(dst) == self.derived/'motion-index.json':
                raise RuntimeError('interruption during publication')
            actual_replace(src, dst)

        with patch.object(special_import.os, 'replace', side_effect=fail_motion_meta):
            with self.assertRaisesRegex(RuntimeError, 'during publication'):
                self.run_import(True)
        self.assertTrue((self.derived/special_import.PENDING).exists())
        self.assertEqual(self.indexed(), [])
        report = self.run_import()
        self.assertTrue(report['needs_rebuild'])
        self.assertTrue(report['pending_publication'])
        self.assertEqual(report['new_files'], [])
        self.assertTrue(self.run_import(True)['published'])
        self.assertEqual(self.indexed(), [(digest(source.read_bytes()), source.name)])
        self.assertFalse(self.run_import()['needs_rebuild'])

    def test_reject_conflicting_or_invalid_source_before_link(self):
        source = self.add()
        other = self.spool.parent/'other'
        other.mkdir()
        self.write(other/source.name, capture(wait=33))
        with self.assertRaisesRegex(ValueError, 'Conflicting originals'):
            self.run_import(True, [self.spool, other])
        self.assertEqual(list(self.raw.iterdir()), [])
        broken = capture()
        broken['frames'][0]['context']['network_battle'] = True
        self.write(source, broken)
        with self.assertRaisesRegex(ValueError, 'not local'):
            self.run_import(True)
        self.assertFalse((self.derived/special_import.PENDING).exists())
        self.assertEqual(list(self.raw.iterdir()), [])

    def test_reject_symlink_source_and_destination(self):
        source = self.add()
        alias = self.spool/'special-123-457.json'
        alias.symlink_to(source)
        with self.assertRaisesRegex(ValueError, 'regular file'):
            self.run_import(True)
        alias.unlink()
        target = self.derived/'special-audit.csv'
        outside = self.spool/'external.csv'
        outside.write_text('keep me')
        target.unlink()
        target.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, 'Unsafe derived destination'):
            self.run_import(True)
        self.assertEqual(outside.read_text(), 'keep me')
        self.assertTrue(target.is_symlink())
        self.assertTrue((self.derived/special_import.PENDING).exists())

    def test_active_wal_snapshot_uses_new_generation(self):
        self.add()
        meta = json.loads((self.derived/'motion-index.json').read_bytes())
        old = self.root/meta['file']
        with closing(sqlite3.connect(old)) as db:
            self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
            db.execute('PRAGMA wal_autocheckpoint=0')
            db.execute('CREATE TABLE wal_fixture(marker)')
            db.execute('INSERT INTO wal_fixture VALUES(42)')
            db.commit()
            self.assertTrue(Path(str(old)+'-wal').exists())
            report = self.run_import(True)
            self.assertNotEqual(report['published_database'], old.name)
            self.assertEqual(db.execute('SELECT marker FROM wal_fixture').fetchone(), (42,))
            with closing(special_import.readonly(self.root/report['published_database'])) as published:
                self.assertIsNone(published.execute("SELECT 1 FROM sqlite_master WHERE name='wal_fixture'").fetchone())
                self.assertEqual(published.execute('SELECT count(*) FROM commands').fetchone(), (1,))
            self.assertEqual(len(self.indexed()), 1)
        self.assertFalse(self.run_import()['needs_rebuild'])

    def test_generation_retention_reference_and_active_reader(self):
        base = json.loads((self.derived/'motion-index.json').read_bytes())['file']
        self.add()
        first = self.run_import(True)['published_database']
        with closing(special_import.readonly(self.root/first)) as reader:
            reader.execute('BEGIN')
            self.assertEqual(reader.execute('SELECT count(*) FROM commands').fetchone(), (1,))
            self.add('special-123-457.json', wait=33)
            second = self.run_import(True)['published_database']
            self.add('special-123-458.json', data=capture('ingrid-906'))
            third = self.run_import(True)['published_database']
            self.assertTrue((self.root/first).exists())
            self.assertEqual(reader.execute('SELECT count(*) FROM commands').fetchone(), (1,))
            self.assertEqual(len(self.indexed()), 3)
            self.assertEqual(len({first, second, third}), 3)
        reference = self.derived/'independent-audit.json'
        self.write(reference, {'motion_index': {'file': first}})
        self.assertFalse(self.run_import(True)['published'])
        self.assertTrue((self.root/first).exists())
        reference.unlink()
        self.assertEqual(self.run_import(True)['pruned_generations'], [first])
        self.assertFalse((self.root/first).exists())
        self.assertTrue((self.root/second).exists())
        self.assertTrue((self.root/third).exists())
        self.assertTrue((self.root/base).exists())
        # The independent motion-index entry point still uses and updates its
        # canonical filename from all archived captures.
        with redirect_stdout(io.StringIO()):
            motion_index.run(self.root)
        self.assertEqual(len(self.indexed()), 3)
        self.assertEqual(json.loads((self.derived/'motion-index.json').read_bytes())['file'], base)
        self.assertTrue(self.run_import()['needs_rebuild'])
        self.assertTrue(self.run_import(True)['published'])
        self.assertFalse(self.run_import()['needs_rebuild'])

    def test_verified_append_never_reads_unchanged_old_raw(self):
        motion = self.raw/'motion-100-1.json'
        self.write(motion, movement())
        source = self.add()
        self.assertEqual(self.run_import(True)['rebuild_mode'], 'full')
        raw = self.raw/source.name
        old_state = {path: special_import.fingerprint(path) for path in (raw, motion)}
        source2 = self.add('special-123-457.json', wait=33)
        self.assertEqual(self.run_import()['rebuild_mode'], 'incremental')
        hash_file = special_import.hash_file

        def reject_old(path):
            self.assertNotIn(path, old_state)
            return hash_file(path)

        with patch.object(special_import, 'hash_file', side_effect=reject_old), \
                patch.object(motion_index, 'run', side_effect=AssertionError('full scan')):
            report = self.run_import(True)
        self.assertEqual(report['rebuild_mode'], 'incremental')
        self.assertEqual(self.indexed(), [(digest(source.read_bytes()), source.name),
                                         (digest(source2.read_bytes()), source2.name)])
        self.assertEqual({path: special_import.fingerprint(path) for path in old_state}, old_state)
        csv_outputs = {name: (self.derived/name).read_bytes() for name in special_import.OUTPUTS if name.endswith('.csv')}
        self.assertEqual(self.run_import(force_full=True)['rebuild_mode'], 'full')
        self.assertEqual(self.run_import(True, force_full=True)['rebuild_mode'], 'full')
        self.assertEqual({name: (self.derived/name).read_bytes() for name in csv_outputs}, csv_outputs)

    def test_spool_unlink_rehashes_affected_original_only(self):
        source = self.add()
        self.run_import(True)
        raw = self.raw/source.name
        previous = special_import.fingerprint(raw)
        source.unlink()
        self.assertEqual(special_import.fingerprint(raw)[:4], previous[:4])
        self.assertNotEqual(special_import.fingerprint(raw), previous)
        self.add('special-123-457.json', wait=33)
        real_hash = special_import.hash_file
        rehashed = []

        def check_hash(path):
            if path == raw:
                rehashed.append(path)
            return real_hash(path)

        with patch.object(special_import, 'hash_file', side_effect=check_hash), \
                patch.object(motion_index, 'run', side_effect=AssertionError('full scan')):
            self.assertEqual(self.run_import(True)['rebuild_mode'], 'incremental')
            self.assertEqual(rehashed, [raw])
            rehashed.clear()
            self.add('special-123-458.json', data=capture('ingrid-906'))
            self.assertEqual(self.run_import(True)['rebuild_mode'], 'incremental')
            self.assertEqual(rehashed, [])

    def test_non_special_append_and_changed_dependencies_force_full(self):
        self.add()
        self.run_import(True)
        self.write(self.raw/'motion-100-1.json', movement())
        self.assertEqual(self.run_import()['rebuild_mode'], 'full')
        self.assertEqual(self.run_import(True)['rebuild_mode'], 'full')
        lesson = self.derived/'lesson_profiles.json'
        self.write(lesson, {'reach': [], 'updated': True})
        self.assertEqual(self.run_import()['rebuild_mode'], 'full')
        self.assertEqual(self.run_import(True)['rebuild_mode'], 'full')
        self.assertFalse(self.run_import()['needs_rebuild'])

    def test_changed_database_dependency_or_generation_requires_full(self):
        self.add()
        self.run_import(True)
        with closing(sqlite3.connect(self.root/'evidence.sqlite3')) as db:
            db.execute('CREATE TABLE changed_dependency(marker)')
        self.assertEqual(self.run_import()['rebuild_mode'], 'full')
        self.run_import(True)
        meta = json.loads((self.derived/'motion-index.json').read_bytes())
        with closing(sqlite3.connect(self.root/meta['file'])) as db:
            db.execute('UPDATE samples SET action=987654 WHERE action=1')
            db.commit()
        self.assertEqual(self.run_import()['rebuild_mode'], 'full')
        self.assertEqual(self.run_import(True)['rebuild_mode'], 'full')
        current = json.loads((self.derived/'motion-index.json').read_bytes())
        with closing(special_import.readonly(self.root/current['file'])) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM samples WHERE action=987654').fetchone(), (0,))
            self.assertGreater(db.execute('SELECT count(*) FROM samples WHERE action=1').fetchone()[0], 0)
        self.assertFalse(self.run_import()['needs_rebuild'])

    def test_full_refuses_to_publish_if_prior_source_kind_cannot_be_rebuilt(self):
        unknown = self.raw/'legacy-100-1.json'
        self.write(unknown, {'private_source': True})
        sha = digest(unknown.read_bytes())
        meta_path = self.derived/'motion-index.json'
        meta = json.loads(meta_path.read_bytes())
        canonical = self.root/meta['file']
        with closing(sqlite3.connect(canonical)) as db:
            db.execute('INSERT INTO captures(sha,file,kind,build,opponent,wait,frames) VALUES(?,?,?,?,?,?,?)',
                       (sha, unknown.name, 'legacy', BUILD, 10, 16, 0))
            db.commit()
        meta['captures'] += 1
        self.write(meta_path, meta)
        self.add()
        with self.assertRaisesRegex(ValueError, 'lost 1 previously indexed originals'):
            self.run_import(True)
        self.assertEqual(digest(unknown.read_bytes()), sha)
        self.assertEqual(json.loads(meta_path.read_bytes())['file'], canonical.name)
        with closing(special_import.readonly(canonical)) as db:
            self.assertEqual(db.execute('SELECT sha FROM captures').fetchone(), (sha,))
        self.assertTrue((self.derived/special_import.PENDING).exists())

    def test_modified_manifest_cannot_hide_new_motion_or_changed_special(self):
        source = self.add()
        self.run_import(True)
        marker = self.derived/special_import.COMMITTED
        doc = json.loads(marker.read_bytes())
        motion = self.raw/'motion-100-1.json'
        self.write(motion, movement())
        # A plausible-looking raw inventory is insufficient: the generation
        # itself binds the verified original names and fingerprints.
        doc['snapshot']['raw'][motion.name] = special_import.fingerprint(motion)
        self.write(marker, doc)
        self.assertEqual(self.run_import()['rebuild_mode'], 'full')
        self.run_import(True)
        doc = json.loads(marker.read_bytes())
        raw = self.raw/source.name
        previous = raw.stat()
        payload = raw.read_bytes()
        modified = payload.replace(b'1000', b'1001', 1)
        self.assertNotEqual(modified, payload)
        raw.write_bytes(modified)
        os.utime(raw, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        stat = special_import.fingerprint(raw)
        doc['snapshot']['raw'][raw.name] = stat
        doc['files'][raw.name]['stat'] = stat
        self.write(marker, doc)
        with self.assertRaisesRegex(ValueError, 'Indexed special original missing or changed'):
            self.run_import()

    def test_interrupted_incremental_is_recovered_by_full_scan(self):
        self.add()
        self.run_import(True)
        self.add('special-123-457.json', wait=33)
        with patch.object(special_import, 'append_special', side_effect=RuntimeError('interrupted')):
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                self.run_import(True)
        self.assertEqual(len(self.indexed()), 1)
        self.assertEqual(self.run_import()['rebuild_mode'], 'full')
        self.assertEqual(self.run_import(True)['rebuild_mode'], 'full')
        self.assertEqual(len(self.indexed()), 2)


if __name__ == '__main__':
    unittest.main()
