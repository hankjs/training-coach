#!/usr/bin/env python3
"""Refresh public coach data in the background once per SF6 process start."""
import argparse
import fcntl
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import sync_data

ROOT = Path(__file__).resolve().parents[1]


def game_sessions(proc=Path('/proc'), uid=None):
    """Identify the executable itself, excluding Steam/Proton launcher arguments."""
    uid = os.getuid() if uid is None else uid
    sessions = set()
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            argv0 = (entry / 'cmdline').read_bytes().split(b'\0', 1)[0].decode(errors='replace')
            if argv0.replace('\\', '/').rsplit('/', 1)[-1].lower() != 'streetfighter6.exe':
                continue
            started = (entry / 'stat').read_text().rpartition(')')[2].split()[19]
            sessions.add(entry.name + ':' + started)
        except (OSError, IndexError):
            continue
    return sessions


def now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def refresh(root, game, state, session, execute=sync_data.execute):
    output = game / 'reframework/data/FootworkCoach/knowledge_pack.json'
    status = output.with_name('update_status.json')
    message = {'schema': 'footwork-coach.update.v1', 'phase': 'updating',
               'started_at': now(), 'session': session}
    sync_data.atomic(status, sync_data.encoded(message))
    snapshot = root / 'data/vendor/sources.snapshot.json'
    args = sync_data.parser().parse_args([
        '--fetch', '--lock', str(snapshot if snapshot.exists() else root / 'data/sources.lock.json'),
        '--vendor', str(root / 'data/vendor'), '--state', str(state), '--output', str(output)])
    try:
        pack, _ = execute(args)
        message.update(phase='success', finished_at=now(),
                       generation=hashlib.sha256(output.read_bytes()).hexdigest(),
                       downloaded_at=pack.get('downloaded_at'),
                       previous_downloaded_at=pack.get('previous_downloaded_at'))
        success = True
    except Exception as error:
        # sync_data replaces the runtime pack only after validating every source.
        message.update(phase='error', finished_at=now(), error=str(error)[:500],
                       cached_data_available=output.exists())
        success = False
    sync_data.atomic(status, sync_data.encoded(message))
    return success


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--game-dir', type=Path, required=True)
    parser.add_argument('--state', type=Path)
    parser.add_argument('--poll', type=float, default=3)
    parser.add_argument('--once', action='store_true', help='Refresh now, without watching for a game start')
    args = parser.parse_args()
    state = args.state or args.root / '.data-sync'
    state.mkdir(parents=True, exist_ok=True)
    # A service restart or a second manual invocation must not race an update.
    with (state / 'watcher.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(0, 'An updater is already running.\n')
        if args.once:
            return 0 if refresh(args.root, args.game_dir, state, 'manual') else 1
        marker = state / 'watcher-session.json'
        try:
            seen = set(json.loads(marker.read_text()).get('sessions', []))
        except (OSError, ValueError):
            seen = set()
        while True:
            active = game_sessions()
            new = active - seen
            if new:
                session = ','.join(sorted(new))
                refresh(args.root, args.game_dir, state, session)
                seen |= active
                sync_data.atomic(marker, sync_data.encoded({'sessions': sorted(seen), 'checked_at': now()}))
            # Keep only current process identities; PID reuse includes start ticks.
            seen &= active
            time.sleep(max(1, args.poll))


if __name__ == '__main__':
    raise SystemExit(main())
