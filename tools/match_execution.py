"""Link modern Ingrid decision edges to input readback and action starts, offline."""
import argparse
from collections import Counter
from pathlib import Path

from . import cpu_match_audit as audit
from .archive_io import encode, save

# Observed in 26450656. Motion sequences, holds and unmapped commands stay separate.
TECH = {True: 'throw-tech-3b9b78556eec-65df6bec74e8', False: 'throw-tech-e282b922e360-cb6d65bef273'}
START = {16: 612, 18: 635, 128: 615, 130: 640, 132: 661, 136: 670, 256: 618,
         258: 631, 260: 663, 262: 643, 264: 674, 36: 944, 288: 1201}
MOTION = {
    'ken-walk-fwd': (130, '2+中', (5, 'SIT', 4, 10), (9, 'WALK', 2, 4), (1.378551, 1.3728006)),
    'ken-walk-back': (130, '2+中', (5, 'SIT', 4, 10), (13, 'WALK', 0, 8), (1.351301,)),
    'ken-walk-heavy': (256, '强', (9, 'WALK', 1, 4), (5, 'SIT', 4, 10), (1.9896007, 1.9751149)),
}
HUD_FIELDS = ('topic', 'command', 'reason', 'profile_id', 'motion_id')
MOTION_BINDING = ('character','style','facing_right','action_id','action_frame','state_name',
                  'x','y','input_absolute','input_relative','hp','hitstop','hitstun','blockstun')


def hud_comparison(row):
    decision, hud = row.get('decision'), row.get('hud')
    if not isinstance(decision, dict) or not decision or not isinstance(hud, dict) or not hud:
        return 'unknown'
    if not all(hud.get(key) == decision.get(key) for key in HUD_FIELDS):
        return 'different'
    # Newer captures also record the display clock. Keep absent older fields
    # separate from evidence of an actually stale display.
    if (hud.get('frame') is not None and hud['frame'] != row.get('frame')
            or hud.get('age') is not None and hud['age'] != 0):
        return 'different'
    if decision.get('motion_id') is not None:
        if any(hud.get(k) is None for k in ('frame','age','right')):
            return 'unknown'
        side = (row.get('context') or {}).get('side')
        players = row.get('players')
        if side in (1,2) and isinstance(players,list) and len(players)==2 and hud['right'] is not players[side-1].get('facing_right'):
            return 'different'
    return 'same'


def motion_marker(row, side):
    """Classify a recorded candidate label independently from profile selection.

    This checks the label's basic decision/actor binding and display. Native
    delivery, start, reach and contact are independently observed downstream.
    """
    decision = row.get('decision') or {}
    hud = row.get('hud') or {}
    marker = decision.get('motion_id')
    hud_marker = hud.get('motion_id') if isinstance(hud, dict) else None
    if marker is None and hud_marker is None:
        return None
    result = dict(motion_id=marker, hud_motion_id=hud_marker, hud_fields=hud_comparison(row))
    if marker is None:
        return dict(result, status='motion_conflict', reason='display_marker_without_decision')
    if not isinstance(marker, str) or marker not in MOTION:
        return dict(result, status='motion_unresolved', reason='unknown_motion_id')
    mask, command, own_pose, other_pose, distances = MOTION[marker]
    if (decision.get('profile_id') is not None or decision.get('relative_mask') != mask
            or decision.get('topic') != 'spacing' or decision.get('command') != command):
        return dict(result, status='motion_conflict', reason='incompatible_decision_fields')
    players = row.get('players')
    if side != 1 or not isinstance(players, list) or len(players) != 2:
        return dict(result, status='motion_conflict', reason='incompatible_slot')
    own, other = players
    pose_fields = ('action_id', 'state_name', 'action_frame', 'input_relative')
    context = row.get('context') or {}
    if ((own.get('character'), own.get('style'), other.get('character'), other.get('style')) != (32,'modern',10,'classic')
            or (context.get('mode'), context.get('cpu_level'), context.get('side')) != (3,7,side)
            or context.get('network_battle') is not False
            or tuple(own.get(k) for k in pose_fields) != own_pose
            or tuple(other.get(k) for k in pose_fields) != other_pose):
        return dict(result, status='motion_conflict', reason='incompatible_actor_or_pose')
    objects = row.get('objects') or {}
    if (type(own.get('facing_right')) is not bool or other.get('facing_right') is not (not own['facing_right'])
            or any(p.get('y') != 0 or any(p.get(k) != 0 for k in ('hitstop','hitstun','blockstun')) for p in players)
            or not all(audit.number(p.get('x')) for p in players)
            or own['facing_right'] != (other['x']>own['x'])
            or not any(abs(abs(own['x']-other['x'])-d)<.000001 for d in distances)
            or objects.get('known') is not True or objects.get('count') != 0):
        return dict(result, status='motion_conflict', reason='incompatible_sampled_geometry')
    if result['hud_fields'] == 'different':
        return dict(result, status='motion_conflict', reason='display_fields_differ')
    if result['hud_fields'] == 'unknown' or any(hud.get(k) is None for k in ('frame','age','right')):
        return dict(result, status='motion_hud_unknown', reason='display_not_recorded')
    if hud['right'] is not own['facing_right']:
        return dict(result, status='motion_conflict', reason='display_facing_differs')
    return dict(result, status='recorded_motion_candidate')


def motion_chain_status(edge, row, native, side):
    """Keep native start confirmation distinct from the recorded label."""
    marker=edge['motion']
    if marker['status']!='recorded_motion_candidate':
        return marker['status']
    same_clock=native.get((row['round'],row['source']))
    if not same_clock or any(p.get(k) is None for source in (row,same_clock)
                             for p in source['players'] for k in MOTION_BINDING):
        return 'native_decision_unknown'
    if any(p[k]!=q[k] for p,q in zip(row['players'],same_clock['players']) for k in MOTION_BINDING):
        return 'native_decision_conflict'
    digital=row['decision'].get('digital_mask')
    if edge['delivery']=='disagreement' or digital is not None and digital!={130:66,256:128}[edge['mask']]:
        return 'delivery_conflict'
    if edge['status']!='observed_start':
        return 'native_start_unconfirmed'
    at=native[(edge['round'],edge['start'])]['players'][side-1]
    before=native[(edge['round'],edge['start']-1)]['players'][side-1]
    if not audit.integer(before.get('input_absolute')) or not audit.integer(at.get('input_absolute')):
        return 'native_start_unconfirmed'
    if at.get('action_frame')!=0 or before.get('input_absolute')==at.get('input_absolute'):
        return 'native_start_conflict'
    return 'native_start_observed'


def delivery(row):
    """Distinguish the hook's return value from native input observed later."""
    ingress = row.get('ingress') or {}
    values = ingress.get('values') if isinstance(ingress, dict) else None
    if not isinstance(values, list) or not values or not all(isinstance(v, dict) for v in values):
        return 'unknown'
    mask = (row.get('decision') or {}).get('digital_mask')
    if type(mask) is not int or type(ingress.get('calls')) is not int or ingress['calls'] < len(values):
        return 'unknown'
    context = row.get('context') or {}
    device, side = context.get('device'), context.get('side')
    relative = row['decision'].get('relative_mask')
    if (type(device) is not int or not 0 <= device < 16 or side not in (1, 2)
            or type(relative) is not int or not row.get('players')):
        return 'unknown'
    absolute = audit.expected_absolute(relative, row['players'][side-1].get('facing_right'))
    if absolute is None:
        return 'unknown'
    if absolute == 4096:
        digital = 256
    elif 0 <= absolute < 1024 and relative % 4 != 3 and relative % 16 < 12:
        digital = absolute % 16 + sum(b for i, b in enumerate((16, 32, 512, 64, 128, 2048), 4)
                                      if absolute & (1 << i))
    else:
        return 'disagreement'
    if digital != mask or not all(type(v.get('device')) is int and v['device'] == device
               and type(v.get('layer')) is int and v['layer'] > 0
               and type(v.get('raw_mask')) is int and type(v.get('output_mask')) is int
               and v.get('raw_mask') == 0 and v.get('output_mask') == mask and
               v.get('replaced') is (mask != 0) for v in values):
        return 'disagreement'
    return 'injected' if mask else 'neutral_passthrough'


def edges(frames, samples, side, offset):
    """Offsets refer to native input fields. A buffered super can start much later."""
    native = {(r['round'], r['source']): r for r in frames}
    decisions = {(r['round'], r['source']): r for r in samples}
    if len(native) != len(frames) or len(decisions) != len(samples):
        raise ValueError('ambiguous source frame')
    me = side - 1
    rows = []
    for (round_no, t), row in sorted(decisions.items()):
        decision = row.get('decision') or {}
        mask = decision.get('relative_mask')
        if mask is None or mask < 16:
            continue
        prev = (decisions.get((round_no, t - 1), {}).get('decision') or {}).get('relative_mask')
        if prev == mask:
            continue
        player, opponent = row['players'][me], row['players'][1-me]
        motion = motion_marker(row, side)
        tech = (motion is None and mask == 144 and type(player['facing_right']) is bool
                and opponent.get('facing_right') is (not player['facing_right'])
                and decision.get('profile_id') == TECH[player['facing_right']]
                and player['action_id'] == 721 and opponent['action_id'] == 720
                and player['state_name'] == 'HOLD' and opponent['state_name'] == 'CATCH')
        target = 320 if tech else START.get(mask)
        out = dict(delivery=delivery(row), round=round_no, source=t, mask=mask, expected=target, topic=decision.get('topic'),
                   profile_id=decision.get('profile_id'), previous_decision_known=prev is not None,
                   own_action=player['action_id'], opponent_action=opponent['action_id'],
                   opponent_frame=opponent['action_frame'], status='unknown')
        if motion is not None:
            out['motion'] = motion
        if tech:
            second = decisions.get((round_no, t+1), {})
            follow = second.get('decision') or {}
            out.update(second_delivery=delivery(second),
                       second_decision_matches=follow.get('relative_mask') == mask and
                       follow.get('profile_id') == decision['profile_id'])
        rows.append(out)
        expected = audit.expected_absolute(mask, player['facing_right'])
        at = native.get((round_no, t+offset))
        if not at or expected is None:
            continue
        a = at['players'][me]
        absolute = a.get('input_absolute')
        out.update(readback_source=t+offset, input_matched=absolute == expected if audit.integer(absolute) else None,
                   observed=a['action_id'], observed_frame=a['action_frame'])
        if not audit.integer(absolute):
            continue
        if not out['input_matched']:
            out['status'] = 'input_mismatch'
            continue
        if target is None:
            out['status'] = 'unmapped'
            continue
        if prev is None:
            out['status'] = 'edge_unknown'
            continue
        if tech:
            later = native.get((round_no, t+offset+1))
            if not later:
                continue
            own, other = later['players'][me], later['players'][1-me]
            if own['input_absolute'] != expected:
                out['status'] = 'input_mismatch'
            elif (a['action_id'] == 721 and at['players'][1-me]['action_id'] == 720
                  and a['state_name'] == 'HOLD' and at['players'][1-me]['state_name'] == 'CATCH'
                  and own['action_frame'] == other['action_frame'] == 0
                  and own['action_id'] == 320 and other['action_id'] == 321
                  and own['state_name'] == other['state_name'] == 'UKEMI'):
                out.update(status='observed_tech', start=t+offset+1, delay=offset+1)
            else:
                out['status'] = 'no_tech_in_window'
            continue
        # Never attribute a later independent press to this command.
        deadline = t + (20 if mask == 288 else offset)
        for tick in range(t+offset, deadline+1):
            now = native.get((round_no, tick))
            before = native.get((round_no, tick-1))
            if not now or not before:
                break
            p, prior = now['players'][me], before['players'][me]
            if tick > t+offset and p['input_absolute'] >= 16 and (
                    p['input_absolute'] != expected or prior['input_absolute'] != expected):
                out['status'] = 'interrupted'
                break
            state = {944: 'SPECIAL', 1201: 'SUPER'}.get(target, 'ATCK')
            if p['state_name'] == state and p['action_id'] == target and (prior['action_id'] != target or
                    p['action_frame'] == 0 and prior['action_frame'] > 0):
                out.update(status='observed_start', start=tick, delay=tick-t)
                break
            if tick == deadline:
                out['status'] = 'no_start_in_window'
        after = native.get((round_no, t+12))
        if after:
            out['hp_change_12'] = [after['players'][i]['hp'] - row['players'][i]['hp'] for i in (me,1-me)]
    for edge in rows:
        if 'motion' in edge:
            edge['motion_chain']=motion_chain_status(edge,decisions[(edge['round'],edge['source'])],native,side)
    return rows


def run(root):
    result = []
    report = audit.run(root)
    for item in report['captures']:
        player = item['identity']['player']
        offsets = item['best_observed_transition_offsets']
        record = dict(id=item['id'], identity=item['identity'], sources=item['sources'])
        result.append(record)
        if not item['complete_match'] or player['id'] != 32 or player['style'] != 1 or len(offsets) != 1:
            record['excluded'] = 'requires complete modern Ingrid capture and unique observed offset'
            continue
        paths = [root / copy['file'] for source in item['sources']
                 for copy in (source, *source['duplicate_copies'])]
        _, identity, _, data, sources, missing, _ = audit.load_capture(root, paths)
        if sources != item['sources'] or missing or identity != item['identity']:
            raise ValueError('capture changed during analysis')
        rows = edges(data['frames'], data['samples'], identity['side'], offsets[0])
        motion_rows = []
        edge_locations = {(r['round'],r['source']) for r in rows}
        for sample in data['samples']:
            motion = motion_marker(sample,identity['side'])
            if motion is not None:
                motion_rows.append(dict(round=sample['round'],source=sample['source'],
                                        attack_edge=(sample['round'],sample['source']) in edge_locations,
                                        **motion))
        record.update(delivery=dict(Counter(delivery(s) for s in data['samples'])),
                      offset=offsets[0], counts=dict(Counter(r['status'] for r in rows)),
                      motion_decisions=motion_rows,
                      motion_edges=dict(Counter(r['motion']['status'] for r in rows if 'motion' in r)),
                      motion_chains=dict(Counter(r['motion_chain'] for r in rows if 'motion_chain' in r)),
                      motion_start_counts=dict(Counter(r['motion']['motion_id'] for r in rows
                          if r.get('motion_chain')=='native_start_observed')),
                      edges=rows)
    return dict(build=audit.BUILD, captures=result, rejected=report['rejected'],
                scope='Modern Ingrid only. Normal and anti-air starts checked on input readback, '
                      'super observed up to 20 frames. HP changes may include other actions. '
                      'Motion labels distinguish observed candidate decisions from profile IDs and native starts. '
                      'No hit, combo, or causal claim.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    root = args.directory.resolve()
    result = run(root)
    save(root/'match-execution.json', encode(result).encode())
    for record in result['captures']:
        print(record['id'], record.get('counts', record.get('excluded')))
