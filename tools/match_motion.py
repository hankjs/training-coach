"""Audit the native movement-to-normal-attack chain in match and dual training captures."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import zlib

from . import cpu_match_audit as audit
from . import match_contacts as contacts
from . import match_execution as execution
from .archive_io import digest, encode, save

OFFSET = 3
TARGETS = {130: 640, 256: 618}
POSES = {
    (130, (5, 'SIT'), (9, 'WALK')): 'crouch_medium_vs_approach',
    (130, (5, 'SIT'), (13, 'WALK')): 'crouch_medium_vs_retreat',
    (256, (9, 'WALK'), (5, 'SIT')): 'walk_heavy_vs_crouch',
}
BINDING = ('character', 'style', 'facing_right', 'action_id', 'action_frame', 'state_name',
           'x', 'y', 'input_absolute', 'input_relative', 'hp', 'hitstop', 'hitstun', 'blockstun')
DISTANCE_EPSILON = 0.0001


def group(row, side, mask):
    own, other = (row['players'][i] for i in (side - 1, 2 - side))
    return POSES.get((mask, (own['action_id'], own['state_name']),
                      (other['action_id'], other['state_name'])))


def pair(row, side):
    return [row['players'][i] for i in (side - 1, 2 - side)]


def snapshot(row, side, origin, previous=None):
    ps = pair(row, side)
    distance = abs(ps[0]['x'] - ps[1]['x'])
    anchor = pair(origin, side)
    # Normalize both players' motions to the same axis (own facing at T).
    axis = 1 if anchor[0]['facing_right'] else -1
    current = dict(location=audit.location(row), relative_frame=row['source'] - origin['source'],
                   distance=distance, signed_distance=(ps[1]['x'] - ps[0]['x'])*axis,
                   players=[{**audit.compact_player(p), 'facing_right': p['facing_right'],
                             'input_absolute': p.get('input_absolute'),
                             'position_change': [(p['x'] - base['x'])*axis, p['y'] - base['y']],
                             'qa_motion': p.get('qa_motion')}
                            for p, base in zip(ps, anchor)])
    if previous is not None:
        for p, q, out in zip(ps, pair(previous, side), current['players']):
            out['frame_displacement'] = [(p['x'] - q['x'])*axis, p['y'] - q['y']]
    return current


def window(frames, index, end, side):
    origin = frames[index]
    return [snapshot(frames[i], side, origin, frames[i-1] if i else None)
            for i in range(index, end+1)]


def overlap(row, side):
    """World-space strike/hurt rectangles, separate from native contact."""
    p, q = pair(row, side)
    pb, qb = p.get('boxes'), q.get('boxes')
    if not all(isinstance(b, dict) and b.get('complete') is True and b.get('errors') == 0
               for b in (pb, qb)) or 'strike' not in pb or 'hurt' not in qb:
        return None
    strikes = [] if pb['strike'] is None else pb['strike']
    hurts = qb['hurt']
    if not isinstance(strikes, list) or not isinstance(hurts, list) or not hurts:
        return None
    def valid(rect):
        return (isinstance(rect, dict) and
                all(audit.number(rect.get(k)) for k in ('left','right','bottom','top')) and
                rect['left'] <= rect['right'] and rect['bottom'] <= rect['top'])
    if not all(valid(rect) for rect in strikes + hurts):
        return None
    return any(min(a['right'], b['right']) > max(a['left'], b['left']) and
               min(a['top'], b['top']) > max(a['bottom'], b['bottom'])
               for a in strikes for b in hurts)


def action_result(frames, index, origin, side, round_ends):
    chain = contacts.trace(frames, index, side, round_ends)
    events = chain['observations']
    kinds = [e['kind'] for e in events if e['kind'] and e['target_side'] != side]
    own_kinds = [e['kind'] for e in events if e['kind'] and e['target_side'] == side]
    exit_kinds = [e['kind'] for e in chain['termination']['exit_observations'] if e['kind']]
    reason = chain['termination']['reason']
    if kinds:
        result = '+'.join(dict.fromkeys(kinds))
    elif own_kinds or reason in ('entered_damage_state', 'entered_hold_state'):
        result = 'interrupted_before_target_contact'
    elif exit_kinds or reason in ('capture_end', 'native_frame_gap', 'round_boundary', 'action_identity_unknown',
                                  'action_timing_unknown'):
        result = 'target_contact_unresolved'
    else:
        result = 'no_target_contact_in_action'
    last = index + chain['frames_checked'] - 1
    overlaps = [overlap(frames[i], side) for i in range(index, last+1)]
    first_overlap = next((i for i, value in enumerate(overlaps) if value is True), None)
    geometry = dict(known_frames=sum(value is not None for value in overlaps),
                    checked_frames=len(overlaps),
                    overlap_frames=[audit.location(frames[index+i]) for i,v in enumerate(overlaps) if v],
                    unknown_frames=[audit.location(frames[index+i]) for i,v in enumerate(overlaps) if v is None],
                    first_overlap=(audit.location(frames[index+first_overlap])
                                   if first_overlap is not None else None))
    return dict(contact_result=result, interval=chain, geometry=geometry,
                action_trace=window(frames, origin, last, side))


def match_edges(frames, samples, side, round_ends=()):
    positions = {(r['round'], r['source']): i for i, r in enumerate(frames)}
    decision_index, duplicates = audit.decision_rows(samples)
    audit.require(len(positions) == len(frames) and list(positions) == sorted(positions) and
                  not duplicates, 'ambiguous match source clock')
    result = []
    for edge in execution.edges(frames, samples, side, OFFSET):
        key = edge['round'], edge['source']
        sample = decision_index[key]
        mask = edge['mask']
        name = group(sample, side, mask)
        if name is None:
            continue
        t = edge['source']
        old_decision = decision_index.get((key[0], t-1), {}).get('decision')
        row = dict(group=name, mask=mask, edge=edge, decision_location=audit.location(sample),
                   decision=sample['decision'], decision_context=sample.get('context'), ingress=sample.get('ingress'),
                   status='decision_unresolved')
        result.append(row)
        indices = [positions.get((key[0], tick)) for tick in range(t-1, t+OFFSET+1)]
        if any(i is None for i in indices):
            row['reason'] = 'missing_native_alignment'
            continue
        old, index, _, before, start = indices
        own = pair(frames[index], side)[0]
        same = all(p.get(k) == q.get(k) for p, q in zip(sample['players'], frames[index]['players']) for k in BINDING)
        audit.require(same, 'decision and native frame do not bind')
        row['alignment'] = window(frames, index, start, side)
        row['before_decision'] = snapshot(frames[old], side, frames[index])
        if not old_decision:
            row['reason'] = 'previous_decision_unknown'
            continue
        old_sample = decision_index[(key[0], t-1)]
        audit.require(all(p.get(k) == q.get(k) for p,q in zip(old_sample['players'], frames[old]['players'])
                          for k in BINDING), 'previous decision and native frame do not bind')
        previous_mask = old_decision['relative_mask']
        previous_facing = pair(decision_index[(key[0], t-1)], side)[0]['facing_right']
        previous_absolute = audit.expected_absolute(previous_mask, previous_facing)
        expect = audit.expected_absolute(mask, own['facing_right'])
        before_input = pair(frames[before], side)[0].get('input_absolute')
        seen = pair(frames[start], side)[0].get('input_absolute')
        row['native_delay'] = dict(previous_decision_mask=previous_mask, previous_expected_absolute=previous_absolute,
                                   previous_readback_absolute=before_input, expected_absolute=expect,
                                   observed_absolute=seen, readback_source=t+OFFSET)
        if (not all(audit.integer(value) for value in (previous_absolute,expect,before_input,seen))
                or previous_absolute == expect or previous_absolute != before_input or seen != expect):
            row['reason'] = 'native_input_transition_unconfirmed'
            continue
        row['native_delay']['observed_offset'] = OFFSET
        if edge['status'] != 'observed_start' or pair(frames[start], side)[0]['action_frame'] != 0:
            row.update(status='no_native_start_at_readback',
                       reason=edge['status'] if edge['status'] != 'observed_start' else 'first_action_age_unconfirmed')
            continue
        audit.require(edge['start'] == t + OFFSET, 'unexpected normal start offset')
        row.update(status='native_start_confirmed', **action_result(frames, start, index, side, round_ends))
    return result


def expanded(steps):
    audit.require(isinstance(steps, list) and all(isinstance(s, dict) and
                  audit.integer(s.get('frames')) and s['frames'] > 0 and
                  audit.integer(s.get('relative_mask')) and 0 <= s['relative_mask'] <= 65535
                  for s in steps), 'invalid native training plan')
    return [0] + [s['relative_mask'] for s in steps for _ in range(s['frames'])] + [0]*3


def load_training(path, receipt_path):
    raw_receipt = receipt_path.read_bytes()
    receipt = json.loads(raw_receipt)
    container = path.read_bytes()
    raw = gzip.decompress(container) if path.suffix == '.gz' else container
    audit.require(receipt['sha256'] == digest(raw) and receipt['file'] == path.name,
                  'training checksum or filename differs')
    data = json.loads(raw)
    trial, summary, frames = data['trial'], data['summary'], data['frames']
    side = trial['slot']
    if not trial.get('secondary'):
        return None
    audit.require(side in (1, 2) and trial['kind'] == 'special' and
                  summary['status'] == summary['secondary_status'] == 'completed', 'dual trial not closed')
    source = dict(file=str(path.resolve()), sha256=digest(raw), container_sha256=digest(container),
                  receipt=str(receipt_path.resolve()), receipt_sha256=digest(raw_receipt))
    own, other = expanded(trial['steps']), expanded(trial['secondary_steps'])
    def plan(pairs):
        audit.require(isinstance(pairs,list) and all(isinstance(item,list) and len(item)==2 and
                      audit.integer(item[0]) and 0 <= item[0] <= 65535 and audit.integer(item[1]) and item[1] >= 0
                      for item in pairs),
                      'invalid dual training command')
        return expanded([dict(relative_mask=mask, frames=count) for mask,count in pairs if count])
    audit.require(own == plan([[0,trial['wait']], *trial['command'], [0,trial['tail']]]),
                  'training steps and primary command differ')
    secondary_tail = trial['total'] - trial['wait'] - sum(count for _, count in trial['secondary'])
    audit.require(secondary_tail >= 0 and
                  other == plan([[0,trial['wait']], *trial['secondary'], [0,secondary_tail]]),
                  'training steps and secondary command differ')
    audit.require(len(frames) == len(own) == len(other) == trial['total'] + 4 and
                  summary['total'] == trial['total'] and summary['native']['samples'] == len(frames) and
                  summary['native']['duplicates'] == 0 and summary['native']['calls'] == len(frames)-1 and
                  receipt['frames'] == len(frames) and
                  receipt['recipe'] == trial['name'], 'training frame count or recipe differs')
    first = frames[0]
    if [(p['character'], p['style']) for p in pair(first, side)] != [(32, 'modern'), (10, 'classic')]:
        return None
    expected_matchup = ':'.join(str(p[k]) for p in first['players'] for k in ('character','style')) + ':' + audit.BUILD
    audit.require(first['matchup_key'] == expected_matchup, 'training matchup key differs')
    for i, (frame, a, b) in enumerate(zip(frames, own, other)):
        c = frame['context']
        audit.require(frame['build_label'] == audit.BUILD and c['mode'] == 2 and
                      c['training_verified'] is True and c['network_checked'] is True and
                      c['network_battle'] is False and frame['paused'] is (i == 0) and
                      frame['recording_playing'] is False and frame['clock_direction'] == 1 and
                      all(frame[k] == first[k] for k in ('round', 'segment_key', 'battle_instance', 'matchup_key')) and
                      frame['source_frame'] == first['source_frame'] + i and frame['frame'] == first['frame'] + i,
                      'training frame lost native context or continuity')
        audit.require([(p['character'], p['style']) for p in pair(frame, side)] == [(32,'modern'),(10,'classic')],
                      'training fighter identity changed')
        for player, expected in zip(pair(frame, side), (a, b)):
            audit.require(player['input_relative'] == expected and type(player['facing_right']) is bool and
                          player['input_absolute'] == audit.expected_absolute(expected, player['facing_right']) and
                          all(audit.number(player[k]) for k in ('x','y','hp','action_frame','hitstop','hitstun','blockstun')),
                          'training native input or player field differs')
        frame['source'] = frame['source_frame']
        frame['_loc'] = dict(file=source['file'], collection='frames', index=i, source=frame['source'], round=frame['round'])
    audit.require(summary['native']['source'] == frames[-1]['source'] and path.read_bytes() == container and
                  receipt_path.read_bytes() == raw_receipt, 'training source changed or terminal differs')
    return source, trial, frames


def training_edges(frames, side):
    result = []
    for index in range(1, len(frames)):
        p = pair(frames[index], side)[0]
        prior = pair(frames[index-1], side)[0]
        mask = p['input_relative']
        if mask not in TARGETS or prior['input_relative'] == mask:
            continue
        origin = index - OFFSET
        if origin < 1:
            continue
        sample = frames[origin]
        state_pair = [(p['action_id'], p['state_name']) for p in pair(sample, side)]
        row = dict(group=group(sample, side, mask), mask=mask, state_pair=state_pair,
                   alignment_basis='native_press_minus_3_simulated_decision', status='no_native_start_at_readback',
                   source=frames[index]['source'], alignment=window(frames, origin, index, side),
                   before_decision=snapshot(frames[origin-1], side, sample))
        result.append(row)
        if (p['action_id'] == TARGETS[mask] and p['state_name'] == 'ATCK' and p['action_frame'] == 0 and
                (prior['action_id'] != p['action_id'] or prior['action_frame'] > 0)):
            row.update(status='native_start_confirmed', **action_result(frames, index, origin, side, ()))
    return result


def compare(match, training):
    if match['group'] != training['group'] or match['status'] != 'native_start_confirmed' or training['status'] != 'native_start_confirmed':
        return None
    a, b = match['alignment'], training['alignment']
    if len(a) != OFFSET+1 or len(b) != OFFSET+1:
        return None
    states = ('action_id', 'state_name')
    input_and_age = ('input_relative', 'action_frame')
    phases = all(p[k] == q[k] for m, n in zip(a, b) for p, q in zip(m['players'], n['players'])
                 for k in states)
    age_inputs = phases and all(p[k] == q[k] for m, n in zip(a, b) for p, q in zip(m['players'], n['players'])
                                for k in input_and_age)
    prepress = all(p[k] == q[k] for m,n in zip(a[:-1],b[:-1]) for p,q in zip(m['players'],n['players'])
                   for k in (*states, *input_and_age))
    distance_error = max(abs(m['distance'] - n['distance']) for m, n in zip(a, b))
    movement_error = max(abs(x-y) for m,n in zip(a,b) for p,q in zip(m['players'],n['players'])
                         for field in ('position_change','frame_displacement') for x,y in zip(p[field],q[field]))
    signed_error = max(abs(m['signed_distance'] - n['signed_distance']) for m,n in zip(a,b))
    positions_match = max(distance_error,signed_error,movement_error) <= DISTANCE_EPSILON
    same_facing = all((p['facing_right'] is a[0]['players'][0]['facing_right']) ==
                      (q['facing_right'] is b[0]['players'][0]['facing_right'])
                      for m,n in zip(a,b) for p,q in zip(m['players'],n['players']))
    same_height = all(abs(p['y'] - q['y']) <= DISTANCE_EPSILON
                      for m,n in zip(a,b) for p,q in zip(m['players'],n['players']))
    same_stuns = all(audit.number(p.get(k)) and audit.number(q.get(k)) and p[k] == q[k] for m,n in zip(a,b)
                     for p,q in zip(m['players'],n['players']) for k in ('hitstop','hitstun','blockstun'))
    initial_phase = all(p[k] == q[k] for p,q in zip(a[0]['players'],b[0]['players'])
                        for k in (*states,*input_and_age))
    return dict(same_native_action_path=phases, same_action_age_and_input_path=age_inputs,
                same_decision_action_age_and_input=initial_phase,
                same_action_age_and_input_through_T_plus_2=prepress,
                max_distance_delta=distance_error, max_signed_distance_delta=signed_error,
                max_normalized_motion_delta=movement_error,
                decision_distance_delta=abs(a[0]['distance']-b[0]['distance']),
                readback_distance_delta=abs(a[-1]['distance']-b[-1]['distance']),
                same_normalized_facing_and_height=same_facing and same_height,
                same_stun_and_hitstop_path=same_stuns,
                same_sampled_movement_window=age_inputs and positions_match and same_facing and same_height and same_stuns,
                target_contact_result_match=match['contact_result'] == training['contact_result'])


def describe(rows):
    return dict(Counter(f"{r.get('group') or 'other_pose'}:{r['status']}:{r.get('contact_result','unknown')}" for r in rows))


def run(match_directory, training_directories, ids=None):
    calibration = audit.calibration(match_directory)
    groups = defaultdict(list)
    for path in match_directory.glob('match-*.json*'):
        match = audit.NAME.fullmatch(path.name)
        if match and (ids is None or match[1] in ids):
            groups[match[1]].append(path)
    if ids is not None:
        audit.require(set(groups) == set(ids), 'requested match capture missing')
    matches = []
    for run_id, paths in sorted(groups.items()):
        report = audit.analyze_capture(match_directory, paths, calibration)
        _, identity, command, data, sources, missing, manifest = audit.load_capture(match_directory, paths)
        audit.require(sources == report['sources'] and identity == report['identity'] and not missing and manifest,
                      'match original or manifest missing/changed')
        audit.require((identity['player']['id'], identity['player']['style'], identity['cpu']['id'], identity['cpu']['style'])
                      == (32, 1, 10, 0), 'match fighter pair differs')
        offset = report['input_offset_stats'][str(OFFSET)]
        audit.require(report['best_observed_transition_offsets'] == [OFFSET] and offset['transition_compared'] > 0 and
                      offset['matched'] == offset['compared'] and offset['transition_matched'] == offset['transition_compared'],
                      'match native transition offset is not independently exact')
        terminal = {(b['round'], b['source']) for b in data['boundaries'] if b['fight_st'] in (5,6,7)}
        rows = match_edges(data['frames'], data['samples'], identity['side'], terminal)
        matches.append(dict(id=run_id, identity=identity, capture_command=command, complete_match=report['complete_match'],
                            partial_reasons=report['partial_reasons'], capture_status=report['capture_status'],
                            sources=sources, native_manifest=manifest, input_offset_stats=report['input_offset_stats'],
                            frames=report['frames'], samples=report['samples'], edges=rows))
    training, rejected, seen = [], [], set()
    for directory in training_directories:
        for receipt_path in sorted(directory.glob('special-*.json.summary.json')):
            try:
                receipt = json.loads(receipt_path.read_bytes())
                # The receipt only selects files; actual plans and input readback determine evidence.
                if not any(p.get('mask') in TARGETS for p in receipt.get('presses', [])):
                    continue
                native_name = receipt_path.name.removesuffix('.summary.json')
                path = directory / (native_name + '.gz')
                if not path.is_file():
                    path = directory / native_name
                loaded = load_training(path, receipt_path)
                if loaded is None:
                    continue
                source, trial, frames = loaded
                if source['sha256'] in seen:
                    continue
                seen.add(source['sha256'])
                rows = training_edges(frames, trial['slot'])
                training.append(dict(source=source, trial=trial, edges=rows))
            except (OSError, ValueError, KeyError, TypeError, AttributeError, zlib.error, EOFError) as error:
                rejected.append(dict(receipt=str(receipt_path.resolve()), error=str(error)))
    comparisons = []
    for item in matches:
        for row in item['edges']:
            candidates = []
            for capture in training:
                for other in capture['edges']:
                    relation = compare(row, other)
                    if relation:
                        candidates.append(dict(sha256=capture['source']['sha256'], source=other['source'],
                                               recipe=capture['trial']['name'], contact_result=other['contact_result'], **relation))
            candidates.sort(key=lambda c: (not c['same_action_age_and_input_path'], not c['same_native_action_path'],
                                           c['max_normalized_motion_delta'], c['max_distance_delta']))
            comparisons.append(dict(match_id=item['id'], match_decision=row['decision_location'], group=row['group'],
                                    contact_result=row.get('contact_result'), candidates=candidates))
    matched = [r for m in matches for r in m['edges']]
    trained = [r for m in training for r in m['edges']]
    return dict(schema='footwork-coach.match-motion.v1', build=audit.BUILD,
                source_match_directory=str(match_directory.resolve()), training_directories=[str(d.resolve()) for d in training_directories],
                scope='Only modern Ingrid versus classic Ken and masks 130/256. Match T is an actual decision; '
                      'training T is a simulated decision clock three frames before the measured press. Contact kinds '
                      'come from native stun/HP changes and label the observed target; no causal or cancel inference. '
                      'Positive-area rectangle overlap is independently reported where both complete native box sets and target hurt rectangles exist. '
                      'Same sampled movement window checks relative input, action ID/state/age, stun/hitstop, normalized facing, height, motion and signed distance '
                      'within 0.0001 for T..T+3 only. Other comparisons are controls, not certified applicable profiles.',
                position_tolerance=DISTANCE_EPSILON, matches=matches, training=training, rejected_training=rejected,
                summary=dict(match_edges=describe(matched), training_edges=describe(trained),
                             same_sampled_movement_windows=sum(any(c['same_sampled_movement_window'] for c in r['candidates'])
                                                               for r in comparisons)), comparisons=comparisons)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('match_directory', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--training-directory', type=Path, action='append', required=True)
    parser.add_argument('--match-id', action='append')
    args = parser.parse_args()
    report = run(args.match_directory, args.training_directory, args.match_id)
    save(args.output, encode(report).encode())
    print(report['summary'])
    print('Rejected training receipts:', len(report['rejected_training']))
