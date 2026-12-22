"""Geometric reach, independent of hit resolution. All coordinates use native_x."""
from collections import defaultdict


def union(intervals):
    out = []
    for lo, hi in sorted(intervals):
        if hi < max(0,lo):
            continue
        lo = max(0,lo)
        if out and lo <= out[-1][1]:
            out[-1][1] = max(hi,out[-1][1])
        else:
            out.append([lo,hi])
    return out


def overlap_distances(strikes, hurts, dx=0, dy=0):
    """Boxes relative to starting roots, facing right / left respectively."""
    return union((a[0]-b[1]-dx, a[1]-b[0]-dx) for a in strikes for b in hurts
                 if a[2] <= b[3]+dy and a[3] >= b[2]+dy)


def damage_collision_kind(fields):
    """Classify native DamageCollisionKey geometry for ordinary hurt overlap.

    Types 1 and 2 are non-ordinary rectangles (runtime other). This classification
    says nothing about contact resolution, invulnerability or armor.
    """
    collision_type = fields.get('CollisionType')
    if type(collision_type) not in (int, float):
        return 'unknown'
    if collision_type == 0:
        return 'hurt'
    if collision_type in (1, 2):
        return 'other'
    return 'unknown'


def timeline(action, rects, trajectory, start, movement=None):
    """Distance windows for this opponent action if it continues without cancellation.

    With no position track, report instantaneous root separations only. Never
    assume zero velocity when converting these to starting distances.
    """
    rows = []
    for elapsed, attacks in trajectory:
        frame = start + elapsed
        hurt = []
        unknown = False
        for k in action['keys'] or []:
            if k['type'] != 'DamageCollisionKey' or not k['start_frame'] <= frame < k['end_frame']:
                continue
            fields = k['fields_raw']
            kind = damage_collision_kind(fields)
            if kind == 'other':
                continue
            if (kind == 'unknown' or fields.get('Condition') != 0
                    or fields.get('Immune') != 0 or fields.get('TypeFlag') not in (1,3)):
                unknown = True
                continue
            root = fields['RootOffset']
            for key in ('HeadList','BodyList','LegList'):
                for number in fields.get(key) or []:
                    r = rects.get((8,number))
                    if not r:
                        unknown = True
                        continue
                    x = -(root['X']+r['OffsetX'])/100
                    y = (root['Y']+r['OffsetY'])/100
                    w, h = r['SizeX']/100, r['SizeY']/100
                    hurt.append((x-w,x+w,y-h,y+h))
        offset = movement.get(elapsed) if movement else None
        row = dict(elapsed=elapsed, target_frame=frame, reference_only=True)
        if not hurt or unknown:
            row['unknown'] = True
        elif offset is None:
            row['target_x_from_attack_origin_at_contact_if_grounded'] = overlap_distances(attacks, hurt)
        else:
            row['initial_distance'] = overlap_distances(attacks, hurt, *offset)
        rows.append(row)
    return rows


def extract(frames, start, action):
    """Measure the actual world-space sweep including movement on a clean whiff."""
    origin = frames[start-1]['players'][0]
    sweep = []
    for elapsed,s in enumerate(frames[start:],1):
        p = s['players'][0]
        if p['action_id'] != action:
            break
        if p['action_frame'] != elapsed-1 or p['hitstop'] or not p['boxes']['complete']:
            raise ValueError('unusable whiff trajectory')
        boxes = sorted({(round(b['left']-origin['x'],6), round(b['right']-origin['x'],6),
                         round(b['bottom']-origin['y'],6), round(b['top']-origin['y'],6))
                        for b in p['boxes']['strike'] or []})
        if boxes:
            sweep.append((elapsed,tuple(boxes)))
    if not sweep or sweep[-1][0] >= len(frames)-start:
        raise ValueError('truncated strike')
    return tuple(sweep)


def consensus(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get('sweep'):
            groups[row['sweep']].append(row)
    if len(groups) != 1:
        return None
    sweep, samples = next(iter(groups.items()))
    if len({(s['instance'],s['segment'],s['frame'],s.get('source')) for s in samples}) < 3:
        return None
    return dict(sweep=sweep, samples=len(samples), evidence_level='reference',
                counter_verified=False, runtime_verified=False)


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('profiles',type=Path)
    p.add_argument('target',type=Path)
    p.add_argument('move',type=int)
    p.add_argument('opponent_action',type=int)
    p.add_argument('opponent_frame',type=int)
    args = p.parse_args()
    target = json.loads(args.target.read_text())
    moves = json.loads(args.profiles.read_text())['reach']
    move = next(m for m in moves if m['action']==args.move and m['build']==target['build_label'])
    action = next(a for a in target['actions'] if a['action_id']==args.opponent_action)
    rects = {(r['rect_list_id'],r['rect_id']):r for r in target['rects']}
    print(json.dumps(timeline(action,rects,move['sweep'],args.opponent_frame)))
