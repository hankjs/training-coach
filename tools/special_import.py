"""Recover and index locally collected special-trial captures.

The default command inspects the queue. --save validates and archives original
captures before building a new derived snapshot in an isolated same-volume root.
A pending manifest survives an interrupted import or publication.
Spool originals must be immutable after publication, as with archive_io.save.
"""
import argparse
from contextlib import closing, redirect_stdout
import csv
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile

from . import (battle_index, decision_audit, hurt_audit, motion_index,
               motion_windows, normal_audit, special_audit, special_trials)
from .archive_io import encode, save


CAPTURE = re.compile(r'special-\d+-\d+\.json\Z')
GENERATION = re.compile(r'motion-[0-9a-f]{16}-[0-9a-f]{16}\.sqlite3\Z')
PENDING = '.special-import-pending.json'
COMMITTED = 'special-import.json'
STAGES = (motion_index, battle_index, special_audit, motion_windows,
          hurt_audit, normal_audit, decision_audit)
OUTPUTS = ('battle-index.json', 'battle_detail.csv', 'contact_detail.csv',
           'contact_aftermath.csv', 'motion-coverage.csv', 'motion-windows.csv',
           'special-audit.csv', 'special-audit.json', 'hurt-audit.csv',
           'hurt-audit.json', 'normal-audit.csv', 'normal-audit.json',
           'decision-audit.csv', 'decision-audit.json', 'motion-index.json')
INPUTS = ('roster.json', 'geometry.json', 'lesson_profiles.json', 'adviser-replay.json',
          'approach-trials.json', 'impact-trials.json', 'defense-trials.json',
          'block-trials.json', 'whiff-trials.json')


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Expected a regular file: {path}')
    return path


def read_json(path):
    return json.loads(regular(path).read_bytes())


def fingerprint(path):
    st = regular(path).stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def hash_file(path):
    before = fingerprint(path)
    with path.open('rb') as stream:
        sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    if fingerprint(path) != before:
        raise ValueError(f'File changed during read: {path}')
    return sha, before


def file_info(path, cache):
    current = fingerprint(path)
    prior = cache.get(path.name, {})
    if prior.get('stat') == current:
        return prior['sha256'], current
    return hash_file(path)


def captures(folder):
    if not folder.is_dir():
        raise ValueError(f'Capture directory missing: {folder}')
    return [regular(path) for path in sorted(folder.glob('special-*.json'))
            if CAPTURE.fullmatch(path.name)]


def db_path(root, name):
    if not isinstance(name, str) or Path(name).name != name or not name.endswith('.sqlite3'):
        raise ValueError('Invalid archive database filename')
    return regular(root/name)


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)


def current_index(root, build):
    meta = read_json(root/'derived'/'motion-index.json')
    if meta['build'] != build:
        raise ValueError('Motion index build mismatch')
    if not isinstance(meta.get('version'), str) or not re.fullmatch('[0-9a-f]{64}', meta['version']):
        raise ValueError('Invalid motion index version')
    path = db_path(root, meta['file'])
    with closing(readonly(path)) as db:
        db.execute('BEGIN')
        rows = db.execute('SELECT file,sha,kind,build FROM captures').fetchall()
        if any(row[3] != build for row in rows):
            raise ValueError('Motion index contains another build')
        special = {file: sha for file, sha, kind, _ in rows if kind == 'special'}
        if len(special) != sum(row[2] == 'special' for row in rows):
            raise ValueError('Duplicate capture filenames in motion index')
        commands = {r[0] for r in db.execute('SELECT sha FROM commands JOIN captures ON captures.id=commands.capture')}
        samples, = db.execute('SELECT count(*) FROM samples').fetchone()
    prior = {row[1] for row in rows}
    complete = (meta['captures'] == len(rows) and meta['observations'] == samples
                and commands == set(special.values()))
    return meta, path, prior, special, complete


def audit_matches(root, build, expected):
    directory = root/'derived'
    try:
        meta = read_json(directory/'special-audit.json')
        with regular(directory/'special-audit.csv').open(encoding='utf-8-sig') as stream:
            rows = [(row['原始文件'], row['SHA256']) for row in csv.DictReader(stream)]
        return (meta['build'] == build and meta['captures'] == len(rows) == len(expected)
                and dict(rows) == expected and len(set(rows)) == len(rows))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def battle_matches(root, motion):
    try:
        battle = read_json(root/'derived'/'battle-index.json')
        return (battle['build'], battle['file']) == (motion['build'], motion['file'])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def validate_capture(path, sha, build, purchased):
    payload = regular(path).read_bytes()
    if hashlib.sha256(payload).hexdigest() != sha:
        raise ValueError(f'Capture changed during validation: {path}')
    data = json.loads(payload)
    if str(data['frames'][0]['players'][1]['character']) not in purchased:
        raise ValueError(f'Capture opponent is outside the roster: {path}')
    special_trials.validate(data)
    for _ in motion_index.samples(data, build, 'special'):
        pass


def version():
    catalog = special_trials.roster_commands
    paths = [Path(module.__file__) for module in (*STAGES, special_trials,
             special_trials.ingrid_extensions, catalog)]
    paths += [Path(__file__).with_name('reach_model.py'), catalog.CATALOG, catalog.REFERENCE]
    return hashlib.sha256(encode([hash_file(path)[0] for path in paths]).encode()).hexdigest()


def inspect(root, spools):
    raw, derived = root/'raw', root/'derived'
    if any(path.is_symlink() or not path.is_dir() for path in (raw, derived)):
        raise ValueError('Expected archive raw and derived directories')
    roster = read_json(derived/'roster.json')
    build = roster['build']
    purchased = set(roster['characters']) - {'common'}
    meta, old, prior, indexed, index_complete = current_index(root, build)
    marker = derived/COMMITTED
    committed = read_json(marker) if marker.exists() or marker.is_symlink() else {}
    cache = committed.get('files', {}) if committed.get('build') == build else {}
    sources = {}
    files = {}
    existing = set()
    linked = []
    aliases = []
    for path in captures(raw):
        sha, stat = file_info(path, cache)
        sources[path.name] = path
        files[path.name] = {'sha256': sha, 'stat': stat}
        existing.add(sha)
    for folder in spools:
        for path in captures(folder):
            current = sources.get(path.name)
            if current and path.samefile(current):
                continue
            sha, stat = hash_file(path)
            if current:
                if sha != files[path.name]['sha256']:
                    raise ValueError(f'Conflicting originals: {current} and {path}')
                continue
            if sha in existing:
                aliases.append(path.name)
                continue
            sources[path.name] = path
            files[path.name] = {'sha256': sha, 'stat': stat}
            existing.add(sha)
            linked.append(path.name)
    source_hashes = {name: row['sha256'] for name, row in files.items()}
    if any(source_hashes.get(name) != sha for name, sha in indexed.items()):
        raise ValueError('Indexed special original missing or changed; restore the original source')
    pending_path = derived/PENDING
    pending = read_json(pending_path) if pending_path.exists() or pending_path.is_symlink() else None
    if pending is not None:
        if pending.get('build') != build or any(source_hashes.get(name) != sha
                for name, sha in pending['expected'].items()):
            raise ValueError('Pending import source missing or changed')
    unindexed = sorted(set(source_hashes.values()) - set(indexed.values()))
    validate = set(unindexed)
    validate.update(source_hashes[name] for name in linked)
    for name, path in sources.items():
        if source_hashes[name] in validate:
            validate_capture(path, source_hashes[name], build, purchased)
            validate.remove(source_hashes[name])
    pipeline_version = version()
    outputs_present = all((derived/name).is_file() and not (derived/name).is_symlink() for name in OUTPUTS)
    needs_rebuild = bool(linked or unindexed or pending is not None or not index_complete
                         or not audit_matches(root, build, indexed) or not battle_matches(root, meta)
                         or not outputs_present
                         or committed.get('pipeline_version') not in (None, pipeline_version))
    report = {'build': build, 'raw_special_files': len(set(sources)-set(linked)),
              'indexed_special_captures': len(indexed), 'new_files': sorted(linked),
              'duplicate_content_aliases': sorted(set(aliases)), 'unindexed_sha256': unindexed,
              'pending_publication': pending is not None, 'needs_rebuild': needs_rebuild}
    return report, meta, old, prior, sources, files, pipeline_version


def sync_file(path):
    with path.open('rb') as stream:
        os.fsync(stream.fileno())


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_json(path, value):
    if path.is_symlink():
        raise ValueError(f'Refusing to replace symlink: {path}')
    save(path, encode(value).encode())
    sync_file(path)
    sync_dir(path.parent)


def archive_source(source, target, sha):
    """Publish an immutable original. The source remains available in its spool."""
    if target.exists() or target.is_symlink():
        if hash_file(target)[0] != sha:
            raise ValueError(f'Conflicting original: {target}')
        return
    # On the same filesystem the original contents are retained once. Otherwise
    # publish only the verified bytes through the immutable archive writer.
    try:
        os.link(source, target, follow_symlinks=False)
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
        payload = regular(source).read_bytes()
        if hashlib.sha256(payload).hexdigest() != sha:
            raise ValueError(f'Capture changed before archiving: {source}')
        save(target, payload, immutable=True)
    try:
        if hash_file(target)[0] != sha:
            raise ValueError(f'Capture changed before archiving: {source}')
        sync_file(target)
        sync_dir(target.parent)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def backup(source, target):
    with closing(readonly(source)) as db, closing(sqlite3.connect(target)) as copy:
        db.backup(copy)
        if copy.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise ValueError(f'Invalid SQLite snapshot: {source}')


def stage_archive(root, stage, meta, old):
    (stage/'raw').mkdir()
    (stage/'derived').mkdir()
    for path in sorted((root/'raw').glob('*.json')):
        os.link(regular(path), stage/'raw'/path.name, follow_symlinks=False)
    for name in INPUTS:
        shutil.copyfile(regular(root/'derived'/name), stage/'derived'/name)
    backup(regular(root/'evidence.sqlite3'), stage/'evidence.sqlite3')
    geometry = read_json(root/'derived'/'geometry.json')
    if (geometry['build'] != meta['build'] or not isinstance(geometry['file'], str)
            or not re.fullmatch(r'geometry-[0-9a-f]+\.sqlite3', geometry['file'])):
        raise ValueError('Invalid geometry snapshot')
    backup(db_path(root, geometry['file']), stage/geometry['file'])
    # motion_index chooses its basename from the code/build fingerprint.
    backup(old, stage/f"motion-{meta['version'][:16]}.sqlite3")


def verify_stage(stage, build, prior, expected):
    meta, path, current, indexed, complete = current_index(stage, build)
    # The publication consists of a single SQLite file. Make sure any stage
    # WAL pages have been checkpointed into that file.
    with closing(sqlite3.connect(path)) as db:
        if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
            raise ValueError('Staged database has an active writer')
        if db.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
            raise ValueError('Could not seal staged database')
    with closing(readonly(path)) as db:
        if db.execute('PRAGMA quick_check').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Staged motion database failed integrity check')
    if not prior <= current or not complete or set(indexed.values()) != set(expected.values()):
        raise ValueError('Staged index lost an original or omitted a special capture')
    if any(expected.get(name) != sha for name, sha in indexed.items()) or not audit_matches(stage, build, indexed):
        raise ValueError('Staged special audit does not match the indexed originals')
    battle = read_json(stage/'derived'/'battle-index.json')
    if battle['file'] != meta['file'] or battle['build'] != build:
        raise ValueError('Staged battle index mismatch')
    for name in OUTPUTS:
        regular(stage/'derived'/name)
    return path


def sidecars(path):
    return any(Path(str(path)+suffix).exists() or Path(str(path)+suffix).is_symlink()
               for suffix in ('-wal', '-shm', '-journal'))


def owned_generations(root, build):
    owned = {}
    for name in (COMMITTED, PENDING):
        path = root/'derived'/name
        if not path.exists():
            continue
        manifest = read_json(path)
        if manifest.get('build') != build:
            continue
        for file, entry in manifest.get('generations', {}).items():
            if not GENERATION.fullmatch(file) or not re.fullmatch('[0-9a-f]{64}', entry['sha256']):
                raise ValueError('Invalid owned generation identity')
            if not file.endswith('-'+entry['sha256'][:16]+'.sqlite3'):
                raise ValueError('Owned generation filename and digest differ')
            owned[file] = entry
    return owned


def referenced_generations(root, candidates):
    """Keep every generation still named in an independently stored audit."""
    remaining = {name.encode(): name for name in candidates}
    references = set()
    for path in (root/'derived').glob('*.json'):
        if path.name in (PENDING, COMMITTED) or not remaining:
            continue
        tail = b''
        with regular(path).open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                buf = tail+chunk
                for needle, name in list(remaining.items()):
                    if needle in buf:
                        references.add(name)
                        del remaining[needle]
                if not remaining:
                    break
                tail = buf[-128:]
    return references


def prune_generations(root, owned, keep):
    candidates = set(owned)-set(keep)
    candidates -= referenced_generations(root, candidates)
    removed = []
    for name in sorted(candidates):
        path = root/name
        if not path.exists() and not path.is_symlink():
            del owned[name]
            removed.append(name)
            continue
        if path.is_symlink() or sidecars(path):
            continue
        entry = owned[name]
        state = fingerprint(path)
        if entry.get('stat') != state:
            # A pending publication may have stopped before recording the
            # final inode. Recheck the original content in that case.
            if entry.get('stat') is not None or hash_file(path)[0] != entry['sha256']:
                continue
        try:
            with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True, timeout=0)) as db:
                db.execute('BEGIN EXCLUSIVE')
                if fingerprint(path) == state and not sidecars(path):
                    path.unlink()
                    sync_dir(root)
                    removed.append(name)
                    del owned[name]
        except sqlite3.OperationalError:
            # An older reader/writer still holds the snapshot. Retry after a
            # later publication; never disturb that reader's SQLite file.
            continue
    return removed


def clean_generations(root, committed, keep, report):
    owned = committed.get('generations', {})
    if not owned:
        report['pruned_generations'] = []
        return
    before = set(owned)
    try:
        report['pruned_generations'] = prune_generations(root, owned, keep)
    except (OSError, ValueError) as exc:
        # An unsafe or currently inaccessible independent audit must not be
        # interpreted as an absence of references. Defer optional cleanup.
        report['pruned_generations'] = sorted(before-set(owned))
        report['cleanup_deferred'] = str(exc)
    if before != set(owned):
        durable_json(root/'derived'/COMMITTED, committed)


def publish(root, stage, database, pending, manifest):
    # A consumer may still be using the preceding SQLite file or may have read
    # its metadata just before this publication. No published DB is replaced.
    sha = hash_file(database)[0]
    name = database.stem+'-'+sha[:16]+'.sqlite3'
    target_db = root/name
    if not GENERATION.fullmatch(name) or sidecars(target_db):
        raise ValueError('Invalid or active database generation')
    for filename in ('motion-index.json', 'battle-index.json'):
        path = stage/'derived'/filename
        meta = read_json(path)
        meta['file'] = name
        save(path, encode(meta).encode())
    destinations = [(stage/'derived'/f, root/'derived'/f) for f in OUTPUTS]
    for _, target in destinations:
        if target.is_symlink() or target.exists() and not target.is_file():
            raise ValueError(f'Unsafe derived destination: {target}')
    owned = manifest['generations']
    if target_db.exists() or target_db.is_symlink():
        if hash_file(target_db)[0] != sha:
            raise ValueError('Database generation identity conflict')
        if name in owned and owned[name].get('stat') is None:
            owned[name]['stat'] = fingerprint(target_db)
    else:
        # Persist creation intent first so a crash after the link can be
        # recovered and the resulting unreferenced generation can be pruned.
        owned[name] = {'sha256': sha}
        durable_json(pending, manifest)
        sync_file(database)
        os.link(database, target_db, follow_symlinks=False)
        database.unlink()
        sync_dir(root)
        owned[name]['stat'] = fingerprint(target_db)
        durable_json(pending, manifest)
    for source, target in destinations:
        sync_file(source)
        os.replace(source, target)
        sync_dir(target.parent)
    return name


def import_special(root, spools, apply=False):
    root = Path(root).resolve()
    spools = tuple(dict.fromkeys(Path(p).resolve() for p in spools))
    if not apply:
        return inspect(root, spools)[0]
    lock = root/'.special-import.lock'
    if lock.is_symlink():
        raise ValueError('Unsafe special import lock')
    with lock.open('a+b') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        report, meta, old, prior, sources, files, pipeline_version = inspect(root, spools)
        if not report['needs_rebuild']:
            # A legacy archive may already contain every source. Cache their
            # checked identities without claiming this tool built its outputs.
            marker = root/'derived'/COMMITTED
            if not marker.exists():
                if any(fingerprint(root/'raw'/name) != row['stat'] for name, row in files.items()):
                    raise ValueError('Raw capture changed during inspection')
                durable_json(marker, {'build': report['build'], 'files': files})
            else:
                committed = read_json(marker)
                if committed.get('build') == report['build']:
                    committed['generations'] = owned_generations(root, report['build'])
                    clean_generations(root, committed, (meta['file'], committed.get('previous_generation')), report)
            report['published'] = False
            return report
        expected = {name: row['sha256'] for name, row in files.items()}
        pending = root/'derived'/PENDING
        owned = owned_generations(root, report['build'])
        manifest = {'build': report['build'], 'expected': expected, 'generations': owned}
        durable_json(pending, manifest)
        for name in report['new_files']:
            archive_source(sources[name], root/'raw'/name, expected[name])
        with tempfile.TemporaryDirectory(dir=root, prefix='.special-import-') as directory:
            stage = Path(directory)
            stage_archive(root, stage, meta, old)
            # motion_index reads and hashes every staged original itself. The
            # raw and staged paths refer to the same inode, so record its
            # identity after linking and detect changes through publication.
            raw_state = {name: fingerprint(root/'raw'/name) for name in expected}
            if any(fingerprint(stage/'raw'/name) != state for name, state in raw_state.items()):
                raise ValueError('Raw capture changed during snapshot creation')
            for module in STAGES:
                module.run(stage)
            database = verify_stage(stage, report['build'], prior, expected)
            # Concurrent changes to the capture list are handled on the next
            # run. No recorded original can change underneath this snapshot.
            for name, state in raw_state.items():
                if fingerprint(root/'raw'/name) != state:
                    raise ValueError(f'Raw capture changed during derivation: {name}')
            report['published_database'] = publish(root, stage, database, pending, manifest)
        # Deleting temporary hard links changes ctime, but neither inode nor
        # content metadata. A changed original invalidates this publication.
        final_state = {name: fingerprint(root/'raw'/name) for name in expected}
        if any(final_state[name][:4] != state[:4] for name, state in raw_state.items()):
            raise ValueError('Raw capture changed during publication')
        # Keep the newly named DB and its immediate predecessor, plus any
        # independently referenced or actively read generation. A canonical
        # motion-<version>.sqlite3 belongs to motion_index.run, not this tool.
        committed = {'build': report['build'], 'pipeline_version': pipeline_version,
                     'previous_generation': meta['file'], 'generations': owned,
                     'files': {name: {'sha256': sha, 'stat': final_state[name]} for name, sha in expected.items()}}
        marker = root/'derived'/COMMITTED
        durable_json(marker, committed)
        pending.unlink()
        sync_dir(pending.parent)
        report['published'] = True
        clean_generations(root, committed, (meta['file'], report['published_database']), report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--spool', type=Path, action='append', required=True)
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        report = import_special(args.archive, args.spool, apply=args.save)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
