"""Compare measured ground commands across controls, never infer equivalent damage."""
import argparse
from collections import defaultdict
import csv
from itertools import groupby
import json
from pathlib import Path

from .archive_io import digest, encode, save
from .motion_index import fixed, relative_boxes, samples
from .roster_commands import BUTTONS, DIRECTIONS
from .special_trials import validate

MODERN = {16: 'L', 32: 'SP', 128: 'M', 256: 'H'}
DIRECTION = {v: k for k, v in DIRECTIONS.items()}


def notation(command, style):
    """Only a grounded, uninterrupted directional sequence and a single tap."""
    if (not command or any(n != 2 or mask & ~15 for mask, n in command[:-1])
            or command[-1][1] != 2 or any((k & 15) not in DIRECTION for k, _ in command)):
        return None
    sequence = ''.join(DIRECTION[mask & 15] for mask, _ in command)
    if sequence == '252':
        sequence = '22'
    if any(c in sequence for c in '789') or ('5' in sequence and sequence != '5'):
        return None
    buttons = MODERN if style == 'modern' else {v: k for k, v in BUTTONS.items()}
    mask = command[-1][0] & ~15
    if not mask or mask & ~sum(buttons):
        return None
    return '+'.join(([sequence] if sequence != '5' else []) + [s for k, s in buttons.items() if k & mask])


def segment(players, press):
    start = next((i for i in range(press, len(players)) if players[i]['action_id'] >= 600), None)
    if start is None or players[start-1]['action_id'] >= 600 or players[start]['action_frame'] != 0:
        return None
    if players[start]['state_name'] not in ('ATCK', 'SPECIAL', 'SUPER'):
        return None
    # Idle can keep the old action ID. Do not derive cancel windows from this boundary.
    end = next((i for i in range(start+1, len(players)) if players[i]['state_name'] == 'FOOTWORK'), None)
    if end is not None:
        return start, end


def observe(data, build, sha):
    slot, name, press, expected, actual = validate(data)
    frames = data['frames']
    actor = slot - 1
    other = 1 - actor
    initial = frames[0]['players']
    style = initial[actor]['style']
    command = notation(data['trial']['command'], style)
    if not command or initial[actor]['character'] != 32:
        return
    # Independently validate source continuity, input, mode and build.
    for _ in samples(data, build, 'special'):
        pass
    players = [f['players'][actor] for f in frames]
    bounds = segment(players, press)
    if bounds is None:
        return
    start, end = bounds
    if expected is not None and actual != start:
        # Legacy shortcuts use the base action; match only documented branch IDs.
        alternatives = {'ingrid-1217': 1218, 'ingrid-1200': 1201, 'ingrid-969': 970}
        if alternatives.get(name) != players[start]['action_id']:
            return
    series = players[start:end]
    direction = 1 if series[0]['facing_right'] else -1
    rects = [(relative_boxes(p, 'hurt'), relative_boxes(p, 'strike')) for p in series]
    if any(a is None or b is None for a, b in rects):
        return
    clock = [(p['action_id'], p['action_frame'], p['hitstop'], p['state_name']) for p in series]
    shape = [(direction*(fixed(p['x']) - fixed(series[0]['x'])), fixed(p['y']), box)
             for p, box in zip(series, rects)]
    lost = sum(max(0, a['players'][other]['hp'] - b['players'][other]['hp'])
               for a, b in zip(frames, frames[1:]))
    return dict(style=style, command=command, recipe=name, wait=data['trial']['wait'],
                sha=sha, expected=expected, slot=slot, opponent=initial[other]['character'], loss=lost,
                actions=[key for key, _ in groupby(p['action_id'] for p in series)],
                frames=len(series), button_to_start=start-press,
                clock=digest(encode(clock).encode()), body=digest(encode(shape).encode()))


def summarize_recipe(rows):
    """A repeated input route can have different observed motion and rectangles."""
    if {r['wait'] for r in rows} != {16, 33}:
        return None
    if len({encode({k: v for k, v in r.items() if k not in ('sha', 'wait', 'body')}) for r in rows}) != 1:
        return None
    by_source = {r['sha']: r['body'] for r in rows}
    if len(by_source) < 2 or len({(r['sha'], r['wait'], r['body']) for r in rows}) != len(by_source):
        return None
    one = {k: v for k, v in rows[0].items() if k not in ('sha', 'wait')}
    one['sources'] = sorted(by_source)
    one['body_by_source'] = dict(sorted(by_source.items()))
    if len(set(by_source.values())) != 1:
        one['body'] = None
    return one


def paired(rows, build):
    groups = defaultdict(list)
    for row in rows:
        groups[row['recipe']].append(row)
    stable = defaultdict(list)
    for group in groups.values():
        one = summarize_recipe(group)
        if one:
            stable[one['style']].append(one)
    result = []
    for c in stable['classic']:
        for m in stable['modern']:
            if c['actions'] != m['actions']:
                continue
            result.append(dict(character='ingrid', build=build, action_id=c['actions'][0],
                               classic=c['command'], modern=m['command'], observations=[c,m],
                               same_action_clock=c['clock']==m['clock'],
                               same_actor_motion_and_boxes=c['body'] is not None and c['body']==m['body']
                               and c['clock']==m['clock'],
                               same_opponent=c['opponent']==m['opponent'],
                               scope='observed_actor_segment_only', damage_transfer_allowed=False))
    for c in stable['classic']:
        expected = c.get('expected')
        if expected is None or expected == c['actions'][0]:
            continue
        alternatives = [o for o in stable['classic'] if o['actions'][0] == expected
                        and o['command'] != c['command']]
        if alternatives:
            result.append(dict(character='ingrid', build=build, action_id=expected,
                               classic=c['command'], modern=None, evidence_kind='observed_conflict',
                               observed_action_ids=c['actions'], observations=[c, *alternatives],
                               scope='observed_ground_setup_only', damage_transfer_allowed=False))
    return result


def run(root):
    folder = root/'derived'
    build = json.loads((folder/'motion-index.json').read_bytes())['build']
    rows = []
    excluded = set()
    with (folder/'special-audit.csv').open(encoding='utf-8-sig') as stream:
        for record in csv.DictReader(stream):
            if not record['试验'].startswith(('ingrid-', 'roster-32-', 'reference-32-')):
                continue
            payload = (root/'raw'/record['原始文件']).read_bytes()
            sha = digest(payload)
            if sha != record['SHA256']:
                raise ValueError('Source changed')
            data = json.loads(payload)
            if data['trial']['name'] != record['试验']:
                raise ValueError('Recipe mismatch')
            observed = observe(data, build, sha)
            if observed:
                rows.append(observed)
            else:
                excluded.add(record['试验'])
    result = paired([r for r in rows if r['recipe'] not in excluded], build)
    save(folder/'control-evidence.json', encode(result).encode())
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    results = run(parser.parse_args().root)
    pairs = [r for r in results if r['modern']]
    print(len(pairs), 'measured input pairs,', len({r['action_id'] for r in pairs}),
          'entry actions,', len(results)-len(pairs), 'conflicts')
