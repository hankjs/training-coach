#!/usr/bin/env python3
"""Install this coach and its per-game-start data updater on Steam Deck."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_FILES = {'user_config.json', 'update_status.json', 'lesson_config.json', 'lesson_profiles.json',
                 'lesson_observations.json', 'install_environment.json', 'last_session.json',
                 'input_calibration.json'}
PRIVATE_SCHEMAS = {'footwork-coach.input-calibration.v1', 'footwork-coach.input-mapping.v1',
                   'footwork.move_geometry.v1', 'footwork-coach.lesson-profiles.v1'}


def distributable(source):
    """Install public runtime files, excluding machine state and QA scripts."""
    public = (source.is_file() and not source.name.lower().endswith(('.previous.json', '.sqlite3', '.sqlite3-wal', '.sqlite3-shm', '.sqlite3-journal'))
            and source.name.lower() not in PRIVATE_FILES
            and not source.name.lower().startswith(('qa-', 'aaa_', 'zz_', 'session-', 'measure-'))
            and not any(part.lower() in {'sessions', 'qa', 'diagnostics', '__pycache__', 'native_moves', 'coach-evidence'}
                        for part in source.relative_to(ROOT / 'reframework').parts[:-1]))
    if public and source.suffix.lower() == '.json':
        try:
            value = json.loads(source.read_text())
        except (ValueError, UnicodeError):
            return public
        if isinstance(value, dict) and {'frames','trial','summary'} <= value.keys():
            return False
        if isinstance(value, dict) and isinstance(value.get('schema'), str) and value['schema'] in PRIVATE_SCHEMAS:
            return False
    return public


def checked_path(root, relative):
    """Do not follow links inside a target tree, including dangling links."""
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f'Unexpected symbolic link: {path}')
    if path.exists() and not path.is_file():
        raise ValueError(f'Expected a file: {path}')
    return path


def verify_package():
    """Validate the extracted distribution before changing the first game file."""
    path = ROOT / 'manifest.json'
    if not path.exists() and not (ROOT / 'compaction.json').exists() and not (ROOT / 'validation.json').exists():
        return  # developer checkout
    entries = json.loads(path.read_bytes())
    for required in ('reframework/autorun/FootworkCoach.lua', 'tools/install_steamdeck.py',
                     'reframework/data/FootworkCoach/knowledge_pack.json'):
        if required not in entries:
            raise ValueError(f'Incomplete manifest: {required}')
    for name, expected in entries.items():
        rel = Path(name)
        if rel.is_absolute() or '..' in rel.parts:
            raise ValueError(f'Invalid manifest path: {name}')
        source = checked_path(ROOT, rel)
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f'Package checksum mismatch: {name}')
    for folder in ('reframework', 'data/vendor'):
        for source in (ROOT / folder).rglob('*'):
            if source.is_symlink() or (source.is_file() and str(source.relative_to(ROOT)) not in entries):
                raise ValueError(f'Unexpected package file: {source}')


def atomic_write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(payload)
            stream.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


class Changes:
    """Keep backups outside the game tree and undo failed copies in reverse order."""
    def __init__(self, backup):
        self.backup = backup
        self.written = []

    def apply(self, path, relative, payload):
        old = self.backup / relative
        if path.exists():
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, old)
        else:
            old = None
        self.written.append((path, old))
        if payload is None:
            path.unlink()
        else:
            atomic_write(path, payload)

    def rollback(self):
        errors = []
        for path, old in reversed(self.written):
            try:
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    # A failed replace/unlink may have left the old file intact in a
                    # read-only directory. Don't turn that into a second failure.
                    if path.is_file() and not path.is_symlink():
                        current, saved = path.stat(), old.stat()
                        if (current.st_mode == saved.st_mode and current.st_mtime_ns == saved.st_mtime_ns
                                and path.read_bytes() == old.read_bytes()):
                            continue
                    atomic_write(path, old.read_bytes())
                    shutil.copystat(old, path)
            except OSError as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError(f'Check backups in {self.backup}: {errors}')


def unit_text(game, support):
    def quote(value):
        return '"' + str(value).replace('%', '%%').replace('\\', '\\\\').replace('"', '\\"') + '"'
    command = '/usr/bin/python3 ' + quote(support / 'tools/steamdeck_updater.py') + ' --game-dir ' + quote(game)
    return ('[Unit]\nDescription=SF6 Coach public data updater\nAfter=network.target\n\n[Service]\n'
            'Type=simple\nExecStart=' + command + '\nRestart=on-failure\nRestartSec=10\n'
            'Environment=PYTHONUNBUFFERED=1\nNice=10\n\n[Install]\nWantedBy=default.target\n')


SYNC_FILES = ('last-success.json', 'watcher.lock', 'watcher-session.json', 'cache-index.json', 'history.jsonl')


def support_sources():
    for name in ('sync_data.py', 'compile_curriculum.py', 'steamdeck_updater.py'):
        yield Path('tools') / name, ROOT / 'tools' / name
    for path in (ROOT / 'data/vendor').rglob('*'):
        if path.is_file():
            yield path.relative_to(ROOT), path
    for name in ('data/sources.lock.json', 'LICENSE', 'THIRD_PARTY_NOTICES.md'):
        yield Path(name), ROOT / name
    for path in (ROOT / 'reframework/data/FootworkCoach').glob('*LICENSE*'):
        yield Path('licenses') / path.name, path


def systemctl(*args):
    subprocess.run(['systemctl', '--user', *args], check=True)


def service_state(unit):
    def query(action):
        return subprocess.run(['systemctl', '--user', action, '--quiet', unit.name]).returncode == 0
    return query('is-enabled'), query('is-active')


def restore_service(unit, previous):
    systemctl('daemon-reload')
    if previous is not None:
        enabled, active = previous
        systemctl('enable' if enabled else 'disable', unit.name)
        systemctl('restart' if active else 'stop', unit.name)


def uninstall(game, support, unit, state):
    entry = Path('autorun/FootworkCoach.lua')
    root = game / 'reframework'
    if root.is_symlink() or not checked_path(root, entry).is_file():
        raise ValueError('No installed coach entry in this game directory')
    files = [(checked_path(root, entry), entry)]
    for directory in ('autorun/FootworkCoach', 'data/FootworkCoach'):
        folder = root / directory
        if folder.is_symlink() or folder.parent.is_symlink():
            raise ValueError(f'Unexpected link: {folder}')
        for source in folder.rglob('*'):
            if source.is_symlink():
                raise ValueError(f'Unexpected link: {source}')
            if source.is_file():
                files.append((source, source.relative_to(root)))
    for font in (ROOT / 'reframework/fonts').glob('FootworkCoach-*'):
        rel = Path('fonts') / font.name
        files.append((checked_path(root, rel), rel))
    managed = unit.exists()
    if managed:
        if unit.read_text() != unit_text(game, support):
            raise ValueError('Updater location or contents differ. Check --game-dir and --support-dir.')
        paths = [rel for rel, _ in support_sources()]
        paths += [Path('.data-sync') / name for name in SYNC_FILES]
        for rel in paths:
            files.append((checked_path(support, rel), 'support' / rel))
        files.append((unit, Path(unit.name)))
    archive = state / 'uninstalled'
    archive.mkdir(parents=True, exist_ok=True)
    changes = Changes(Path(tempfile.mkdtemp(dir=archive, prefix='coach-')))
    previous = service_state(unit) if managed else None
    try:
        if managed:
            systemctl('disable', '--now', unit.name)
        for source, relative in files:
            if source.exists():
                changes.apply(source, relative, None)
        if managed:
            systemctl('daemon-reload')
    except BaseException:
        changes.rollback()
        if managed:
            restore_service(unit, previous)
        raise
    for source, _ in files:
        parent = source.parent
        while (parent != root and root in parent.parents and len(parent.relative_to(root).parts) > 1
               or managed and (parent == support or support in parent.parents)):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
    print('备份目录', changes.backup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-dir', type=Path, default=Path.home() / '.local/share/Steam/steamapps/common/Street Fighter 6')
    parser.add_argument('--support-dir', type=Path, default=Path.home() / '.local/share/sf6-training-coach')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--no-updater', action='store_true')
    mode.add_argument('--uninstall', action='store_true')
    args = parser.parse_args()
    game, support = args.game_dir.resolve(), args.support_dir.resolve()
    if not (game / 'StreetFighter6.exe').is_file() or not args.uninstall and not (game / 'dinput8.dll').is_file():
        parser.error('SF6 and a compatible official REFramework dinput8.dll must already be installed.')
    state = Path.home() / '.local/state/sf6-training-coach'
    unit = Path.home() / '.config/systemd/user/sf6-coach-update.service'
    if not args.no_updater and (not args.uninstall or unit.exists() or unit.is_symlink()):
        if any(c in str(game) + str(support) for c in '\n\r$') or unit.is_symlink():
            parser.error('Unsafe service path')
        for other in (game, ROOT, state, unit.parent):
            if support == other or support in other.parents or other in support.parents:
                parser.error('Choose a dedicated support directory outside the package, game and local state.')
        if unit.exists() and unit.read_text() != unit_text(game, support):
            parser.error('Existing updater differs. Check game and support directories.')
    verify_package()
    if args.uninstall:
        return uninstall(game, support, unit, state)
    backup = state / 'backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    changes = Changes(backup)
    installed, initialized, plan = [], [], []
    for source in (ROOT / 'reframework').rglob('*'):
        if distributable(source):
            rel = source.relative_to(ROOT)
            plan.append((checked_path(game, rel), rel, source.read_bytes()))
            installed.append(str(rel))
    data = Path('reframework/data/FootworkCoach')
    appmanifest = game.parent.parent / 'appmanifest_1364780.acf'
    build_id = None
    try:
        content = appmanifest.read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        content = ''
    if content:
        match = re.search(r'"buildid"\s+"([0-9]{1,32})"', content)
        if match and content.count('"buildid"') == 1:
            build_id = match.group(1)
    defaults = {
        'lesson_profiles.json': {'schema': 'footwork-coach.lesson-profiles.v1', 'profiles': []},
        'lesson_config.json': {'schema': 2},
        'update_status.json': {'schema': 'footwork-coach.update.v1', 'phase': 'idle',
                               'cached_data_available': str(data / 'knowledge_pack.json') in installed},
        'input_calibration.json': {'schema': 'footwork-coach.input-calibration.v1',
                                   'build': f'steam-build:{build_id}' if build_id else 'unverified',
                                   'samples': {}, 'rejected_combinations': 0},
    }
    marker = checked_path(game, data / 'install_environment.json')
    if not build_id and marker.is_file():
        try:
            old = json.loads(marker.read_bytes())
        except (ValueError, UnicodeError):
            old = None
        if isinstance(old, dict) and old.get('schema') == 'footwork-coach.install-environment.v1':
            defaults['install_environment.json'] = {'schema': old['schema'], 'steam_build_id': None}
    if build_id:
        defaults['install_environment.json'] = {'schema': 'footwork-coach.install-environment.v1',
                                                'steam_build_id': build_id}
    for name, value in defaults.items():
        rel = data / name
        path = checked_path(game, rel)
        if name != 'install_environment.json':
            if path.exists() and path.stat().st_size:
                continue
            initialized.append(str(rel))
        plan.append((path, rel, (json.dumps(value, indent=2) + '\n').encode()))
        installed.append(str(rel))
    if not args.no_updater:
        for name in SYNC_FILES:
            path = checked_path(support, Path('.data-sync') / name)
            if path.exists() and (not unit.exists() or path.stat().st_nlink != 1):
                parser.error(f'Unmanaged or linked updater state: {path}')
        for rel, source in support_sources():
            dest = checked_path(support, rel)
            if dest.exists() and not unit.exists() and dest.read_bytes() != source.read_bytes():
                parser.error(f'Unmanaged file in support directory: {dest}')
            plan.append((dest, 'support' / rel, source.read_bytes()))
        history = checked_path(support, Path('.data-sync/last-success.json'))
        if not history.exists():
            pack = json.loads((ROOT / data / 'knowledge_pack.json').read_bytes())
            seed = {k: pack.get(k) for k in ('downloaded_at', 'previous_downloaded_at', 'sources')}
            seed['until'] = pack.get('window', {}).get('until')
            plan.append((history, Path('support/.data-sync/last-success.json'), json.dumps(seed).encode()))
        plan.append((unit, Path(unit.name), unit_text(game, support).encode()))
    previous = service_state(unit) if not args.no_updater and unit.exists() else None
    service_changed = False
    try:
        if previous and previous[1]:
            systemctl('stop', unit.name)
            service_changed = True
        for path, rel, payload in plan:
            if str(rel) in initialized:
                checked_path(game, rel)
                if path.exists() and path.stat().st_size:
                    initialized.remove(str(rel))
                    installed.remove(str(rel))
                    continue
            changes.apply(path, rel, payload)
        receipt = dict(game=str(game), files=installed, initialized=initialized)
        atomic_write(backup / 'installed.json', json.dumps(receipt, indent=2).encode())
        if not args.no_updater:
            service_changed = True
            systemctl('daemon-reload')
            systemctl('enable', unit.name)
            systemctl('restart', unit.name)
    except BaseException:
        if service_changed and previous is None:
            try:
                subprocess.run(['systemctl', '--user', 'disable', '--now', unit.name], check=False)
            except OSError:
                pass  # The activation may have failed because systemctl is missing.
        changes.rollback()
        (backup / 'installed.json').unlink(missing_ok=True)
        if service_changed:
            restore_service(unit, previous)
        raise
    print(json.dumps({'installed_files': len(installed), 'initialized': initialized,
                      'backup': str(backup), 'updater': not args.no_updater}, indent=2))


if __name__ == '__main__':
    main()
