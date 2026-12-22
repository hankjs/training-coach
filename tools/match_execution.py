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
        tech = (mask == 144 and type(player['facing_right']) is bool
                and opponent.get('facing_right') is (not player['facing_right'])
                and decision.get('profile_id') == TECH[player['facing_right']]
                and player['action_id'] == 721 and opponent['action_id'] == 720
                and player['state_name'] == 'HOLD' and opponent['state_name'] == 'CATCH')
        target = 320 if tech else START.get(mask)
        out = dict(delivery=delivery(row), round=round_no, source=t, mask=mask, expected=target, topic=decision.get('topic'),
                   profile_id=decision.get('profile_id'), previous_decision_known=prev is not None,
                   own_action=player['action_id'], opponent_action=opponent['action_id'],
                   opponent_frame=opponent['action_frame'], status='unknown')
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
        out.update(readback_source=t+offset, input_matched=a['input_absolute'] == expected,
                   observed=a['action_id'], observed_frame=a['action_frame'])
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
        record.update(delivery=dict(Counter(delivery(s) for s in data['samples'])),
                      offset=offsets[0], counts=dict(Counter(r['status'] for r in rows)), edges=rows)
    return dict(build=audit.BUILD, captures=result, rejected=report['rejected'],
                scope='Modern Ingrid only. Normal and anti-air starts checked on input readback, '
                      'super observed up to 20 frames. HP changes may include other actions. '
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
