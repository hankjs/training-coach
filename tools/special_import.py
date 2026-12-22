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
SNAPSHOT_SCHEMA = 1


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Expected a regular file: {path}')
    return path


def read_json(path):
    return json.loads(regular(path).read_bytes())


def fingerprint(path):
    st = regular(path).stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def raw_fingerprints(root):
    return {path.name: fingerprint(path) for path in sorted((root/'raw').glob('*.json'))}


def database_state(path):
    result = {'stat': fingerprint(path)}
    # Exclude the shared-memory index, which may change as readers acquire
    # locks. The WAL and rollback journal carry changes to the database.
    for suffix in ('-wal', '-journal'):
        side = Path(str(path)+suffix)
        if side.exists() or side.is_symlink():
            result[suffix] = fingerprint(side)
    return result


def geometry_path(root, build):
    geometry = read_json(root/'derived'/'geometry.json')
    if (geometry['build'] != build or not isinstance(geometry['file'], str)
            or not re.fullmatch(r'geometry-[0-9a-f]+\.sqlite3', geometry['file'])):
        raise ValueError('Invalid geometry snapshot')
    return db_path(root, geometry['file'])


def dependency_state(root, build):
    result = {}
    for name in INPUTS:
        sha, state = hash_file(root/'derived'/name)
        result['derived/'+name] = {'sha256': sha, 'stat': state}
    for path in (regular(root/'evidence.sqlite3'), geometry_path(root, build)):
        result[path.name] = database_state(path)
    return result


def source_set_digest(shas):
    return hashlib.sha256(encode(sorted(shas)).encode()).hexdigest()


def provenance_digest(snapshot):
    return hashlib.sha256(encode({key: snapshot[key] for key in
        ('schema', 'raw', 'dependencies', 'special', 'pipeline_version', 'motion_version', 'source_set_sha256')}).encode()).hexdigest()


def stored_provenance(path):
    with closing(readonly(path)) as db:
        if [row[1] for row in db.execute('PRAGMA table_info(special_import_verified_inputs)')] != ['sha256']:
            return None
        rows = db.execute('SELECT sha256 FROM special_import_verified_inputs').fetchall()
        return rows[0][0] if len(rows) == 1 and isinstance(rows[0][0], str) else None


def motion_identity(root, meta, path, prior):
    return {'file': path.name, 'version': meta['version'],
            'metadata_sha256': hash_file(root/'derived'/'motion-index.json')[0],
            'database': database_state(path), 'source_set_sha256': source_set_digest(prior),
            'verified_inputs_sha256': stored_provenance(path)}


def trusted_snapshot(snapshot, identity):
    try:
        return (snapshot['schema'] == SNAPSHOT_SCHEMA and snapshot['motion'] == identity
                and snapshot['motion_version'] == identity['version']
                and snapshot['source_set_sha256'] == identity['source_set_sha256']
                and provenance_digest(snapshot) == identity['verified_inputs_sha256'])
    except (KeyError, TypeError, ValueError):
        return False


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
    paths += [Path(__file__).with_name(name) for name in
              ('reach_model.py', 'evidence_store.py', 'archive_io.py')]
    paths += [catalog.CATALOG, catalog.REFERENCE]
    return hashlib.sha256(encode([hash_file(path)[0] for path in paths]).encode()).hexdigest()


def baseline_matches(snapshot, committed, report, files, raw_state, dependencies, identity, pipeline_version):
    if (not trusted_snapshot(snapshot, identity)
            or committed.get('build') != report['build'] or committed.get('pipeline_version') != pipeline_version
            or snapshot.get('pipeline_version') != pipeline_version or snapshot.get('dependencies') != dependencies
            or any('-wal' in row or '-journal' in row for row in dependencies.values())
            or '-wal' in identity['database'] or '-journal' in identity['database']
            or not report['current_index_verified'] or report['pending_publication']
            or identity['file'] not in committed.get('generations', {})
            or committed['generations'][identity['file']].get('stat') != identity['database']['stat']):
        return False, []
    previous = snapshot.get('raw')
    if not isinstance(previous, dict) or set(previous)-set(raw_state):
        return False, []
    for name, state in previous.items():
        current = raw_state[name]
        if current == state:
            continue
        # Spool cleanup changes ctime via unlink. file_info already rehashed
        # this changed inode and inspect checked the indexed source identity.
        # Accept only equal contents and unchanged inode/size/mtime.
        new_file = files.get(name)
        if (not new_file or name not in snapshot['special']
                or current != new_file['stat'] or current[:4] != state[:4]
                or snapshot['special'][name] != new_file['sha256']):
            return False, []
    additions = sorted((set(raw_state) | set(report['new_files'])) - set(previous))
    if any(not CAPTURE.fullmatch(name) or name not in files for name in additions):
        return False, []
    previous_inodes = {tuple(state[:2]) for state in previous.values()}
    if any(tuple(files[name]['stat'][:2]) in previous_inodes for name in additions):
        # A new alias linked to an existing raw inode would change the old
        # original's ctime during staging. Rebuild the baseline normally.
        return False, []
    old_shas = set(snapshot['special'].values())
    if {files[name]['sha256'] for name in additions}-old_shas != set(report['unindexed_sha256']):
        return False, []
    return True, additions


def inspect(root, spools, force_full=False):
    raw, derived = root/'raw', root/'derived'
    if any(path.is_symlink() or not path.is_dir() for path in (raw, derived)):
        raise ValueError('Expected archive raw and derived directories')
    roster = read_json(derived/'roster.json')
    build = roster['build']
    purchased = set(roster['characters']) - {'common'}
    meta, old, prior, indexed, index_complete = current_index(root, build)
    identity = motion_identity(root, meta, old, prior)
    marker = derived/COMMITTED
    committed = read_json(marker) if marker.exists() or marker.is_symlink() else {}
    snapshot = committed.get('snapshot')
    if committed.get('build') == build and trusted_snapshot(snapshot, identity):
        cache = {name: {'sha256': sha, 'stat': snapshot['raw'][name]}
                 for name, sha in snapshot['special'].items()}
    elif committed.get('build') == build and snapshot is None and identity['verified_inputs_sha256'] is None:
        cache = committed.get('files', {})
    else:
        cache = {}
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
    current_verified = bool(index_complete and audit_matches(root, build, indexed)
                            and battle_matches(root, meta) and outputs_present)
    needs_rebuild = bool(linked or unindexed or pending is not None or not current_verified
                         or committed.get('pipeline_version') not in (None, pipeline_version) or force_full)
    report = {'build': build, 'raw_special_files': len(set(sources)-set(linked)),
              'indexed_special_captures': len(indexed), 'new_files': sorted(linked),
              'duplicate_content_aliases': sorted(set(aliases)), 'unindexed_sha256': unindexed,
              'pending_publication': pending is not None, 'current_index_verified': current_verified}
    raw_state = raw_fingerprints(root)
    if any(raw_state.get(name) != row['stat'] for name, row in files.items() if name not in linked):
        raise ValueError('Raw capture changed during inspection')
    dependencies = dependency_state(root, build)
    matches, additions = baseline_matches(snapshot, committed, report, files, raw_state, dependencies,
                                          identity, pipeline_version)
    if (snapshot is not None and (not matches or additions)
            or snapshot is None and identity['verified_inputs_sha256'] is not None):
        needs_rebuild = True
    report['needs_rebuild'] = needs_rebuild
    report['rebuild_mode'] = ('none' if not needs_rebuild else
                              'incremental' if matches and additions and not force_full else 'full')
    return report, meta, old, prior, sources, files, pipeline_version, raw_state, dependencies, identity, additions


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


def stage_archive(root, stage, meta, old, raw_names, incremental):
    (stage/'raw').mkdir()
    (stage/'derived').mkdir()
    for name in raw_names:
        path = root/'raw'/name
        os.link(regular(path), stage/'raw'/path.name, follow_symlinks=False)
    for name in INPUTS:
        shutil.copyfile(regular(root/'derived'/name), stage/'derived'/name)
    backup(regular(root/'evidence.sqlite3'), stage/'evidence.sqlite3')
    geometry = geometry_path(root, meta['build'])
    backup(geometry, stage/geometry.name)
    # Only a verified, unchanged generation may seed the incremental path.
    # On any full fallback motion_index must ingest every original into an
    # empty database, since a source SHA alone cannot verify cached samples.
    if incremental:
        backup(old, stage/f"motion-{meta['version'][:16]}.sqlite3")


def append_special(stage, meta, prior, files, additions):
    """Use the same ingestion and summary as motion_index on its sealed seed."""
    folder = stage/'derived'
    roster = read_json(folder/'roster.json')
    build = roster['build']
    path = stage/f"motion-{meta['version'][:16]}.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        motion_index.schema(db)
        active = {sha for sha, in db.execute('SELECT sha FROM captures')}
        if active != prior:
            raise ValueError('Staged incremental baseline changed')
        shapes = {tuple(map(tuple, json.loads(rects))): i for i, rects in db.execute('SELECT id,rects FROM shapes')}
        with db:
            for name in additions:
                payload = regular(stage/'raw'/name).read_bytes()
                sha = hashlib.sha256(payload).hexdigest()
                if sha != files[name]['sha256']:
                    raise ValueError(f'Incremental original changed: {name}')
                if sha in active:
                    continue
                data = json.loads(payload)
                if str(data['frames'][0]['players'][1]['character']) not in roster['characters']:
                    raise ValueError(f'Capture opponent is outside the roster: {name}')
                motion_index.ingest(db, name, sha, 'special', data, build, shapes)
                active.add(sha)
        result = motion_index.summary(db, roster, folder)
        result.update({key: meta[key] for key in ('version', 'build', 'scale', 'coordinates', 'scope')})
        result.update(file=path.name, captures=len(active))
        save(folder/'motion-index.json', encode(result).encode())
        print('cached', len(prior), 'appended', len(active)-len(prior), result)


def seal_provenance(database, snapshot):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('DROP TABLE IF EXISTS special_import_verified_inputs')
        db.execute('CREATE TABLE special_import_verified_inputs (sha256 TEXT NOT NULL)')
        db.execute('INSERT INTO special_import_verified_inputs VALUES(?)', (provenance_digest(snapshot),))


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
    if not prior <= current:
        missing = sorted(prior-current)
        raise ValueError(f'Staged index lost {len(missing)} previously indexed originals: {missing[:5]}')
    if not complete or set(indexed.values()) != set(expected.values()):
        raise ValueError('Staged index lost an original or omitted a special capture')
    if any(expected.get(name) != sha for name, sha in indexed.items()) or not audit_matches(stage, build, indexed):
        raise ValueError('Staged special audit does not match the indexed originals')
    battle = read_json(stage/'derived'/'battle-index.json')
    if battle['file'] != meta['file'] or battle['build'] != build:
        raise ValueError('Staged battle index mismatch')
    for name in OUTPUTS:
        regular(stage/'derived'/name)
    return path, current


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


def import_special(root, spools, apply=False, force_full=False):
    root = Path(root).resolve()
    spools = tuple(dict.fromkeys(Path(p).resolve() for p in spools))
    if not apply:
        return inspect(root, spools, force_full)[0]
    lock = root/'.special-import.lock'
    if lock.is_symlink():
        raise ValueError('Unsafe special import lock')
    with lock.open('a+b') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        (report, meta, old, prior, sources, files, pipeline_version,
         initial_raw, dependencies, identity, additions) = inspect(root, spools, force_full)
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
        archived_raw = raw_fingerprints(root)
        if (set(archived_raw) != set(initial_raw) | set(report['new_files'])
                or any(archived_raw[name] != state for name, state in initial_raw.items())):
            raise ValueError('Raw archive changed during import')
        incremental = report['rebuild_mode'] == 'incremental'
        stage_names = set(additions) if incremental else set(archived_raw)
        with tempfile.TemporaryDirectory(dir=root, prefix='.special-import-') as directory:
            stage = Path(directory)
            stage_archive(root, stage, meta, old, sorted(stage_names), incremental)
            # Stage links change ctime only. Do not link already indexed raw
            # files during an incremental build.
            raw_state = raw_fingerprints(root)
            if (set(raw_state) != set(archived_raw)
                    or any(raw_state[name][:4] != state[:4] for name, state in archived_raw.items())
                    or any(raw_state[name] != state for name, state in archived_raw.items() if name not in stage_names)
                    or any(fingerprint(stage/'raw'/name) != raw_state[name] for name in stage_names)):
                raise ValueError('Raw capture changed during snapshot creation')
            if incremental:
                append_special(stage, meta, prior, files, additions)
            else:
                motion_index.run(stage)
            for module in STAGES[1:]:
                module.run(stage)
            database, current = verify_stage(stage, report['build'], prior, expected)
            if raw_fingerprints(root) != raw_state:
                raise ValueError('Raw capture changed during derivation')
            if (dependency_state(root, report['build']) != dependencies
                    or motion_identity(root, meta, old, prior) != identity
                    or version() != pipeline_version):
                raise ValueError('Derivation inputs changed during import')
            # Remove the temporary source links before recording the verified
            # identities, so our own unlink operations never invalidate them.
            linked_inodes = {}
            for name in stage_names:
                linked_inodes.setdefault(tuple(raw_state[name][:2]), []).append(name)
            for names in linked_inodes.values():
                if any(fingerprint(root/'raw'/name) != raw_state[name] for name in names):
                    raise ValueError('Raw capture changed before unlink')
                for name in names:
                    (stage/'raw'/name).unlink()
            final_state = raw_fingerprints(root)
            if (set(final_state) != set(raw_state)
                    or any(final_state[name][:4] != state[:4] for name, state in raw_state.items())
                    or any(final_state[name] != state for name, state in raw_state.items() if name not in stage_names)):
                raise ValueError('Raw capture changed during snapshot finalization')
            snapshot = {'schema': SNAPSHOT_SCHEMA, 'raw': final_state, 'dependencies': dependencies,
                        'special': expected, 'pipeline_version': pipeline_version,
                        'motion_version': read_json(stage/'derived'/'motion-index.json')['version'],
                        'source_set_sha256': source_set_digest(current)}
            seal_provenance(database, snapshot)
            report['published_database'] = publish(root, stage, database, pending, manifest)
        if (raw_fingerprints(root) != final_state or dependency_state(root, report['build']) != dependencies
                or version() != pipeline_version):
            raise ValueError('Derivation inputs changed during publication')
        # Keep the newly named DB and its immediate predecessor, plus any
        # independently referenced or actively read generation. A canonical
        # motion-<version>.sqlite3 belongs to motion_index.run, not this tool.
        snapshot['motion'] = motion_identity(root, read_json(root/'derived'/'motion-index.json'),
                                            root/report['published_database'], current)
        committed = {'build': report['build'], 'pipeline_version': pipeline_version,
                     'previous_generation': meta['file'], 'generations': owned,
                     'files': {name: {'sha256': sha, 'stat': final_state[name]} for name, sha in expected.items()},
                     'snapshot': snapshot}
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
    parser.add_argument('--full', action='store_true', help='Force complete raw scan and derivation')
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        report = import_special(args.archive, args.spool, apply=args.save, force_full=args.full)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
