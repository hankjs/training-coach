#!/usr/bin/env python3
"""Install this coach and its per-game-start data updater on Steam Deck."""
import argparse
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_FILES = {'user_config.json', 'update_status.json', 'lesson_config.json', 'lesson_profiles.json',
                 'lesson_observations.json', 'install_environment.json', 'last_session.json',
                 'input_calibration.json'}
PRIVATE_SCHEMAS = {'footwork-coach.input-calibration.v1', 'footwork-coach.input-mapping.v1',
                   'footwork.move_geometry.v1'}


def distributable(source):
    """Install public runtime files, excluding machine state and QA scripts."""
    public = (source.is_file() and not source.name.endswith('.previous.json')
            and source.name.lower() not in PRIVATE_FILES
            and not source.name.lower().startswith(('qa-', 'aaa_', 'zz_', 'session-'))
            and not any(part.lower() in {'sessions', 'qa', 'diagnostics', '__pycache__', 'native_moves'}
                        for part in source.relative_to(ROOT / 'reframework').parts[:-1]))
    if public and source.suffix.lower() == '.json':
        try:
            value = json.loads(source.read_text())
        except (ValueError, UnicodeError):
            return public
        if isinstance(value, dict) and isinstance(value.get('schema'), str) and value['schema'] in PRIVATE_SCHEMAS:
            return False
    return public


def initialize(path, value, preserve):
    """Seed missing/empty state; retain a backup before repairing an empty file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    try:
        with path.open('xb') as stream:
            stream.write(payload)
        return True
    except FileExistsError:
        with path.open('r+b') as stream:
            if stream.read(1):
                return False
            preserve(path)
            stream.seek(0)
            stream.write(payload)
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-dir', type=Path, default=Path.home() / '.local/share/Steam/steamapps/common/Street Fighter 6')
    parser.add_argument('--support-dir', type=Path, default=Path.home() / '.local/share/sf6-training-coach')
    parser.add_argument('--no-updater', action='store_true')
    args = parser.parse_args()
    game, support = args.game_dir.resolve(), args.support_dir.resolve()
    if not (game / 'StreetFighter6.exe').is_file() or not (game / 'dinput8.dll').is_file():
        parser.error('SF6 and a compatible official REFramework dinput8.dll must already be installed.')
    backup = Path.home() / '.local/state/sf6-training-coach/backups' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    installed = []
    def preserve(dest):
        if dest.exists():
            old = backup / dest.relative_to(game)
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, old)

    for source in (ROOT / 'reframework').rglob('*'):
        if not distributable(source):
            continue
        rel = source.relative_to(ROOT)
        dest = game / rel
        preserve(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        installed.append(str(rel))
    # REFramework's JSON reader logs missing files before Lua can pcall them.
    # A missing-file read can create a zero-byte placeholder. Back it up and
    # repair it; retain all nonempty user files, including invalid JSON.
    data = game / 'reframework/data/FootworkCoach'
    appmanifest = game.parent.parent / 'appmanifest_1364780.acf'
    build_id = None
    if appmanifest.is_file():
        match = re.search(r'"buildid"\s+"([0-9]{1,32})"', appmanifest.read_text())
        if match:
            build_id = match.group(1)
    defaults = {
        'lesson_profiles.json': {'schema': 'footwork-coach.lesson-profiles.v1', 'profiles': []},
        'lesson_config.json': {'schema': 2},
        'update_status.json': {'schema': 'footwork-coach.update.v1', 'phase': 'idle',
                               'cached_data_available': (data / 'knowledge_pack.json').is_file()},
        'input_calibration.json': {'schema': 'footwork-coach.input-calibration.v1',
                                   'build': f'steam-build:{build_id}' if build_id else 'unverified',
                                   'samples': {}, 'rejected_combinations': 0},
    }
    initialized = []
    for name, value in defaults.items():
        dest = data / name
        if initialize(dest, value, preserve):
            installed.append(str(dest.relative_to(game)))
            initialized.append(str(dest.relative_to(game)))
    # Identify the locally installed game, not the reference website's version.
    # This file is generated per machine and never bundled in the public pack.
    if build_id:
        env = game / 'reframework/data/FootworkCoach/install_environment.json'
        preserve(env)
        env.write_text(json.dumps({'schema': 'footwork-coach.install-environment.v1',
                                  'steam_build_id': build_id}))
        installed.append(str(env.relative_to(game)))
    if not args.no_updater:
        (support / 'tools').mkdir(parents=True, exist_ok=True)
        for name in ('sync_data.py', 'compile_curriculum.py', 'steamdeck_updater.py'):
            shutil.copy2(ROOT / 'tools' / name, support / 'tools' / name)
        shutil.copytree(ROOT / 'data/vendor', support / 'data/vendor', dirs_exist_ok=True)
        shutil.copy2(ROOT / 'data/sources.lock.json', support / 'data/sources.lock.json')
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
            shutil.copy2(ROOT / name, support / name)
        notices = support / 'licenses'
        notices.mkdir(exist_ok=True)
        for source in (ROOT / 'reframework/data/FootworkCoach').glob('*LICENSE*'):
            shutil.copy2(source, notices / source.name)
        # Seed public provenance only, preserving an existing updater's history.
        state = support / '.data-sync'
        state.mkdir(exist_ok=True)
        if not (state / 'last-success.json').exists():
            pack = json.loads((game / 'reframework/data/FootworkCoach/knowledge_pack.json').read_text())
            seed = {k: pack.get(k) for k in ('downloaded_at', 'previous_downloaded_at', 'sources')}
            seed['until'] = pack.get('window', {}).get('until')
            (state / 'last-success.json').write_text(json.dumps(seed))
        units = Path.home() / '.config/systemd/user'
        units.mkdir(parents=True, exist_ok=True)
        def quote(value):
            # systemd specifiers are escaped independently from argument quotes.
            return '"' + str(value).replace('%', '%%').replace('\\', '\\\\').replace('"', '\\"') + '"'
        command = '/usr/bin/python3 ' + quote(support / 'tools/steamdeck_updater.py') + ' --game-dir ' + quote(game)
        unit = ('[Unit]\nDescription=SF6 Coach public data updater\nAfter=network.target\n\n[Service]\n'
                'Type=simple\nExecStart=' + command + '\nRestart=on-failure\nRestartSec=10\n'
                'Environment=PYTHONUNBUFFERED=1\nNice=10\n\n[Install]\nWantedBy=default.target\n')
        (units / 'sf6-coach-update.service').write_text(unit)
        subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
        subprocess.run(['systemctl', '--user', 'enable', 'sf6-coach-update.service'], check=True)
        subprocess.run(['systemctl', '--user', 'restart', 'sf6-coach-update.service'], check=True)
    backup.mkdir(parents=True, exist_ok=True)
    (backup / 'installed.json').write_text(json.dumps({'game': str(game), 'files': installed,
                                                    'initialized': initialized}, indent=2))
    print(json.dumps({'installed_files': len(installed), 'initialized': initialized,
                      'backup': str(backup), 'updater': not args.no_updater}, indent=2))


if __name__ == '__main__':
    main()
