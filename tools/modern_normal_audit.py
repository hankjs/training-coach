"""Audit two-tick Modern training buttons against a build-local normal mapping."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path

from .archive_io import digest, encode, save
from .cpu_match_audit import BUILD, integer, number, require
from .match_execution import NormalMappings

BUTTONS = {16: 'L', 128: 'M', 256: 'H', 18: '2+L', 130: '2+M', 258: '2+H'}
ROSTER = set(range(1, 23)) | set(range(25, 32))


def attack_segments(frames, start, active):
    """Retain only a clean uninterrupted attack ending within the observation."""
    segments = []
    for index in range(start, len(frames)):
        frame = frames[index]
        actor, foe = frame['players']
        if (actor['facing_right'] is not True or foe['facing_right'] is not False
                or frame['objects']['known'] is not True
                or frame['objects']['count'] != 0
                or any(p[k] != 0 for p in (actor, foe) for k in ('hitstop', 'hitstun', 'blockstun'))):
            return []
        if actor['state_name'] != 'ATCK':
            return segments if index > active and actor['state_name'] in ('STAND', 'FOOTWORK') else []
        action, tick = actor['action_id'], actor['action_frame']
        if not integer(action) or action < 0 or not number(tick) or tick < 0 or tick % 1:
            return []
        if not segments or segments[-1]['action_id'] != action:
            segments.append(dict(action_id=action, first=tick, last=tick))
        elif tick != segments[-1]['last']+1:
            return []
        else:
            segments[-1]['last'] = tick
    return []


def observe(data, cid, mask):
    """Establish the onset and first strike, without inferring a hit or recovery."""
    from .compile_match_normals import rounded_rect
    trial, frames = data['trial'], data['frames']
    require(cid in ROSTER and mask in BUTTONS and trial['slot'] == 1 and
            trial['command'] == [[mask, 2], [0, 1]] and data['summary']['status'] == 'completed',
            'not a completed direct Modern input')
    wait = trial['wait']
    require(integer(wait) and wait > 0 and len(frames) == trial['total'] + 4, 'incomplete input interval')
    tail = trial['tail']
    require(integer(tail) and tail >= 0 and trial['total'] == wait + 3 + tail and
            trial['steps'] == [dict(frames=n, relative_mask=m) for m,n in
                               ((0, wait), (mask, 2), (0, 1), (0, tail))], 'input steps differ')
    start = wait + 1
    require(len(frames) > start + 2, 'release missing')
    first = frames[0]
    require(first['battle_instance'] and first['segment_key'], 'no battle identity')
    before = frames[start-1]['players'][0]
    onset = frames[start]['players'][0]
    require(before['state_name'] in ('FOOTWORK', 'STAND') and before['action_id'] != onset['action_id']
            and onset['action_frame'] == 0 and onset['state_name'] == 'ATCK', 'no fresh attack')
    active = None
    first_hit_damage = None
    for index, frame in enumerate(frames):
        c = frame['context']
        require(frame['build_label'] == BUILD and c['mode'] == 2 and c['training_verified'] is True
                and c['network_checked'] is True and c['network_battle'] is False
                and frame['recording_playing'] is False and frame['paused'] is (index == 0),
                'training context changed')
        require(all(frame[k] == first[k] for k in ('battle_instance', 'segment_key', 'round'))
                and all(frame[k] == first[k]+index for k in ('frame', 'source_frame')), 'training clock gap')
        actor, foe = frame['players']
        require((actor['character'], actor['style'], foe['character'], foe['style']) == (cid, 'modern', 10, 'classic'),
                'actor changed')
        expected = mask if start <= index < start + 2 else 0
        require(actor['input_relative'] == actor['input_absolute'] == expected and foe['input_absolute'] == foe['input_relative'] == 0,
                'input readback differs')
        if active is not None:
            continue
        require(actor['facing_right'] is True and foe['facing_right'] is False
                and frame['objects']['known'] is True and frame['objects']['count'] == 0,
                'facing or object before first strike')
        if any(p[k] != 0 for p in (actor, foe) for k in ('hitstop', 'hitstun', 'blockstun')):
            # A long normal can connect on the first active frame. Keep only
            # its onset and first strike, never a clean follow-up reference.
            require(index >= start and actor['boxes'].get('strike') and
                    actor['hitstop'] == foe['hitstop'] > 0 and actor['hitstun'] == 0 and
                    actor['blockstun'] == foe['blockstun'] == 0 and foe['state_name'] == 'DAMAGE'
                    and foe['hitstun'] > 0, 'contact before or unrelated to first strike')
            old_actor, old_foe = frames[index-1]['players']
            require(old_actor['hp'] == actor['hp'] and old_foe['hp'] > foe['hp'] >= 0,
                    'first strike damage not confirmed')
            first_hit_damage = old_foe['hp'] - foe['hp']
        if index < start:
            continue
        boxes = actor['boxes']
        require(boxes['complete'] is True and boxes['errors'] == 0 and actor['state_name'] == 'ATCK',
                'unknown geometry or interrupted attack')
        require('strike' in boxes and (boxes['strike'] in (None, {}) or isinstance(boxes['strike'], list)),
                'missing strike collection')
        require(integer(actor['action_id']) and actor['action_id'] >= 0 and
                number(actor['action_frame']) and actor['action_frame'] >= 0, 'invalid action')
        previous = frames[index-1]['players'][0]
        if previous['action_id'] == actor['action_id']:
            require(actor['action_frame'] == previous['action_frame']+1, 'attack clock gap')
        if boxes['strike']:
            active = index
    require(active is not None and before['y'] == onset['y'] == 0, 'no grounded attack with strike')
    strike = frames[active]['players'][0]
    rects = []
    for box in strike['boxes']['strike']:
        require(box['type_flag'] == 1 and all(number(box[k]) for k in ('left','right','bottom','top')),
                'unsupported strike shape')
        rect = rounded_rect(box, before, True)
        require(rect[0] < rect[1] and rect[2] < rect[3], 'empty strike')
        rects.append(rect)
    return dict(character=cid, style='modern', command=BUTTONS[mask], jump_direction=None,
                action=onset['action_id'], relative_mask=mask, absolute_mask=mask,
                before_state=before['state_name'], source_frame=frames[start]['source_frame'],
                slot=1, facing_right=True, press_frames=2, first_strike_frame=active-start,
                first_hit_damage=first_hit_damage,
                segments=attack_segments(frames, start, active),
                strike_action=strike['action_id'], rectangles=sorted(rects))


def extend(base, receipts):
    groups = defaultdict(list)
    seen = {}
    for row in receipts:
        raw = gzip.decompress(Path(row['file']).read_bytes())
        require(digest(raw) == row['sha256'], 'training SHA differs')
        if row['sha256'] in seen:
            require(seen[row['sha256']] == (row['character'], row['mask']), 'receipt identity differs')
            continue
        obs = observe(json.loads(raw), row['character'], row['mask'])
        obs.update(file=row['file'], sha256=row['sha256'])
        seen[row['sha256']] = row['character'], row['mask']
        groups[obs['character'], obs['command']].append(obs)
    result = json.loads(base.read_bytes())
    require(result['build'] == BUILD, 'build differs')
    for (cid, command), rows in sorted(groups.items()):
        keys = {encode([r[k] for k in ('action','first_strike_frame','rectangles','strike_action','segments')]) for r in rows}
        require(len(keys) == 1, f'conflicting Modern observations {cid} {command}')
        result['mappings'].append(dict(character=cid, style='modern', command=command,
                                       jump_direction=None, consistent=True, observations=rows,
                                       mask_action_pairs=[[rows[0]['relative_mask'], rows[0]['action']]],
                                       reference_conflict=False, reference_checked=False))
    result.setdefault('counts', {})['modern_direct'] = len(seen)
    result['candidate_groups'] = len(result['mappings'])
    result['modern_direct'] = dict(groups=len(groups), observations=len(seen),
                                   missing={str(i): sorted(set(BUTTONS.values())-{k for c,k in groups if c==i})
                                            for i in sorted(ROSTER) if not all((i,k) in groups for k in BUTTONS.values())},
                                   scope='1P facing right, two ticks, neutral start. No hit or transfer guarantee.')
    return result


def verified_modern(root, mapping):
    """Rebuild the Modern part from native frames before emitting any Lua."""
    verified = {}
    hashes = set()
    for group in mapping['mappings']:
        if group['style'] != 'modern' or group['character'] == 32 or group['command'] not in BUTTONS.values():
            continue
        if not any('rectangles' in o for o in group['observations']):
            continue  # Older mappings have onset-only evidence.
        cid = group['character']
        mask = next(k for k,v in BUTTONS.items() if v == group['command'])
        key = cid, mask
        require(key not in verified and group['consistent'] and group['jump_direction'] is None,
                'ambiguous Modern binding')
        for obs in group['observations']:
            path = Path(obs['file']).resolve()
            require(path.is_relative_to((root / 'qa').resolve()) and path.name.endswith('.json.gz'),
                    'outside training archive')
            raw = gzip.decompress(path.read_bytes())
            require(digest(raw) == obs['sha256'], 'training SHA differs')
            measured = observe(json.loads(raw), cid, mask)
            require(all(obs[k] == v for k,v in measured.items()) and
                    group['mask_action_pairs'] == [[mask, measured['action']]], 'Modern measurement differs')
            shape = [measured['action'], measured['first_strike_frame']+1, measured['rectangles']]
            require(verified.setdefault(key, shape) == shape, 'conflicting Modern geometry')
            hashes.add(obs['sha256'])
    if 'modern_direct' in mapping:
        require(mapping['modern_direct']['groups'] == len(verified) and
                mapping['modern_direct']['observations'] == len(hashes), 'incomplete Modern mapping')
    return verified, digest(''.join(sorted(hashes)).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mapping', type=Path)
    parser.add_argument('receipts', type=Path, help='list of file, sha256 (uncompressed), character, mask')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    NormalMappings(args.mapping)
    result = extend(args.mapping, json.loads(args.receipts.read_bytes()))
    save(args.output, encode(result).encode())
    NormalMappings(args.output)
    print(result['modern_direct']['groups'], 'Modern mappings')


if __name__ == '__main__':
    main()
