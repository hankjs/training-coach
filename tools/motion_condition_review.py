"""Read-only review of unresolved action probes, native definitions and reach samples.

Writes an explicitly selected external analysis file, never derived archive state.
Runtime form, activation conditions and unobserved action definitions are pending.
"""
import argparse
from collections import Counter, defaultdict
import csv
import io
import json
from pathlib import Path
import sqlite3

from . import atemi_audit, collection_queue, motion_index, roster_commands, special_trials
from .archive_io import digest, encode, save


# Source-backed candidate setups from the local move_reference / command catalog.
# The observed native IDs still need matching in each proposed setup.
SETUPS = {
    'luke': ('followup', '236PP > PP Fatal Shot; or 214PP hit > PP DDT. Verify parent action and contact.'),
    'kimberly': ('command_or_resource', 'Compare 22P/PP spray can placement with 22K/KK candidate; verify stock and any hold.'),
    'chunli': ('hit_or_block_followup', '236KK OD Hundred Lightning Kicks must hit/block before KK extension.'),
    'ken': ('variant_or_contact', '236236P: compare first-hit cinematic, whiff, and low-HP CA with the same command.'),
    'rashid': ('followup', '214P > 4K/6K or fully charged OD Whirlwind Shot before kick followup. Exact target needs confirmation.'),
    'guile': ('resource_or_followup', '214214P Solid Puncher then PP/4PP/6PP; also 214P > 6PP Sonic Cross. Check active timer.'),
    'jamie': ('resource', '22P drink; verify level 2 for 236K/KK Bakkai, level 3 for 63214K/KK Tenshin (near grounded target).'),
    'akuma': ('form', '4+Taunt then 2+Taunt during reference frames 592–628; verify completed rice-ball transformation.'),
    'mbison': ('form', '214P hit to plant Psycho Mine then 6+Taunt to detonate; confirm Shin Bison before 214214P or 623PP.'),
    'terry': ('hit_and_resource_followup', '214214P Power Geyser hit, PP Twin Geyser (3 Drive bars), PP Triple Geyser (1 extra SA bar).'),
    'cviper': ('followup', '214P Tracer Combination parent then 6PP. Verify command and branch in observed timeline.'),
    'alex': ('hit_and_resource_followup', 'HP Flash Chop to back turn, OD Power Drop then PP Omega Wing Buster with 2 SA bars.'),
    'blanka': ('command_or_resource', 'Compare 214P/PP and 22P reference inputs with 214+LP+LK+MK; verify Blanka-chan stock.'),
}


def condition_route(row):
    name, fighter = row['recipe'], row['character']
    if row['reference_probe']:
        return 'candidate_id_missing', 'Map the recorded sequence to command reference and check resource/variant conditions.'
    if fighter == 'ingrid':
        if '-ext-' in name and '-delay' in name:
            return 'hit_or_air_followup', 'Confirm parent hit and target posture before varying the followup delay.'
        if row['control'] == 'classic':
            return 'form', 'Back Taunt summons Monoid; return/high-five preceded by LP LP 4 LK HK. Verify Dark Ingrid and duration.'
        if 'hold' in name:
            return 'hold_duration', 'Compare SP hold and release timing; preserve 904 > 901 as observed.'
        return 'variant_or_resource', 'Compare resource and input conditions; test native candidate and observed branch.'
    if fighter == 'guile':
        if '[4]646' in name:
            return 'charge', 'Compare complete charge + 646 and alternate charged release timing, measure actual charge.'
        if '214+' in name:
            return 'variant_or_resource', 'OD Sonic Blade: compare pair of punch buttons and subsequent native branch.'
    if fighter == 'cviper':
        if '214214+' in name:
            return 'command_mapping', 'Compare single punch 214214P observed in reference probes to two-punch candidate.'
        if name.endswith(('-6+MP', '-6+HK')):
            return 'command_mapping', 'Compare native 6MP elbow / 6HK double kick timelines; source ID conflict remains.'
    if fighter == 'mbison' and ('+LP+MP+HP' in name or '+LK+MK+HK' in name):
        return 'form_or_command_unresolved', 'Inspect hidden/taunt command evidence before treating three-button neutral as executable.'
    return SETUPS.get(fighter, ('unresolved', 'Investigate exact command, native branch and state conditions before retesting.'))


def player_state(p):
    keys = ('character', 'style', 'action_id', 'action_frame', 'state_name', 'facing_right', 'x', 'y',
            'hp', 'drive', 'super', 'hitstop', 'hitstun', 'blockstun', 'input_absolute', 'input_relative')
    return {key: p.get(key) for key in keys}


def transitions(frames, slot, start=0):
    result = []
    for i in range(start, len(frames)):
        actor = frames[i]['players'][slot-1]
        previous = frames[i-1]['players'][slot-1] if i else None
        if i == start or actor['action_id'] != previous['action_id']:
            result.append(dict(idx=i, source_frame=frames[i]['source_frame'], **player_state(actor)))
    return result


def probe_original(root, db, row, source, build):
    capture = atemi_audit.verified(root, source['file'], source['sha256'])
    frames, trial = capture['frames'], capture['trial']
    collection_queue.validate_header(frames[0], trial, capture['summary'], row, build)
    indexed = db.execute('''SELECT c.id,c.frames,d.slot,d.recipe,d.button_idx,d.expected_action,d.observed_idx
                            FROM captures c JOIN commands d ON d.capture=c.id WHERE c.sha=? AND c.file=?''',
                         (source['sha256'], source['file'])).fetchone()
    validated = special_trials.validate(capture)
    if indexed is None or indexed[1] != len(frames) or tuple(indexed[2:]) != validated:
        raise ValueError(f"Probe index mismatch: {source['file']}")
    # Reuse actual native clocks, identity, local context, and rectangle checks.
    observations = sum(1 for _ in motion_index.samples(capture, build, 'special'))
    if observations != len(frames)*2:
        raise ValueError('Incomplete paired observations.')
    slot, wait = trial['slot'], trial['wait']
    actions = transitions(frames, slot, wait)
    actual = [r['action_id'] for r in actions[1:] if r['action_id'] >= 600]
    if actual != source['observed_action_ids']:
        raise ValueError(f"Probe action sequence changed: {source['file']}")
    losses = []
    for side in (1, 2):
        for i in range(wait+1, len(frames)):
            prev, actor = (frames[j]['players'][side-1] for j in (i-1, i))
            if actor['hp'] < prev['hp']:
                losses.append(dict(idx=i, side=side, damage=prev['hp']-actor['hp'],
                                   action=actor['action_id'], state=actor['state_name']))
    return dict(**source, capture_id=indexed[0], frames=len(frames), original_plan=trial,
                before_command=[player_state(p) for p in frames[wait]['players']],
                initial=[player_state(p) for p in frames[0]['players']],
                last=[player_state(p) for p in frames[-1]['players']], transitions=actions, losses=losses)


def native_inventory(root, roster):
    inventory = {}
    by_action = defaultdict(list)
    for cid, group in roster['characters'].items():
        for name, sha in group['sources'].items():
            raw = atemi_audit.verified(root, name, sha)
            if raw['build_label'] != roster['build'] or atemi_audit.verify(raw) != cid:
                raise ValueError(f'Native identity differs: {name}')
            style = raw['fab_style_id']
            for action in raw['actions'] or []:
                key = (cid, style, action['action_id'], sha)
                if key in inventory:
                    raise ValueError('Duplicate native definition.')
                edges = []
                key_types = Counter()
                for sub in action['keys'] or []:
                    kind, fields = sub['type'], sub['fields_raw']
                    key_types[kind] += 1
                    target_field = {'BranchKey': 'Action', 'ShotKey': 'ActionId'}.get(kind)
                    if target_field and fields.get(target_field) is not None:
                        edges.append(dict(type=kind, target=fields[target_field],
                                          start=sub['start_frame'], end=sub['end_frame'], fields=fields))
                row = dict(source=name, native_source_sha256=sha, character_id=cid,
                           native_style=style, action_id=action['action_id'], action_frame=action['action_frame'],
                           key_types=key_types, outgoing=edges)
                inventory[key] = row
                for edge in edges:
                    by_action[cid, edge['target']].append(dict(source=action['action_id'], style=style,
                                                               source_file=name, native_source_sha256=sha, **edge))
    if len(inventory) != roster['action_entries']:
        raise ValueError('Native definition inventory differs.')
    return inventory, by_action


def gap_review(queue, hurt_rows, inventory, parents, observations, p1_only, probes):
    rows = {}
    # Native definition identity is shared between side tasks and recipe tasks.
    probe_recipes = defaultdict(list)
    for r in probes:
        for action in r['candidate_action_ids']:
            probe_recipes[str(r['character_id']), action].append(r['recipe'])
    for group in queue['native_action_gaps']['groups']:
        cid, style, sha = str(group['character_id']), group['native_style'], group['native_source_sha256']
        for category, actions in group['actions_by_command_category'].items():
            for action in actions:
                key = (cid, style, action, sha)
                if key in rows:
                    raise ValueError('Duplicate queued native definition.')
                observed = observations.get((cid, action), {})
                expected = 'other_side_observed' if 1 in observed and 2 not in observed else 'no_native_observed_action_id'
                if 2 in observed or expected != group['state']:
                    raise ValueError(f'Published side observation differs: {key}')
                if bool(observed) != ((cid, action) in p1_only):
                    raise ValueError(f'Side audit differs from motion index: {key}')
                command = roster_commands._catalog().get(cid, {}).get('actions', {}).get(str(action))
                incoming = parents.get((cid, action), [])
                if observed:
                    route = 'reuse_observed_other_side_form_pending'
                elif incoming:
                    route = 'native_parent_setup_pending'
                elif category != 'unknown':
                    route = 'command_or_state_setup_pending'
                else:
                    route = 'unknown_action_trigger'
                rows[key] = dict(**inventory[key], state=group['state'], command_category=category,
                                 command_reference=command, route=route, incoming=incoming,
                                 observed=observed, failed_probe_recipes=probe_recipes[cid, action])
    for row in hurt_rows:
        if row['角色编号'] != 'common':
            continue
        key = ('common', int(row['原生形态候选']), int(row['动作']), row['原生来源 SHA256'])
        if key in rows:
            raise ValueError('Duplicate common definition.')
        rows[key] = dict(**inventory[key], state='common_definitions_unassigned',
                         route='resolve_actor_ownership', incoming=parents.get(('common', key[2]), []))
    counts = Counter(row['state'] for row in rows.values())
    if counts != queue['native_action_gaps']['counts']:
        raise ValueError('Definition gap counts differ.')
    # Strong check on queue overlap: only same-side task duplicates are linked.
    for row in queue['native_action_gaps']['side_tasks']['offline_reuse_p1']:
        key = str(row['character_id']), row['native_style'], row['action_id'], row['native_source_sha256']
        if rows[key]['state'] != 'other_side_observed':
            raise ValueError('Other-side reuse task not accounted for.')
        rows[key]['p1_reuse_scope'] = row['observed_scope']
    return list(rows.values())


def adjacent_points(points):
    """Check all consecutive *observed* point transitions, including sparse/mixed."""
    def signature(point):
        return ('mixed' if point['hits'] and point['misses'] else 'hit' if point['hits'] else 'miss')
    return [(a['distance'], b['distance']) for a, b in zip(points, points[1:])
            if signature(a) != signature(b)]


def distance_review(root, db, bounds, audit, build):
    sources = {}
    for trials in [*audit['accepted'].values(), *(r['trials'] for r in audit['pending'])]:
        for trial in trials:
            if trial['sha256'] in sources and sources[trial['sha256']] != trial:
                raise ValueError('Conflicting measured distance source.')
            sources[trial['sha256']] = trial
    results = []
    for row in bounds['rows']:
        if row['build'] != build:
            raise ValueError('Distance build differs.')
        points = []
        boundaries = adjacent_points(row['points'])
        boundary_distances = {d for pair in boundaries for d in pair}
        for point in row['points']:
            trials = [sources[sha] for sha in point['sources']]
            hits = [t for t in trials if t['contact'] is not None]
            if (any(t['distance'] != point['distance'] for t in trials)
                    or len(hits) != point['hits'] or len(trials)-len(hits) != point['misses']
                    or sorted({t['contact'] for t in hits}) != point['contact_frames']):
                raise ValueError('Measured point differs from spacing audit.')
            summaries = []
            for t in trials:
                entry = dict(sha256=t['sha256'], file=t['file'], start_action_frames=[t['own_frame'], t['opponent_frame']],
                             walk=t['walk'], wait=t['wait'], contact=t['contact'], damage=t['observed_damage'],
                             events=t['events'], observed_frames=t['observed_frames'])
                # Check source SHA and exact context on both ends of every observed transition,
                # plus the nearest point when no hit was ever seen.
                if point['distance'] in boundary_distances or point['distance'] == row['miss'] or point['distance'] == row['hit']:
                    raw = atemi_audit.verified(root, t['file'], t['sha256'])
                    indexed = db.execute('SELECT file,frames FROM captures WHERE sha=?', (t['sha256'],)).fetchone()
                    if indexed != (t['file'], len(raw['frames'])):
                        raise ValueError('Distance source not in published motion index.')
                    summary = raw['summary']
                    if (summary['attack'] != row['move'] or summary['x'] != t['distance']
                            or summary['hit'] != (t['contact'] is not None)
                            or summary['actions'] != [row['own'], row['target']]
                            or raw['frames'][0]['build_label'] != build
                            or raw['frames'][0]['players'][1]['character'] != row['opponent']):
                        raise ValueError(f"Distance original differs: {t['file']}")
                    start = summary['start']
                    entry['original_sha_verified'] = True
                    entry['initial'] = [player_state(p) for p in raw['frames'][0]['players']]
                    entry['at_attack'] = [player_state(p) for p in raw['frames'][start]['players']]
                    entry['command'] = raw['trial']
                    entry['ending'] = [player_state(p) for p in raw['frames'][-1]['players']]
                summaries.append(entry)
            points.append(dict(**point, trials=summaries))
        results.append(dict(**{k: v for k, v in row.items() if k != 'points'}, points=points,
                            adjacent_outcome_transitions=boundaries,
                            scope='Observed samples; distance interval interior and exact matching of setup pending.'))
    return results


def rectangle_cases(root, report):
    """Keep each anomalous raw command and the exact native-facing observations."""
    by_capture = defaultdict(list)
    for row in report['samples']:
        by_capture[row['capture']].append(row)
    results = []
    for capture_id, samples in by_capture.items():
        info = report['captures'][str(capture_id)]
        raw = atemi_audit.verified(root, info['file'], info['sha256'])
        trial, frames = raw['trial'], raw['frames']
        for sample in samples:
            frame = frames[sample['idx']]
            actor = frame['players'][sample['side']-1]
            if (frame['source_frame'] != sample['source_frame'] or actor['action_id'] != sample['action']
                    or actor['action_frame'] != sample['action_frame'] or actor['facing_right'] != sample['facing_right']):
                raise ValueError('Rectangle example differs from raw source.')
        results.append(dict(capture=capture_id, file=info['file'], sha256=info['sha256'], trial=trial,
                            origin=[player_state(p) for p in frames[0]['players']],
                            start=[player_state(p) for p in frames[trial['wait']]['players']], samples=samples))
    return results


def review(root):
    derived = root/'derived'
    names = ('collection-queue.json', 'roster.json', 'motion-index.json', 'side-motion-audit.json',
             'hurt-audit.csv', 'special-audit.csv', 'special-audit.json', 'spacing-bounds.json',
             'spacing-audit.json', 'distance-plan.json', 'rectangle-review.json',
             'geometry.json', 'metadata.json')
    payloads = {name: (derived/name).read_bytes() for name in names}
    data = {name: json.loads(payload) for name, payload in payloads.items()
            if name.endswith('.json') and name != 'side-motion-audit.json'}
    # The canonical report stores its huge recorded-frame array before these
    # summary objects. Avoid materializing that array just to reconcile gaps.
    side_tail = payloads['side-motion-audit.json'][-4*1024*1024:].decode('utf-8', errors='ignore')
    side_meta = collection_queue.json_part(side_tail, 'motion_index')
    side_gaps = collection_queue.json_part(side_tail, 'p1_native_gaps')
    queue, roster, meta = (data[name] for name in names[:3])
    build = meta['build']
    for name, value in data.items():
        if value.get('build', build) != build:
            raise ValueError(f'Build mismatch: {name}')
    gaps = queue['native_action_gaps']
    if (gaps['motion_index']['version'] != meta['version']
            or gaps['motion_index']['metadata_sha256'] != digest(payloads['motion-index.json'])
            or side_meta['version'] != meta['version'] or side_meta['file'] != meta['file']
            or gaps['side_audit']['sha256'] != digest(payloads['side-motion-audit.json'])
            or gaps['hurt_audit_sha256'] != digest(payloads['hurt-audit.csv'])):
        raise ValueError('Published queue sources changed.')
    rectangle = data['rectangle-review.json']
    if (rectangle['motion_version'] != meta['version'] or rectangle['motion_file'] != meta['file']
            or rectangle['geometry_version'] != data['geometry.json']['version']
            or any(digest(payloads[name]) != sha for name, sha in rectangle['input_sha256'].items())):
        raise ValueError('Rectangle review source generation differs.')
    if data['distance-plan.json']['windows_version'] != data['metadata.json']['windows_version']:
        raise ValueError('Distance plan window generation differs.')
    reference_sha = {path.name: digest(path.read_bytes())
                     for path in (roster_commands.CATALOG, roster_commands.REFERENCE)}
    db = sqlite3.connect((root/meta['file']).resolve().as_uri()+'?mode=ro', uri=True)
    db.execute('PRAGMA mmap_size=536870912')
    probes = []
    cinematic = []
    audit_status = data['special-audit.json']['recipes']
    csvrows = {r['SHA256']: r for r in csv.DictReader(io.StringIO(payloads['special-audit.csv'].decode('utf-8-sig')))}
    for row in queue['special_probes']:
        if row['character'] == 'ingrid' and 1287 in row['candidate_action_ids']:
            cinematic.extend(probe_original(root, db, row, s, build) for w in row['waits'] for s in w['audited'])
        if row['state'] != 'review_conditions':
            continue
        category, setup = condition_route(row)
        originals = []
        for wait in row['waits']:
            for source in wait['audited']:
                expected = collection_queue.audit_row(csvrows[source['sha256']], row)
                if any(source[k] != expected[k] for k in source):
                    raise ValueError('Probe queue and special audit differ.')
                originals.append(probe_original(root, db, row, source, build))
        expected_status = '已双测，缺候选编号' if row['reference_probe'] else row['audit_pair_verdict']
        if {a['wait'] for a in originals} != {16, 33} or audit_status[row['recipe']] != expected_status:
            raise ValueError('Missing independent probe start or changed audit.')
        probes.append(dict(**row, route=category, proposed_setup=setup, runtime_conditions_verified=False,
                           originals=originals))
    inventory, parents = native_inventory(root, roster)
    observations = defaultdict(dict)
    for cid, action, side, n in db.execute('SELECT character,action,side,count(*) FROM samples GROUP BY character,side,action'):
        observations[str(cid), action][side] = n
    if side_gaps['status'] != 'available' or side_gaps['audit_mismatches']:
        raise ValueError('Unavailable side motion gap reconciliation.')
    p1_only = {(str(r['character_id']), r['action_id']) for r in side_gaps['items']}
    hurt_rows = csv.DictReader(io.StringIO(payloads['hurt-audit.csv'].decode('utf-8-sig')))
    native_gaps = gap_review(queue, hurt_rows, inventory, parents, observations, p1_only, probes)
    for row in probes:
        row['native_candidates'] = [
            {**definition, 'incoming': parents.get((key[0], key[2]), [])}
            for key, definition in inventory.items() if key[0] == str(row['character_id'])
            and key[2] in row['candidate_action_ids']]
    distances = distance_review(root, db, data['spacing-bounds.json'], data['spacing-audit.json'], build)
    rectangles = rectangle_cases(root, rectangle)
    db.close()
    if any((derived/name).read_bytes() != payload for name, payload in payloads.items()):
        raise ValueError('Published archive changed during analysis.')
    return dict(build=build, motion_version=meta['version'], motion_file=meta['file'],
                input_sha256={name: digest(payload) for name, payload in payloads.items()},
                command_reference_sha256=reference_sha,
                summary=dict(probes=len(probes), verified_probe_originals=sum(len(r['originals']) for r in probes),
                             probe_routes=Counter(r['route'] for r in probes),
                             native_gap_definitions=len(native_gaps), native_gap_routes=Counter(r['route'] for r in native_gaps),
                             verified_distance_originals=sum(t.get('original_sha_verified', False)
                                 for r in distances for p in r['points'] for t in p['trials']),
                             distance_groups=Counter(r['status'] for r in distances)),
                probe_reviews=probes, native_gaps=native_gaps, distance_reviews=distances,
                rectangle_summary=rectangle['summary'], rectangle_reproduction_cases=rectangles,
                cinematic_sources=cinematic,
                predicted_distance_candidates=data['distance-plan.json'],
                scope='Offline review only. Proposed setups and native candidate branches need controlled runtime checks.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path, help='Independent analysis file outside published evidence.')
    args = parser.parse_args()
    root, output = args.root.resolve(), args.output.resolve()
    if output.is_relative_to(root):
        parser.error('Output must be outside published archive.')
    result = review(root)
    save(output, encode(result).encode())
    print(encode(result['summary']))


if __name__ == '__main__':
    main()
