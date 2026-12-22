"""Link offline match decision edges to native readback and observed starts."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from . import cpu_match_audit as audit
from .archive_io import digest, encode, save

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
DIRECT_PRE_STATES = {'FOOTWORK', 'STAND', 'SIT', 'SITD', 'WALK', 'DUCK_WALK', 'JUMP', 'JUMPA', 'JUMPL', 'JUMP_NORM'}
IDENTITY_FIELDS = ('character', 'style', 'facing_right')


def normal_command(command):
    if not isinstance(command, str):
        return None
    # Existing UI labels and archive notation represent the same single key.
    command = ''.join(command.split()).replace('弱', 'L').replace('中', 'M').replace('强', 'H')
    match = re.fullmatch(r'([12346])\+?([LMH][PK]?)', command)
    return '+'.join(match.groups()) if match else command


class NormalMappings:
    """Read the reviewed training observations, retaining their original scope."""

    def __init__(self, path):
        raw = path.read_bytes()
        data = json.loads(raw)
        audit.require(data.get('build') == audit.BUILD, 'normal mapping build differs')
        audit.require(data.get('candidate_groups') == len(data['mappings']), 'normal mapping group count differs')
        self.source = dict(file=str(path.resolve()), sha256=digest(raw),
                           motion_index_version=data['motion_index_version'])
        self.groups = defaultdict(list)
        for group in data['mappings']:
            character, style, command = (group[k] for k in ('character', 'style', 'command'))
            audit.require(audit.integer(character) and style in audit.STYLE.values()
                          and isinstance(command, str) and group['observations'], 'invalid mapping identity')
            observations = group['observations']
            pairs = set()
            for obs in observations:
                mask, action = obs['relative_mask'], obs['action']
                audit.require((obs['character'], obs['style'], obs['command'], obs['jump_direction']) ==
                              (character, style, command, group['jump_direction'])
                              and audit.integer(mask) and audit.integer(action)
                              and mask >= 16 and action >= 0
                              and obs['slot'] in (1, 2) and type(obs['facing_right']) is bool
                              and obs['absolute_mask'] == audit.expected_absolute(mask, obs['facing_right'])
                              and isinstance(obs['sha256'], str) and re.fullmatch(r'[a-f0-9]{64}', obs['sha256'])
                              and isinstance(obs['file'], str) and audit.integer(obs['source_frame']),
                              'mapping observation differs from input or identity')
                pairs.add((mask, action))
            audit.require(pairs == {tuple(p) for p in group['mask_action_pairs']}
                          and group['consistent'] is (len(pairs)==1), 'mapping observation conflicts with summary')
            self.groups[(character, style, normal_command(command))].append(group)
        audit.require(path.read_bytes() == raw, 'normal mapping changed while reading')

    def lookup(self, row, side):
        decision = row['decision']
        player = row['players'][side-1]
        command = normal_command(decision.get('command'))
        mask = decision['relative_mask']
        groups = self.groups.get((player.get('character'), player.get('style'), command), [])
        observations = [obs for group in groups for obs in group['observations']]
        if not observations:
            return dict(status='unmapped')
        if any(not group['consistent'] for group in groups):
            return dict(status='mapping_conflict')
        if not all(obs['relative_mask'] == mask for obs in observations):
            return dict(status='command_mask_conflict')
        actions = {obs['action'] for obs in observations}
        if len(actions) != 1:
            return dict(status='mapping_conflict')
        return dict(status='observed_training_candidate', command=command, action=next(iter(actions)),
                    exact_slot_and_facing=any(obs['slot']==side and obs['facing_right'] is player.get('facing_right')
                                              for obs in observations),
                    reference_conflict=any(group['reference_conflict'] for group in groups),
                    observations=[{k: obs[k] for k in ('slot', 'facing_right', 'jump_direction', 'before_state',
                                                       'absolute_mask', 'file', 'sha256', 'source_frame', 'press_frames',
                                                       'segments', 'first_strike_frame') if k in obs}
                                  for obs in observations])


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


def direct_start_status(row, before, at, same_clock, side, mapping):
    """Check the actual match press independently of training's slot and timing."""
    if before is None or same_clock is None:
        return 'edge_unknown'
    player, prior, now = (r['players'][side-1] for r in (row, before, at))
    binding = (*IDENTITY_FIELDS, 'action_id', 'state_name', 'action_frame')
    if any(p.get(k) is None or p[k] != q.get(k) for p,q in zip(row['players'],same_clock['players']) for k in binding):
        return 'native_decision_conflict'
    if any(p.get(k) != player[k] for p in (prior, now) for k in IDENTITY_FIELDS):
        return 'native_actor_conflict'
    if not audit.integer(prior.get('input_absolute')) or not audit.integer(now.get('input_relative')):
        return 'edge_unknown'
    if prior['input_absolute'] >= 16 or now['input_relative'] != row['decision']['relative_mask']:
        return 'native_edge_conflict'
    if not audit.number(prior.get('y')) or not audit.number(now.get('y')):
        return 'native_pose_unknown'
    air = mapping['command'].startswith('j.')
    if (prior['state_name'] not in DIRECT_PRE_STATES or
            any(y < 0 or (y > 0) != air for y in (prior['y'], now['y']))):
        return 'native_pose_conflict'
    if (now['action_id'] == mapping['action'] and now['state_name'] == 'ATCK'
            and now['action_frame'] == 0 and (prior['action_id'] != now['action_id'] or
                 audit.number(prior.get('action_frame')) and prior['action_frame'] > 0)):
        return 'observed_start'
    return 'no_start_in_window'


def edges(frames, samples, side, offset, mappings=None):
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
        legacy_actor = (player.get('character'), player.get('style')) == (32, 'modern')
        tech = (legacy_actor and motion is None and mask == 144 and type(player['facing_right']) is bool
                and opponent.get('facing_right') is (not player['facing_right'])
                and decision.get('profile_id') == TECH[player['facing_right']]
                and player['action_id'] == 721 and opponent['action_id'] == 720
                and player['state_name'] == 'HOLD' and opponent['state_name'] == 'CATCH')
        mapping = mappings.lookup(row, side) if mappings is not None else None
        command = normal_command(decision.get('command'))
        legacy_special = legacy_actor and ((mask == 36 and command == '6+SP') or
                                          (mask == 288 and command == 'SP+H'))
        target = 320 if tech else (START.get(mask) if legacy_actor and (mappings is None or legacy_special)
                                   else mapping.get('action') if mapping else None)
        out = dict(delivery=delivery(row), round=round_no, source=t, mask=mask, expected=target, topic=decision.get('topic'),
                   profile_id=decision.get('profile_id'), previous_decision_known=prev is not None,
                   own_action=player['action_id'], opponent_action=opponent['action_id'],
                   opponent_frame=opponent['action_frame'], status='unknown')
        if mapping is not None or not legacy_actor:
            out.update(character=player.get('character'), style=player.get('style'), command=decision.get('command'),
                       facing_right=player.get('facing_right'), slot=side, normal_mapping=mapping)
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
        if mapping is not None or not legacy_actor:
            out.update(expected_absolute=expected, observed_absolute=absolute, observed_relative=a.get('input_relative'),
                       observed_state=a.get('state_name'))
        if not audit.integer(absolute):
            continue
        if not out['input_matched']:
            out['status'] = 'input_mismatch'
            continue
        if target is None:
            out['status'] = mapping['status'] if mapping else 'unmapped'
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
        if mapping is not None and mapping['status'] == 'observed_training_candidate':
            out['status'] = ('delivery_conflict' if out['delivery']=='disagreement' else
                             direct_start_status(row, native.get((round_no,t+offset-1)), at,
                                                 native.get((round_no,t)), side, mapping))
            if out['status'] == 'observed_start':
                out.update(start=t+offset, delay=offset)
            after = native.get((round_no, t+12))
            if after:
                out['hp_change_12'] = [after['players'][i]['hp'] - row['players'][i]['hp'] for i in (me,1-me)]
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


def relative_readback(frames, samples, identity, offset):
    """Compare absolute and relative masks independently at the observed offset."""
    side = identity['side']
    own = side - 1
    roles = [identity['player'], identity['cpu']] if side == 1 else [identity['cpu'], identity['player']]
    expected_roles = [(role['id'], audit.STYLE[role['style']]) for role in roles]
    native = {(r['round'], r['source']): r for r in frames}
    audit.require(len(native) == len(frames), 'ambiguous relative-readback native clock')

    def bound(row):
        return [(p.get('character'), p.get('style')) for p in row['players']] == expected_roles

    counts = Counter(dict.fromkeys(('decision_frames','same_clock_identity_bound','readback_identity_bound',
                                    'missing_decision_native_frame','missing_readback_native_frame',
                                    'decision_identity_conflict','readback_identity_conflict','decision_rl_dir_unknown',
                                    'decision_rl_dir_conflict','decision_mask_unknown','absolute_compared','absolute_matched',
                                    'relative_compared','relative_matched','absolute_match_relative_compared',
                                    'absolute_match_relative_matched','absolute_match_relative_unknown',
                                    'absolute_match_relative_mismatched','absolute_match_relative_left_right_only'),0))
    mismatch_types = Counter()
    segments = []
    last_segment = None
    segment_count = 0
    unique_samples = set()
    for row in sorted(samples, key=lambda r: (r['round'], r['source'])):
        round_no, tick = row['round'], row['source']
        key = round_no, tick
        audit.require(key not in unique_samples, 'ambiguous relative-readback decision clock')
        unique_samples.add(key)
        decision = row.get('decision')
        if not decision:
            continue
        counts['decision_frames'] += 1
        same = native.get(key)
        later = native.get((round_no,tick+offset))
        if same is None:
            counts['missing_decision_native_frame'] += 1
            continue
        if not bound(row) or not bound(same):
            counts['decision_identity_conflict'] += 1
            continue
        player = row['players'][own]
        right = player.get('facing_right')
        same_right = same['players'][own].get('facing_right')
        if type(right) is not bool or type(same_right) is not bool:
            counts['decision_rl_dir_unknown'] += 1
            continue
        if right is not same_right:
            counts['decision_rl_dir_conflict'] += 1
            continue
        counts['same_clock_identity_bound'] += 1
        if later is None:
            counts['missing_readback_native_frame'] += 1
            continue
        if not bound(later):
            counts['readback_identity_conflict'] += 1
            continue
        counts['readback_identity_bound'] += 1
        relative = decision.get('relative_mask')
        if not audit.integer(relative) or relative < 0:
            counts['decision_mask_unknown'] += 1
            continue
        expected = audit.expected_absolute(relative, right)
        observed = later['players'][own]
        actual_abs, actual_rel = observed.get('input_absolute'), observed.get('input_relative')
        absolute_known = audit.integer(actual_abs) and actual_abs >= 0
        relative_known = audit.integer(actual_rel) and actual_rel >= 0
        counts['absolute_compared'] += absolute_known
        counts['absolute_matched'] += absolute_known and actual_abs == expected
        counts['relative_compared'] += relative_known
        counts['relative_matched'] += relative_known and actual_rel == relative
        if not absolute_known or actual_abs != expected:
            continue
        counts['absolute_match_relative_compared'] += relative_known
        if not relative_known:
            counts['absolute_match_relative_unknown'] += 1
            continue
        if actual_rel == relative:
            counts['absolute_match_relative_matched'] += 1
            continue
        counts['absolute_match_relative_mismatched'] += 1
        left_right_only = actual_rel == audit.expected_absolute(relative,True)
        counts['absolute_match_relative_left_right_only'] += left_right_only
        observed_right = observed.get('facing_right')
        facing = ('rl_dir_unknown' if type(observed_right) is not bool else
                  'rl_dir_unchanged' if observed_right is right else 'rl_dir_changed')
        kind = 'attack' if relative >= 16 else 'pure_direction' if relative else 'neutral'
        mismatch = 'left_right_only' if left_right_only else 'other_relative_difference'
        category = f'{mismatch}:{facing}:{kind}'
        mismatch_types[category] += 1
        example = dict(round=round_no,source=tick,readback_source=tick+offset,
                       command=decision.get('command'),relative_mask=relative,expected_absolute=expected,
                       observed_absolute=actual_abs,observed_relative=actual_rel,
                       decision_rl_dir=right,readback_rl_dir=observed_right,
                       decision_action=player.get('action_id'),decision_action_frame=player.get('action_frame'),
                       readback_action=observed.get('action_id'),readback_action_frame=observed.get('action_frame'),
                       decision_location=row.get('_loc'),readback_location=later.get('_loc'))
        if (last_segment is None or last_segment['category']!=category or last_segment['last']['round']!=round_no
                or last_segment['last']['source']+1!=tick):
            last_segment = dict(category=category,frames=0,first=example)
            segment_count += 1
            if len(segments)<64:
                segments.append(last_segment)
        last_segment['last'] = example
        last_segment['frames'] += 1
    return dict(offset=offset,counts=dict(counts),mismatch_types=dict(mismatch_types),
                mismatch_segment_count=segment_count,mismatch_segments=segments,
                mismatch_segments_truncated=segment_count>len(segments),
                scope='Absolute expectation uses emission facing_right (native rl_dir). Relative expectation uses the emitted '
                      'relative mask. Both are compared independently to the same-round native readback at the observed offset. '
                      'Mismatch categories describe input bits and rl_dir observations without inferring defense or attack effects.')


def segmented_readback(frames, samples, side, global_offset, global_edges, mappings=None):
    """Check input transition timing in uninterrupted decision stretches.

    Segment boundaries use decision source continuity alone. Every offset is
    scored on the same transitions with complete native readback coverage.
    The global execution rows remain the primary report.
    """
    own = side - 1
    native = {(r['round'], r['source']): r for r in frames}
    decisions = {(r['round'], r['source']): r for r in samples}
    audit.require(len(native) == len(frames) and len(decisions) == len(samples), 'ambiguous segmented readback clock')
    segments = []
    for key, row in sorted(decisions.items()):
        if not row.get('decision'):
            continue
        if not segments or not audit.adjacent(segments[-1][-1], row):
            segments.append([])
        segments[-1].append(row)

    # Recheck eligible global mismatch edges with the existing mapping and
    # action-start rules, once for each independently supported local offset.
    global_mismatches = {(r['round'], r['source']): r for r in global_edges if r['status'] == 'input_mismatch'}
    by_offset = {}
    reports = []
    supplemental_counts = Counter()
    for segment in segments:
        transition_count, comparable_count = 0, 0
        matched = Counter(dict.fromkeys(audit.OFFSETS, 0))
        prior = None
        for row in segment:
            mask = row['decision'].get('relative_mask')
            expected = (audit.expected_absolute(mask, row['players'][own].get('facing_right'))
                        if audit.integer(mask) and mask >= 0 else None)
            transition = prior is not None and expected is not None and prior != expected
            prior = expected
            if not transition:
                continue
            transition_count += 1
            observed = {}
            for offset in audit.OFFSETS:
                later = native.get((row['round'], row['source'] + offset))
                observed[offset] = later['players'][own].get('input_absolute') if later else None
            if not all(audit.integer(value) and value >= 0 for value in observed.values()):
                continue
            comparable_count += 1
            for offset, value in observed.items():
                matched[offset] += value == expected

        complete = [offset for offset in audit.OFFSETS if comparable_count and matched[offset] == comparable_count]
        exact = complete[0] if comparable_count >= 3 and len(complete) == 1 else None
        if comparable_count < 3:
            status = 'insufficient_transitions'
        elif not complete:
            status = 'no_exact_offset'
        elif exact is None:
            status = 'ambiguous_exact_offsets'
        else:
            status = 'same_as_global' if exact == global_offset else 'different_from_global'
        round_no, first, last = segment[0]['round'], segment[0]['source'], segment[-1]['source']
        supplemental = []
        if status == 'different_from_global':
            if exact not in by_offset:
                by_offset[exact] = {(r['round'], r['source']): r for r in edges(frames, samples, side, exact, mappings)}
            for key, original in sorted(global_mismatches.items()):
                if key[0] != round_no or not first <= key[1] <= last:
                    continue
                local = by_offset[exact][key]
                supplemental.append(dict(global_edge=original, segment_edge=local))
                supplemental_counts[local['status']] += 1
        reports.append(dict(round=round_no, first_source=first, last_source=last, decision_frames=len(segment),
                            transitions=transition_count, comparable_transitions=comparable_count,
                            offsets={str(o): dict(compared=comparable_count, matched=matched[o],
                                                  mismatched=comparable_count-matched[o]) for o in audit.OFFSETS},
                            full_match_offsets=complete, unique_exact_offset=exact, status=status,
                            supplemental_mismatch_edges=supplemental))
    return dict(global_offset=global_offset, minimum_comparable_transitions=3, segments=reports,
                supplemental_counts=dict(supplemental_counts),
                scope='Segments are uninterrupted same-round decision source frames. Only changed expected absolute masks '
                      'with a known previous consecutive decision and readback at every offset are scored. Unique exact '
                      'offsets require at least three comparable transitions. Supplemental attack edges preserve original '
                      'global mismatches and rerun the original execution start checks at the segment offset.')


def run(root, mappings=None):
    result = []
    report = audit.run(root)
    for item in report['captures']:
        offsets = item['best_observed_transition_offsets']
        record = dict(id=item['id'], identity=item['identity'], sources=item['sources'],
                      offset_evidence=item['input_offset_stats'], observed_offset_candidates=offsets)
        result.append(record)
        if not item['complete_match']:
            record['excluded'] = 'requires complete native match capture'
            continue
        if len(offsets) != 1 or not item['input_offset_stats'][str(offsets[0])].get('transition_matched'):
            record['excluded'] = 'requires unique observed transition offset with matching transitions'
            continue
        paths = [root / copy['file'] for source in item['sources']
                 for copy in (source, *source['duplicate_copies'])]
        _, identity, _, data, sources, missing, _ = audit.load_capture(root, paths)
        if sources != item['sources'] or missing or identity != item['identity']:
            raise ValueError('capture changed during analysis')
        rows = edges(data['frames'], data['samples'], identity['side'], offsets[0], mappings)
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
                      relative_readback=relative_readback(data['frames'],data['samples'],identity,offsets[0]),
                      segmented_readback=segmented_readback(data['frames'],data['samples'],identity['side'],offsets[0],rows,mappings),
                      motion_decisions=motion_rows,
                      motion_edges=dict(Counter(r['motion']['status'] for r in rows if 'motion' in r)),
                      motion_chains=dict(Counter(r['motion_chain'] for r in rows if 'motion_chain' in r)),
                      motion_start_counts=dict(Counter(r['motion']['motion_id'] for r in rows
                          if r.get('motion_chain')=='native_start_observed')),
                      edges=rows)
    return dict(build=audit.BUILD, captures=result, rejected=report['rejected'],
                normal_mapping=mappings.source if mappings is not None else None,
                scope='Offline captures with a unique observed input transition offset. Direct normals use explicit character, '
                      'style, command and native input observations when supplied; their training slot and facing remain explicit. '
                      'Legacy start and throw-tech mappings apply to modern Ingrid only. '
                      'Legacy super starts are observed up to 20 frames. HP changes may include other actions. '
                      'Motion labels distinguish observed candidate decisions from profile IDs and native starts. '
                      'No hit, combo, or causal claim.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--mapping', type=Path, help='reviewed native training normal-mapping.json')
    parser.add_argument('--output', type=Path, help='execution report path (defaults to directory/match-execution.json)')
    args = parser.parse_args()
    root = args.directory.resolve()
    result = run(root, NormalMappings(args.mapping) if args.mapping else None)
    save(args.output or root/'match-execution.json', encode(result).encode())
    for record in result['captures']:
        print(record['id'], record.get('counts', record.get('excluded')))
