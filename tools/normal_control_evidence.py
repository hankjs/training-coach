"""Associate classic and modern normals only from archived native input traces."""
import argparse
import csv
from collections import defaultdict
from contextlib import closing, ExitStack
from itertools import groupby
import json
from pathlib import Path
import sqlite3
import tempfile

from .archive_io import digest, encode, save
from .motion_index import fixed, normal_blocks, relative_boxes, samples
from .special_trials import validate as validate_special

MODERN = {16: 'L', 128: 'M', 256: 'H'}
DIRECT = {0: '', 2: '2+', 6: '3+'}
SPECIAL_NORMALS = {
    'ingrid-ext-j8-l': 'j.L', 'ingrid-ext-j8-m': 'j.M', 'ingrid-ext-j8-h': 'j.H',
    'ingrid-ext-5-618': 'H', 'ingrid-ext-3-643': '3+H',
}
MEMORY_SNAPSHOT_LIMIT = 384 * 1024 * 1024


def modern_notation(mask, airborne):
    button = MODERN.get(mask & ~15)
    direction = mask & 15
    if button is None:
        return None
    if airborne:
        return 'j.' + button if direction == 0 else None
    return DIRECT[direction] + button if direction in DIRECT else None


def special_normal_notation(recipe, mask):
    expected = SPECIAL_NORMALS.get(recipe)
    if expected is not None and modern_notation(mask, expected.startswith('j.')) == expected:
        return expected
    return None


def validate_special_normal(data, build, start, mask, command):
    """Recheck the exact direct-normal recipe and its native button readback."""
    slot, recipe, button, _, observed = validate_special(data)
    if (slot != 1 or start != button or observed != start
            or special_normal_notation(recipe, mask) != command):
        return False
    for row in samples(data, build, 'special'):
        *_, loss, drive, super_meter, hitstop, hitstun, blockstun, hurt, strike = row
        if loss or hitstop or hitstun or blockstun:
            return False
    return True


def trace(data, side, start, action, mask, notation, sha):
    """The attack can end beyond the capture; retain only its observed frames."""
    frames = data['frames']
    if start < 1 or start + 2 > len(frames):
        return None
    actor = side - 1
    players = [f['players'][actor] for f in frames]
    previous, first = players[start - 1:start + 1]
    if (previous['state_name'] == 'ATCK' or previous['input_relative'] & ~15
            or first['action_id'] != action or first['action_frame'] != 0
            or (first['y'] > 0) != notation.startswith('j.')
            or any(p['input_relative'] != mask for p in players[start:start+2])):
        return None
    stop = next((i for i in range(start, len(players))
                 if players[i]['state_name'] != 'ATCK'), len(players))
    attack = players[start:stop]
    if not attack or any(p['input_relative'] for p in attack[2:]):
        return None
    if any(a['action_id'] == b['action_id'] and a['action_frame'] + 1 != b['action_frame']
           for a, b in zip(attack, attack[1:])):
        return None
    if any(p['hitstop'] or p['hitstun'] or p['blockstun']
           or p['hp'] != frames[start-1]['players'][j]['hp']
           for f in frames[start:stop] for j, p in enumerate(f['players'])):
        return None
    boxes = [(relative_boxes(p, 'hurt'), relative_boxes(p, 'strike')) for p in attack]
    if (any(hurt is None or strike is None for hurt, strike in boxes)
            or not any(strike for _, strike in boxes)
            or any(p['facing_right'] != first['facing_right'] for p in attack)):
        return None
    clock = [(p['action_id'], p['action_frame'], p['hitstop']) for p in attack]
    direction = 1 if first['facing_right'] else -1
    body = [(direction * (fixed(p['x']) - fixed(first['x'])), fixed(p['y']), box)
            for p, box in zip(attack, boxes)]
    segments = []
    for key, rows in groupby(attack, key=lambda p: p['action_id']):
        action_frames = [p['action_frame'] for p in rows]
        segments.append(dict(action_id=key, first=action_frames[0], last=action_frames[-1]))
    anchor = frames[0]
    return dict(sha=sha, slot=side, style=first['style'], command=notation,
                character=first['character'], opponent=frames[start]['players'][1-actor]['character'],
                origin=(anchor['battle_instance'], anchor['segment_key'], anchor['source_frame']),
                input_source_frame=frames[start]['source_frame'], input_mask=mask,
                actions=[r['action_id'] for r in segments], segments=segments,
                frames=len(attack), complete=stop < len(players), loss=0,
                button_to_start=0, clock=digest(encode(clock).encode()),
                body=digest(encode(body).encode()), clock_track=clock, body_track=body)


def read_source(root, file, sha):
    payload = (root / 'raw' / file).read_bytes()
    if digest(payload) != sha:
        raise ValueError('Source changed: ' + file)
    return json.loads(payload)


def validate_measure(data, build, start, mask):
    """Check the native two-frame tap and the neutral setup in a reach sample."""
    trial, frames = data['trial'], data['frames']
    walk, wait = trial['walk'], trial['wait']
    if (walk < 1 or wait < 3 or trial['mask'] != mask
            or start != walk + wait + 1 or len(frames) < start + 30):
        return False
    actor, target = frames[start-1]['players']
    dummy = target['input_relative']
    if (actor['action_id'] != 11 or actor['state_name'] != 'FOOTWORK'
            or actor['input_relative'] != 0 or not actor['facing_right']
            or target['facing_right'] or actor['y'] != 0 or target['y'] != 0
            or dummy not in (0, 2) or target['state_name'] not in ('FOOTWORK', 'SIT')):
        return False
    for _ in samples(data, build, 'measure'):
        pass
    for i, frame in enumerate(frames):
        a, b = frame['players']
        expected = 4 if 1 <= i <= walk else mask if start <= i < start+2 else 0
        absolute = (expected & ~12) | ((expected & 4) << 1) | ((expected & 8) >> 1)
        if (frame['paused'] != (i == 0) or not frame['objects']['known']
                or frame['objects']['count'] != 0 or not a['facing_right'] or b['facing_right']
                or a['input_relative'] != expected or a['input_absolute'] != absolute
                or b['input_relative'] != dummy or b['input_absolute'] != dummy
                or any(p['hp'] != original['hp'] or p['hitstop'] or p['hitstun'] or p['blockstun']
                       for p, original in ((a, actor), (b, target)))):
            return False
    return True


def capture_observations(data, build, kind, sha):
    """Recover every direct normal in a validated raw capture in one read."""
    if kind == 'normals':
        pose = data['trial']['pose']
        masks = {command: mask for command, steps in normal_blocks(pose)
                 for mask, _ in steps if mask & ~15}
        result = []
        for row in samples(data, build, kind):
            start, side, _, command, _, _, action, action_frame = row[:8]
            mask = masks.get(command)
            if side != 2 or action_frame != 0 or mask is None:
                continue
            actor = data['frames'][start]['players'][1]
            if actor['input_relative'] != mask or actor['state_name'] != 'ATCK':
                continue
            record = trace(data, side, start, action, mask, command, sha)
            if record and record['complete'] and record['style'] == 'classic':
                result.append(record)
        return result

    if kind == 'measure':
        trial = data['trial']
        start = trial['walk'] + trial['wait'] + 1
        mask = trial['mask']
        command = modern_notation(mask, False)
        if command is None or not validate_measure(data, build, start, mask):
            return []
    elif kind == 'special':
        recipe = data['trial']['name']
        if recipe not in SPECIAL_NORMALS:
            return []
        start = next((i for i, f in enumerate(data['frames'])
                      if f['players'][0]['input_relative'] & ~15), None)
        if start is None:
            return []
        mask = data['frames'][start]['players'][0]['input_relative']
        command = special_normal_notation(recipe, mask)
        if command is None or not validate_special_normal(data, build, start, mask, command):
            return []
    else:
        return []
    action = data['frames'][start]['players'][0]['action_id']
    record = trace(data, 1, start, action, mask, command, sha)
    return [record] if record and record['style'] == 'modern' else []


def classic_observations(root, db, build, actors):
    """Read the normal audit, then independently check the actual input onset."""
    result = defaultdict(list)
    cache = {}
    with (root/'derived'/'normal-audit.csv').open(encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            if row['版本'] != build:
                raise ValueError('Wrong normal audit build')
            if row['状态'] != '已观测' or row['预定指令'] != row['指令参考']:
                continue
            if int(row['编号']) not in actors:
                continue
            notation = row['预定指令']
            pose = 'jump' if notation.startswith('j.') else 'crouch' if notation.startswith('2+') else 'stand'
            steps = dict(normal_blocks(pose)).get(notation)
            if not steps:
                continue
            mask = next(k for k, _ in steps if k & ~15)
            cid, action, sha = int(row['编号']), int(row['起手动作']), row['SHA256']
            matches = db.execute("""
                SELECT file,idx,source_frame FROM observed
                WHERE sha=? AND kind='normals' AND side=2 AND character=?
                    AND movement=? AND action=? AND action_frame=0 AND input_relative=?
                """, (sha, cid, notation, action, mask)).fetchall()
            if len(matches) != 1:
                continue
            file, start, source_frame = matches[0]
            if sha not in cache:
                data = read_source(root, file, sha)
                for _ in samples(data, build, 'normals'):
                    pass
                cache[sha] = data
            data = cache[sha]
            if data['frames'][start]['source_frame'] != source_frame:
                raise ValueError('Source frame differs from index')
            observation = trace(data, 2, start, action, mask, notation, sha)
            if (observation and observation['character'] == cid and observation['style'] == 'classic'
                    and observation['complete'] and observation['frames'] == int(row['动作实测帧数'])):
                group = result[(cid, row['对手'], notation, action)]
                if not any(r['sha'] == sha or r['origin'] == observation['origin'] for r in group):
                    group.append(observation)
    return result


def modern_candidates(db, action, cid):
    """Only the actual controlled side, at its observed first action frame."""
    marks = ','.join('?' for _ in SPECIAL_NORMALS)
    return db.execute(f"""
        SELECT o.file,o.sha,o.kind,o.idx,o.input_relative,o.source_frame,c.recipe
        FROM observed o LEFT JOIN commands c ON c.capture=o.capture
        WHERE o.side=1 AND o.character=? AND o.action=? AND o.action_frame=0
            AND ((o.kind='measure') OR
                (o.kind='special' AND c.slot=1 AND c.button_idx=o.idx
                    AND c.recipe IN ({marks})))
            AND (o.input_relative & ~15) IN (16,128,256)
            AND NOT EXISTS(SELECT 1 FROM samples s WHERE s.capture=o.capture
                AND (s.loss>0 OR s.hitstop>0 OR s.hitstun>0 OR s.blockstun>0))
        ORDER BY o.capture
        """, (cid, action, *SPECIAL_NORMALS))


def modern_observations(root, db, build, cid, action):
    """Independent raw recordings with a single direct modern button press."""
    observations = defaultdict(list)
    for file, sha, kind, start, mask, source_frame, recipe in modern_candidates(db, action, cid):
        notation = special_normal_notation(recipe, mask) if kind == 'special' else modern_notation(mask, False)
        if notation is None:
            continue
        data = read_source(root, file, sha)
        initial = data['frames'][0]
        if initial['build_label'] != build or data['frames'][start]['source_frame'] != source_frame:
            raise ValueError('Source differs from index')
        try:
            if kind == 'measure':
                if not validate_measure(data, build, start, mask):
                    continue
            else:
                if not validate_special_normal(data, build, start, mask, notation):
                    continue
            observation = trace(data, 1, start, action, mask, notation, sha)
        except ValueError:
            # E.g. a reach sample with contact or an incomplete strike is
            # insufficient for this particular actor-segment comparison.
            continue
        if (not observation or observation['style'] != 'modern'
                or observation['character'] != cid):
            continue
        prior = observations[notation]
        if any(r['sha'] == sha or r['origin'] == observation['origin'] for r in prior):
            continue
        prior.append(observation)
    return {notation: rows for notation, rows in observations.items() if len(rows) >= 2}


def matches_segment(reference, other, kind):
    """A partial recording may confirm a prefix of a complete observation."""
    if other['frames'] > reference['frames']:
        return False
    if other['complete'] and (not reference['complete'] or other['frames'] != reference['frames']):
        return False
    track = kind + '_track'
    if other['frames'] == reference['frames']:
        return other[kind] == reference[kind]
    return other[track] == reference[track][:other['frames']]


def summary(rows):
    variants = defaultdict(list)
    for r in rows:
        variants[(r['clock'], r['body'], r['complete'])].append(r)
    selected = sorted(rows, key=lambda r: (r['complete'], r['frames']), reverse=True)[:2]
    repeated = [group for group in variants.values() if len(group) >= 2 and group[0]['complete']]
    if not repeated and not any(r['complete'] for r in rows):
        repeated = [group for group in variants.values() if len(group) >= 2]
    if repeated:
        selected = max(repeated, key=lambda group: group[0]['frames'])[:2]
    first = selected[0]
    stable_clock = all(matches_segment(first, r, 'clock') for r in rows)
    stable_body = all(matches_segment(first, r, 'body') for r in rows)
    return dict(style=first['style'], command=first['command'], slot=first['slot'],
                sources=sorted(r['sha'] for r in selected), samples=len(selected),
                reviewed_samples=len(rows), actor_segment_variants=[
                    dict(samples=len(group), example_sha=group[0]['sha'],
                         segments=group[0]['segments'], complete=group[0]['complete'],
                         same_clock_prefix=matches_segment(first, group[0], 'clock'),
                         same_body_prefix=matches_segment(first, group[0], 'body'))
                    for group in variants.values()],
                opponent=first['opponent'], opponents=sorted({r['opponent'] for r in rows}),
                actions=first['actions'], frames=min(r['frames'] for r in selected),
                complete=all(r['complete'] for r in selected), loss=0, button_to_start=0,
                clock=first['clock'] if stable_clock else None,
                body=first['body'] if stable_body else None,
                reviewed_traces=[{k: r[k] for k in ('sha', 'input_source_frame', 'input_mask')}
                                 for r in rows],
                traces=[{k: r[k] for k in ('sha', 'segments', 'frames', 'complete',
                                           'input_source_frame', 'input_mask')} for r in selected])


def pair(character, build, classic, modern):
    if (not classic or len({r['sha'] for r in modern}) < 2
            or len({r['origin'] for r in modern}) < 2):
        return None
    if (len({r['character'] for r in classic + modern}) != 1
            or len({r['command'] for r in classic}) != 1
            or len({r['command'] for r in modern}) != 1
            or any(r['style'] != 'classic' for r in classic)
            or any(r['style'] != 'modern' for r in modern)):
        return None
    c, m = summary(classic), summary(modern)
    if (c['actions'][0] != m['actions'][0]
            or any(r['actions'][0] != c['actions'][0] for r in classic + modern)):
        return None
    complete = c['complete'] and m['complete']
    same_clock = complete and c['clock'] is not None and c['clock'] == m['clock']
    same_body = same_clock and c['body'] is not None and c['body'] == m['body']
    return dict(character=character, build=build, action_id=c['actions'][0],
                classic=c['command'], modern=m['command'], observations=[c, m],
                same_action_clock=same_clock, same_actor_motion_and_boxes=same_body,
                same_opponent=len(set(c['opponents'] + m['opponents'])) == 1,
                evidence_strength='native_input_readback_repeated_modern',
                scope='observed_actor_segment_only', damage_transfer_allowed=False,
                limitations=['Each input was observed in its recorded pose and control style.',
                             'A clipped or different actor segment does not establish full motion equivalence.',
                             'Command identity does not establish damage, cancel or matchup equivalence.'])


def collect(root, db, build):
    # The current archive's validated modern side is Ingrid.
    actors = {r[0] for r in db.execute("SELECT DISTINCT character FROM samples WHERE side=1")}
    classics = classic_observations(root, db, build, actors)
    result = []
    for (cid, name, _, action), classic in sorted(classics.items()):
        for modern in modern_observations(root, db, build, cid, action).values():
            matched = pair(name, build, classic, modern)
            if matched:
                result.append(matched)
    return result


def run(root):
    root = Path(root).resolve()
    meta = json.loads((root/'derived'/'motion-index.json').read_bytes())
    # Query a consistent snapshot (including WAL) without random reads from
    # the external drive. Larger archives fall back to a temporary disk copy.
    with ExitStack() as stack:
        uri = (root/meta['file']).as_uri()+'?mode=ro'
        source = stack.enter_context(closing(sqlite3.connect(uri, uri=True)))
        source.execute('BEGIN')
        pages, = source.execute('PRAGMA page_count').fetchone()
        page_size, = source.execute('PRAGMA page_size').fetchone()
        path = ':memory:'
        if pages * page_size > MEMORY_SNAPSHOT_LIMIT:
            directory = stack.enter_context(tempfile.TemporaryDirectory(dir=root, prefix='.normal-control-'))
            path = Path(directory)/'motion.sqlite3'
        db = stack.enter_context(closing(sqlite3.connect(path)))
        source.backup(db)
        source.close()
        db.execute('PRAGMA query_only=ON')
        return collect(root, db, meta['build'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--save', action='store_true', help='Write derived/normal-control-evidence.json')
    args = parser.parse_args()
    result = run(args.root)
    if args.save:
        save(args.root/'derived/normal-control-evidence.json', encode(result).encode())
        print(len(result), 'observed normal command pairs')
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
