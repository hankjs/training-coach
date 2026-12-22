"""Capture ordinary inputs in the current, explicitly selected offline training matchup.

Requires the temporary tools/qa/AAATrainingCapture.lua and qa_native_frames.lua
helpers, installed outside the product package. No character-selection keys are sent.
"""
import argparse
import gzip
import json
import math
import re
import shlex
import subprocess
import time
from pathlib import Path, PurePosixPath

from .archive_io import digest, encode, save
from .cpu_match_audit import expected_absolute
from .training_export import check_boxes
from .official_routes import command as route_command

BUILD = 'steam-build:26450656'
PROTOCOL = 'footwork.training-capture.v1'
MASKS = {'classic': (16, 32, 64, 128, 256, 512, 18, 34, 66, 130, 258, 514),
         'modern': (16, 128, 256, 18, 130, 258)}
NATIVE_FIELDS = ('IsPause', 'IsMenuPause', 'IsSnapShotLoad', 'IsSnapShotLoadNext',
                 'IsSnapShotLoadedPause', 'IsMenuOpend')
_last_id = 0


def require(condition, message):
    if not condition:
        raise ValueError(message)


def request_id():
    global _last_id
    _last_id = max(_last_id + 1, time.time_ns() // 1_000_000)
    return _last_id


def plan(character, style, slot, opponent, opponent_style, build=BUILD, masks=None, tail=150, routes=None):
    require(type(character) is int and 1 <= character <= 255 and
            type(opponent) is int and 1 <= opponent <= 255, 'invalid fighter ID')
    require(style in MASKS and opponent_style in MASKS and type(slot) is int and slot in (1, 2),
            'invalid style or player slot')
    require(isinstance(build, str) and re.fullmatch(r'steam-build:[1-9][0-9]*', build), 'invalid build label')
    require(type(tail) is int and 60 <= tail <= 600, 'tail must be 60–600 frames')
    keys = list(MASKS[style] if masks is None else masks)
    require(keys and all(type(m) is int and m in MASKS[style] for m in keys) and len(set(keys)) == len(keys),
            'invalid or duplicate normal masks')
    pair = [character, style, opponent, opponent_style] if slot == 1 else [opponent, opponent_style, character, style]
    trials = [dict(name=f'normal-{character}-{style}-p{slot}-{mask}-2f', kind='special', slot=slot,
                   wait=16, tail=tail, command=[[mask, 2], [0, 1]]) for mask in keys]
    if routes is not None:
        require(slot==1 and masks is None and isinstance(routes,list) and routes and
                all(isinstance(r,str) for r in routes) and len(routes)==len(set(routes)),
                'extended inputs require unique labels and slot 1')
        trials = [dict(name=f'route-{character}-{style}-p1-{r}', kind='special', slot=1,
                       route=r, wait=16, tail=tail, command=route_command(style,r)) for r in routes]
    return dict(build=build, pair=pair, trials=trials)


def _context(c):
    return (c.get('mode') == 2 and c.get('allowed') is True and c.get('training_verified') is True
            and c.get('network_checked') is True and c.get('network_battle') is False)


def _pair(players):
    require(isinstance(players, list) and len(players) == 2, 'two native fighters required')
    return [v for p in players for v in (p['character'], p['style'])]


def _ready(result, expected, *, centered=True):
    require(result.get('pair') == expected['pair'] and result.get('build') == expected['build'],
            'current training fighters/build differ from request')
    require(result.get('paused') is False and result.get('recording_playing') is False
            and result.get('coach_enabled') is False and result.get('coach_panel') is False
            and result.get('buttons_released') is True and result.get('restore_busy') is False,
            'training is paused, busy or physical input is held')
    require(result.get('bits') in (64, 2112) and all(result['native'].get(k) is False for k in NATIVE_FIELDS),
            'native training menu/restore busy')
    inp = result['input']
    require(inp.get('ready') is True and inp.get('demo') is False and inp.get('pending') is False
            and inp.get('executor_active') is False, 'input interface is unavailable or busy')
    if centered:
        require(result.get('x') == [-1.5, 1.5], 'training positions are not centered; use native training reset')
    for i, p in enumerate(result['players']):
        require(p.get('facing_right') is (i == 0) and p.get('y') == 0 and p.get('state_name') in ('FOOTWORK', 'STAND')
                and all(p.get(k) == 0 for k in ('input_absolute', 'input_relative', 'hitstop', 'hitstun', 'blockstun')),
                'fighters are not in neutral grounded state')


class SSHTransport:
    """Existing QA run.json/status.json protocol over an explicitly supplied SSH host and directory."""
    def __init__(self, host, remote_dir, timeout=190, *, socket=None):
        self.options = ['-S',socket,'-o','ProxyCommand=false'] if socket else []
        require(host and not host.startswith('-') and remote_dir and PurePosixPath(remote_dir).is_absolute(),
                'SSH host and absolute remote QA directory required')
        self.host, self.directory, self.timeout = host, remote_dir.rstrip('/'), timeout

    def _ssh(self, command, payload=None):
        return subprocess.run(['ssh', *self.options, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', self.host, command],
                              input=payload, stdout=subprocess.PIPE, check=True, timeout=30).stdout

    def status(self):
        return json.loads(self._ssh('cat ' + shlex.quote(self.directory + '/status.json')))

    def submit(self, command):
        # Refuse stale/active requests under a remote submitter lock. QA marks
        # status busy before clearing run.json, eliminating the idle window.
        program = '''import fcntl,json,os,pathlib,sys,tempfile
d=pathlib.Path(sys.argv[1]); payload=sys.stdin.buffer.read(); cmd=json.loads(payload)
with (d/'.training-capture-submit.lock').open('a') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX)
 status=json.loads((d/'status.json').read_bytes())
 pending=json.loads((d/'run.json').read_bytes()) if (d/'run.json').exists() else {}
 if status.get('protocol')!=cmd.get('protocol') or status.get('state')!='idle' or pending or status.get('id')==cmd['id']:
  raise SystemExit('QA unavailable, busy, or duplicate request')
 with tempfile.NamedTemporaryFile(dir=d,delete=False) as f:
  f.write(payload); name=f.name
 os.replace(name,d/'run.json')
'''
        self._ssh('python3 -c ' + shlex.quote(program) + ' ' + shlex.quote(self.directory), encode(command).encode())

    def wait(self, ident):
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            try:
                status = self.status()
            except (subprocess.SubprocessError, ValueError):
                time.sleep(.5)
                continue
            if status.get('id') == ident and status.get('state') == 'idle':
                return status
            time.sleep(.5)
        raise TimeoutError(f'QA request {ident} has no idle receipt; do not resubmit until it completes')

    def original(self, name):
        require(re.fullmatch(r'special-\d+-[1-6]\.json', name), 'invalid QA original filename')
        remote = shlex.quote(self.directory + '/' + name)
        header, _, compressed = self._ssh('sha256sum < '+remote+' && gzip -1c '+remote).partition(b'\n')
        sha=header.decode().split()[0]
        return sha, compressed


def _run(transport, directory, request):
    command = dict(id=request_id(), protocol=PROTOCOL, **request)
    directory.mkdir(parents=True, exist_ok=True)
    save(directory / f'request-{command["id"]}.json', encode(command).encode(), immutable=True)
    transport.submit(command)
    result = transport.wait(command['id'])
    return _receipt(directory, command, result)


def _receipt(directory, command, result):
    require(result.get('id') == command['id'] and result.get('protocol') == PROTOCOL and result.get('state') == 'idle',
            'QA response identity or protocol differs')
    row = dict(command=command, result=result)
    save(directory / f'receipt-{command["id"]}.json', encode(row).encode(), immutable=True)
    return row


def recover_latest(transport, output):
    """Preserve the last remote response before a new request replaces it."""
    status = transport.status()
    require(isinstance(status, dict) and status.get('protocol') == PROTOCOL,
            'QA status protocol differs')
    ident = status.get('id')
    require(type(ident) is int and 0 <= ident <= 9999999999999, 'invalid QA status identity')
    paths = list(Path(output).rglob(f'request-{ident}.json')) if ident else []
    require(len(paths) <= 1, f'ambiguous local QA request {ident}')
    if not paths:
        require(status.get('state') == 'idle', 'another QA request is active')
        return None
    path = paths[0]
    command = json.loads(path.read_bytes())
    require(command.get('id') == ident and command.get('protocol') == PROTOCOL,
            'local QA request identity differs')
    if status.get('state') != 'idle':
        status = transport.wait(ident)
    receipt_path = path.with_name(f'receipt-{ident}.json')
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_bytes())
        result = receipt['result']
        require(receipt['command'] == command and result.get('id') == ident and
                result.get('protocol') == PROTOCOL and result.get('state') == 'idle',
                'request/receipt differs')
        return receipt
    # A restarted QA may retain the old ID but lose its response metadata.
    require(status.get('error') or 'trial' in status or 'paths' in status,
            f'QA request {ident} lost its response; recover its originals before continuing')
    return _receipt(path.parent, command, status)


def probe_current(transport, output, *, build=BUILD):
    # An unbound probe is read-only and can diagnose non-centered, paused or
    # busy training before the caller decides to make a native menu change.
    recover_latest(transport, output)
    receipt = _run(transport, Path(output) / 'probes', dict(probe=True))
    result = receipt['result']
    require(not result.get('error') and _context(result.get('context', {})), 'offline training probe failed')
    pair = _pair(result['players'])
    require(pair[1] in MASKS and pair[3] in MASKS and all(type(k) is int and 1 <= k <= 255 for k in pair[::2]),
            'unknown native character or style')
    require(result.get('pair') == pair and isinstance(result.get('build'), str) and result.get('battle'),
            'probe fighter/build/battle identity missing')
    if build is not None:
        require(result['build'] == build, f'expected {build}, observed {result["build"]}; verify updated QA adapter')
    return dict(pair=pair, build=result['build'], battle=result['battle'], result=result)


def validate_original(data, trial, expected, battle=None):
    t, frames, summary = data['trial'], data['frames'], data['summary']
    require(all(t.get(k) == v for k, v in trial.items()), 'original trial differs from request')
    mask = trial['command'][-2][0]
    if 'route' in trial:
        require(trial['slot']==1 and trial['command']==route_command(expected['pair'][1],trial['route']),
                'route differs from canonical command')
    else:
        require('route' not in t and trial['command']==[[mask,2],[0,1]], 'invalid normal')
    steps = [dict(relative_mask=k, frames=n) for k,n in ((0,trial['wait']), *trial['command'], (0,trial['tail']))]
    inputs = [0]+[s['relative_mask'] for s in steps for _ in range(s['frames'])]+[0]*3
    total = len(inputs)-4
    require(t.get('steps') == steps and t.get('total') == total and len(frames) == total + 4
            and summary.get('status') == 'completed' and summary.get('total') == total
            and summary.get('native', {}).get('samples') == len(frames)
            and summary['native'].get('hook') == 'app.BattleFlow.UpdateFrameEnd():pre'
            and summary['native'].get('source') == frames[-1].get('source_frame'), 'incomplete native input capture')
    baseline = frames[0]
    require(baseline.get('battle_instance') and baseline.get('segment_key') and
            (battle is None or baseline['battle_instance'] == battle), 'battle identity changed')
    slot = trial['slot'] - 1
    for i, frame in enumerate(frames):
        require(frame.get('build_label') == expected['build'] and _context(frame.get('context', {}))
                and frame.get('recording_playing') is False and frame.get('paused') is (i == 0)
                and _pair(frame['players']) == expected['pair'], f'context changed at {i}')
        require(all(frame[k] == baseline[k] for k in ('battle_instance', 'segment_key', 'round'))
                and all(frame[k] == baseline[k] + i for k in ('frame', 'source_frame')), f'clock changed at {i}')
        actor, foe = frame['players'][slot], frame['players'][1-slot]
        value = inputs[i]
        absolute = expected_absolute(value,frames[max(i-1,0)]['players'][slot]['facing_right'])
        require(absolute is not None and actor.get('input_absolute') == absolute and actor.get('input_relative') == value and
                foe.get('input_absolute') == foe.get('input_relative') == 0, f'input readback differs at {i}')
        for p in (actor, foe):
            check_boxes(p['boxes'])
            motion = p.get('qa_motion', {})
            require(all(isinstance(motion.get(k), dict) and all(type(motion[k].get(axis)) in (int, float) and math.isfinite(motion[k][axis])
                        for axis in ('x', 'y', 'z')) for k in ('pos', 'pos_old', 'speed')), f'native movement missing at {i}')
    require([p['x'] for p in baseline['players']] == [-1.5, 1.5] and
            [p['facing_right'] for p in baseline['players']] == [True, False], 'unexpected baseline position/facing')
    return dict(mask=mask, frames=len(frames), source_frame=baseline['source_frame'])


def _archive(transport, directory, name):
    target = directory / (name + '.gz')
    checksum = target.with_name(target.name + '.sha256')
    if target.exists() and checksum.exists():
        raw = gzip.decompress(target.read_bytes())
        sha = digest(raw)
        require(checksum.read_text().strip() == sha, f'archive checksum differs: {target.name}')
        return target, sha, json.loads(raw)
    sha, compressed = transport.original(name)
    raw = gzip.decompress(compressed)
    require(re.fullmatch(r'[0-9a-f]{64}', sha) and digest(raw) == sha, f'remote SHA differs: {name}')
    if target.exists():
        require(gzip.decompress(target.read_bytes()) == raw, f'previous archive differs: {name}')
    else:
        save(target, compressed, immutable=True)
    save(checksum, (sha + '\n').encode(), immutable=True)
    return target, sha, json.loads(raw)


def _collect(transport, directory, receipt, expected, completed):
    command, result = receipt['command'], receipt['result']
    require(command.get('protocol') == PROTOCOL and result.get('protocol') == PROTOCOL
            and result.get('id') == command.get('id') and result.get('state') == 'idle'
            and command.get('pair') == expected['pair'] and command.get('build') == expected['build'],
            'capture receipt identity differs')
    paths = result.get('paths') or []
    trials = command['trials']
    require(isinstance(paths, list) and len(paths) <= len(trials), 'invalid completed path list')
    for i, path in enumerate(paths, 1):
        name = f'special-{command["id"]}-{i}.json'
        require(path == 'FootworkCoach/native_moves/' + name, 'unexpected remote capture path')
        target, sha, data = _archive(transport, directory, name)
        try:
            row = validate_original(data, trials[i-1], expected, command.get('battle'))
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f'{target}: {exc}') from exc
        row.update(file=str(target.resolve()), sha256=sha)
        if 'route' in trials[i-1]:
            row['route']=trials[i-1]['route']
        completed[row.get('route',row['mask'])] = row
    return result.get('error') or ('incomplete QA batch' if len(paths) != len(trials) else None)


def capture_current(transport, output, *, character, style, slot, opponent, opponent_style,
                    build=BUILD, masks=None, tail=150, reset_position=None, routes=None):
    expected = plan(character, style, slot, opponent, opponent_style, build, masks, tail, routes)
    directory = Path(output) / f'{character}-{style}-p{slot}'
    directory.mkdir(parents=True, exist_ok=True)
    completed = {}
    wanted = {t.get('route',t['command'][0][0]): t for t in expected['trials']}
    # Recover completed originals from immutable receipts, including a batch
    # that was interrupted after its response but before all downloads.
    for path in sorted(directory.glob('request-*.json')):
        command = json.loads(path.read_bytes())
        if command.get('build') != build or command.get('pair') != expected['pair']:
            continue
        trials = command.get('trials', [])
        if not trials or any(t.get('tail') != tail or t.get('slot') != slot for t in trials):
            continue
        prior = plan(character, style, slot, opponent, opponent_style, build,
                     masks=[t['command'][0][0] for t in trials] if routes is None else None, tail=tail,
                     routes=[t.get('route') for t in trials] if routes is not None else None)
        require(prior['trials'] == trials, 'archived request contains an unsupported plan')
        receipt_path = directory / f'receipt-{command["id"]}.json'
        if not receipt_path.exists():
            recover_latest(transport, output)
            if not receipt_path.exists():
                continue
        receipt = json.loads(receipt_path.read_bytes())
        require(receipt['command'] == command, 'request/receipt differs')
        _collect(transport, directory, receipt, expected, completed)
    pending = [t for mask, t in wanted.items() if mask not in completed]
    longest = max(sum(n for _,n in t['command']) for t in expected['trials'])
    max_batch = min(6, max(1, 1100 // (tail + 20 + longest)))
    for i in range(0, len(pending), max_batch):
        probe = probe_current(transport, output, build=build)
        # Idle motion can shift the actor while the previous six files transfer.
        if reset_position is not None and probe['result'].get('x') != [-1.5, 1.5]:
            _ready(probe['result'], expected, centered=False)
            positions = probe['result'].get('x')
            require(positions == [p['x'] for p in probe['result']['players']]
                    and all(type(x) in (int,float) and math.isfinite(x) for x in positions),
                    'invalid training coordinates')
            reset_position()
            probe = probe_current(transport, output, build=build)
        _ready(probe['result'], expected)
        request = dict(build=build, pair=expected['pair'], battle=probe['battle'], trials=pending[i:i+max_batch])
        receipt = _run(transport, directory, request)
        error = _collect(transport, directory, receipt, expected, completed)
        require(not error, f'QA batch {receipt["command"]["id"]} failed: {error}; completed originals retained')
    return dict(build=build, pair=expected['pair'], slot=slot,
                rows=[completed[mask] for mask in wanted])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--character', type=int, required=True)
    parser.add_argument('--style', choices=MASKS, required=True)
    parser.add_argument('--slot', type=int, choices=(1, 2), required=True)
    parser.add_argument('--opponent', type=int, required=True)
    parser.add_argument('--opponent-style', choices=MASKS, required=True)
    parser.add_argument('--build', default=BUILD)
    parser.add_argument('--masks', type=int, nargs='+')
    parser.add_argument('--tail', type=int, default=150)
    parser.add_argument('--ssh-host')
    parser.add_argument('--remote-dir')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    kwargs = {k: getattr(args, k) for k in ('character', 'style', 'slot', 'opponent', 'opponent_style', 'build', 'masks', 'tail')}
    result = plan(**kwargs) if args.dry_run else capture_current(SSHTransport(args.ssh_host, args.remote_dir), args.output, **kwargs)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
