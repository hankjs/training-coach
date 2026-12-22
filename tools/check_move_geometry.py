"""Check one grounded strike against standing idle. Never creates response profiles."""
import argparse
import json
from pathlib import Path

if __package__:
    from .reach_model import damage_collision_kind
else:
    from reach_model import damage_collision_kind


def require(value, message):
    if not value:
        raise ValueError(message)


def index(report, side):
    require(report['schema'] == 'footwork.move_geometry.v1' and report['complete'] is True
            and not report['errors'] and report['side'] == side and report['fab_style_id'] == 0
            and report['native_capture_observed'] is True and report['evidence_level'] == 'reference',
            'incomplete or incompatible export')
    rects = {(v['rect_list_id'], v['rect_id']): v for v in report['rects']}
    actions = {a['action_id']: a['keys'] for a in report['actions']}
    require(len(rects) == len(report['rects']) and len(actions) == len(report['actions'])
            == report['selected_count'], 'duplicate or missing data')
    return rects, actions


def project(player, database, attack):
    rects, actions = database
    result = []
    for key in actions[player['action_id']] or []:
        if key['type'] != ('AttackCollisionKey' if attack else 'DamageCollisionKey'):
            continue
        if not key['start_frame'] <= player['action_frame'] < key['end_frame']:
            continue
        f = key['fields_raw']
        if attack:
            if f['CollisionType'] != 0 or f['AttackDataListIndex'] < 0:
                continue
        else:
            kind = damage_collision_kind(f)
            require(kind != 'unknown', 'unknown damage collision type')
            if kind == 'other':
                continue
            require(f.get('TypeFlag') in (1, 3) and f.get('Immune') == 0, 'unknown ordinary hurt fields')
        require(f['Condition'] == 0 and not f.get('Immune'), 'conditional collision')
        for name in (['BoxList'] if attack else ['HeadList', 'BodyList', 'LegList']):
            for number in f[name] or []:
                r = rects[0 if attack else 8, number]
                x = player['x'] + (1 if player['facing_right'] else -1) * (
                    r['OffsetX'] + f['RootOffset']['X']) / 100
                y = player['y'] + (r['OffsetY'] + f['RootOffset']['Y']) / 100
                w, h = r['SizeX'] / 100, r['SizeY'] / 100
                result.append((x-w, x+w, y-h, y+h))
    return result


def compare(player, field, expected):
    boxes = player['boxes']
    require(boxes['complete'] and not boxes['errors'], 'incomplete runtime geometry')
    def normalized(rows):
        return sorted(tuple(round(n, 5) for n in row) for row in rows)
    actual = [tuple(r[k] for k in ('left', 'right', 'bottom', 'top')) for r in boxes[field] or []]
    require(normalized(actual) == normalized(expected), f'{field} mismatch at {player["action_frame"]}')


def check(own, target, trace):
    db, opponent = index(own, 1), index(target, 2)
    for key in ('build_label', 'battle_instance', 'players'):
        require(own[key] == target[key], 'export identity mismatch')
    start = trace[0]
    a0, b0 = start['players']
    move = trace[1]['players'][0]
    require(a0['input_absolute'] == 0 and move['input_absolute'] and move['action_frame'] == 0
            and a0['action_id'] != move['action_id'], 'missing input onset')
    expected = set()
    for k in db[1][move['action_id']] or []:
        f = k['fields_raw']
        if (k['type'] == 'AttackCollisionKey' and f['CollisionType'] == 0
                and f['AttackDataListIndex'] >= 0 and f['BoxList']):
            require(0 <= k['start_frame'] < k['end_frame'] <= 4096, 'invalid attack interval')
            expected.update(range(k['start_frame'], k['end_frame']))
    active = set()
    hit = None
    previous = -1
    for i, sample in enumerate(trace):
        c = sample['context']
        require(c['mode'] == 2 and c['training_verified'] is True and c['network_checked'] is True
                and c['network_battle'] is False and not sample['paused'], 'invalid training context')
        require(sample['source_frame'] == start['source_frame'] + i
                and sample['battle_instance'] == own['battle_instance']
                and sample['build_label'] == own['build_label'], 'trace discontinuity')
        a, b = sample['players']
        require([dict(character=p['character'], style=p['style']) for p in (a,b)] == own['players'],
                'player changed')
        if hit is None and b['hp'] < b0['hp']:
            require(b['hitstun'] > 0 and a['action_id'] == move['action_id'], 'unattributed damage')
            hit = a['action_frame']
        if hit is None:
            require(b['action_id'] in (1, 2) and b['y'] == 0 and b['input_absolute'] == 0,
                    'target not idle')
            hurt = project(b, opponent, False)
            require(hurt, 'missing idle hurt')
            compare(b, 'hurt', hurt)
        if i == 0:
            continue
        if a['action_id'] != move['action_id']:
            break
        frame = a['action_frame']
        require(frame - previous in (0, 1) and a['y'] == 0, 'unexpected action progression')
        previous = frame
        strike = project(a, db, True)
        compare(a, 'strike', strike)
        if strike:
            active.add(frame)
    require(active and active == expected and previous > max(active) and (hit is None or hit in active), 'incomplete strike')
    return dict(action=move['action_id'], input_mask=move['input_absolute'],
                initial_actions=[a0['action_id'], b0['action_id']], distance=abs(b0['x']-a0['x']),
                active=sorted(active), damage_frame=hit, counter_verified=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('own', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('traces', nargs='+', type=Path)
    args = parser.parse_args()
    own, target = [json.loads(p.read_text()) for p in (args.own, args.target)]
    for path in args.traces:
        print(json.dumps(dict(file=path.name, **check(own, target, json.loads(path.read_text())))))
