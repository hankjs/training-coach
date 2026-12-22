"""Review P2 hurt-audit differences against native variants and SHA-checked trial frames.

All matches are geometry candidates. Never change the actor's facing, select a
runtime FAB style, infer contact or clear the original audit's discrepancies.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

if __package__:
    from . import atemi_audit as audit, motion_index
    from .archive_io import digest, encode, save
    from .audit_native_roster import verify
else:
    import atemi_audit as audit
    import motion_index
    from archive_io import digest, encode, save
    from audit_native_roster import verify


def definitions(root, roster, report):
    """Only load the native files of fighters with at least one reported gap."""
    selected = defaultdict(set)
    counts = Counter()
    for (fighter, style, move), (sha, count) in report.items():
        group = roster['characters'][fighter]
        if sha not in group['sources'].values():
            raise ValueError('Unknown native source in hurt audit.')
        counts[fighter, style] += 1
        if count:
            if fighter == 'common':
                raise ValueError('Cannot assign shared definitions to a player.')
            selected[fighter].add(move)
    expected = {(c, int(s)): n for c, g in roster['characters'].items() for s, n in g['style_actions'].items() if n}
    if counts != expected or len(report) != roster['action_entries']:
        raise ValueError('Incomplete hurt audit inventory.')
    result = []
    for fighter, moves in sorted(selected.items()):
        group = roster['characters'][fighter]
        seen = set()
        for name, sha in sorted(group['sources'].items()):
            raw = audit.verified(root, name, sha)
            style = raw['fab_style_id']
            if (verify(raw) != fighter or raw['build_label'] != roster['build'] or style in seen
                    or len(raw['actions'] or []) != counts[fighter, style]):
                raise ValueError('Native identity or style mismatch.')
            seen.add(style)
            rects = {r['rect_id']: (r['OffsetX'], r['OffsetY'], r['SizeX'], r['SizeY'])
                     for r in raw['rects'] if r['rect_list_id'] == 8}
            for entry in raw['actions'] or []:
                move = entry['action_id']
                archived_sha, n = report.get((fighter, style, move), (None, None))
                if sha != archived_sha:
                    raise ValueError('Hurt audit and native actions differ.')
                if move in moves:
                    result.append(dict(character_id=int(fighter), character=group['name'], action=move,
                                       fab_style_candidate=style, native_file=name, native_sha256=sha,
                                       reported_differences=n, layers=audit.layers(entry['keys'], rects)))
        if seen != set(map(int, group['style_actions'])):
            raise ValueError('Missing native style.')
    return result


def native_shape(definition, frame):
    """Return flagged, forward-normalized boxes only when the cached span agrees."""
    spans = [s for s in definition['geometry_spans'] if s['start'] <= frame < s['end_exclusive']]
    if len(spans) != 1 or not spans[0]['boxes_fixed']:
        return None
    boxes = set()
    for layer in definition['layers']:
        if not layer['start'] <= frame < layer['end_exclusive'] or layer['layer'] in ('atemi', 'special'):
            continue
        if (layer['layer'] != 'hurt' or layer['condition'] != 0 or layer['immune'] != 0
                or not audit.integer(layer['type_flag']) or layer['type_flag'] not in (1, 3)
                or not layer['boxes']):
            return None
        boxes.update(audit.scaled(layer['boxes'], motion_index.SCALE//100))
    return boxes if {b[:4] for b in boxes} == set(spans[0]['boxes_fixed']) else None


def verify_all_counts(db, report, references):
    """Validate every CSV row, including zeroes, before opening trial originals."""
    by_move = defaultdict(list)
    for key, reference in references.items():
        fighter, style, move = key
        if fighter != 'common':
            by_move[int(fighter), move].append((key, reference['geometry_spans']))
    live = {idx: tuple(map(tuple, json.loads(payload))) for idx, payload in db.execute('SELECT id,rects FROM shapes')}
    counts = Counter()
    for cid, move, frame, shape, n in db.execute('''
            SELECT character,action,action_frame,hurt,count(*) FROM samples WHERE side=2 AND hurt IS NOT NULL
            GROUP BY character,action,action_frame,hurt'''):
        for key, spans in by_move.get((cid, move), ()):
            if audit.geometry_difference(spans, frame, live[shape]) is not None:
                counts[key] += n
    for key, (_, n) in report.items():
        if counts[key] != n:
            raise ValueError(f'Hurt audit differs from indexed frames for {key}: CSV {n}, snapshot {counts[key]}.')


def differences(root, meta, geometry, report, variants):
    """Recompute each selected CSV row by exact P2 sample identity and span."""
    references = {key: dict(native_sha256=sha, action=key[2]) for key, (sha, _) in report.items()}
    audit.attach_geometry(root, geometry, references.values(), motion_index.SCALE//100)
    pending = defaultdict(list)
    counts = Counter()
    captures = {}
    with audit.read_db(root/meta['file']) as db:
        verify_all_counts(db, report, references)
        for (cid, move), styles in sorted(variants.items()):
            for style, definition in styles.items():
                definition['geometry_spans'] = references[str(cid), style, move]['geometry_spans']
            for cap, idx, source, frame, state, right, x, y, payload, name, sha, build, kind in db.execute('''
                SELECT s.capture,s.idx,s.source_frame,s.action_frame,s.state,s.right_facing,s.x,s.y,h.rects,
                       c.file,c.sha,c.build,c.kind FROM samples s JOIN captures c ON c.id=s.capture
                LEFT JOIN shapes h ON h.id=s.hurt WHERE s.character=? AND s.side=2 AND s.action=?
                ORDER BY s.capture,s.idx''', (cid, move)):
                if build != meta['build']:
                    raise ValueError('Motion build mismatch.')
                if payload is None:
                    continue
                live = tuple(map(tuple, json.loads(payload)))
                for style, definition in sorted(styles.items()):
                    expected = audit.geometry_difference(definition['geometry_spans'], frame, live)
                    if expected is None:
                        continue
                    counts[style] += 1
                    captures[cap] = dict(file=name, sha256=sha, kind=kind)
                    pending[cap].append(dict(capture=cap, idx=idx, side=2, source_frame=source,
                                             character_id=cid, action=move, action_frame=frame, state=state,
                                             right_facing=right, x=x, y=y, fab_style_candidate=style,
                                             hurt_fixed=live, geometry_fixed=expected))
            if any(counts[s] != d['reported_differences'] for s, d in styles.items()):
                raise ValueError(f'Hurt audit differs from indexed frames for {cid}/{move}.')
            counts.clear()
    return pending, captures


def direction_history(frames):
    """Follow uninterrupted action instances. A clip starting mid-action has unknown entry."""
    previous = None
    for idx, frame in enumerate(frames):
        actor = frame['players'][1]
        changed = previous is None or previous['action_id'] != actor['action_id']
        if changed or actor['action_frame'] < previous['action_frame']:
            entry = dict(idx=idx, source_frame=frame['source_frame'], action_frame=actor['action_frame'],
                         facing_right=actor['facing_right'], state=actor['state_name'],
                         previous_action=previous['action_id'] if previous else None,
                         entry_observed=bool(idx and changed and actor['action_frame'] == 0))
            turns = []
        elif previous['facing_right'] != actor['facing_right']:
            turns.append(dict(idx=idx, source_frame=frame['source_frame'], action_frame=actor['action_frame'],
                              facing_right=actor['facing_right']))
        previous = actor
        yield entry, list(turns)


def classify(row, styles):
    frame, style = row['action_frame'], row['fab_style_candidate']
    live = set(row['hurt_fixed'])
    shapes = {s: native_shape(d, frame) for s, d in styles.items()}
    original = shapes[style]
    row['other_style_matches'] = []
    row['horizontal_mirror_exact'] = False
    if not original:
        return 'undetermined', 'native_shape_unconfirmed'
    if any(not audit.integer(b[4]) or b[4] not in (1, 3) for b in live):
        return 'undetermined', 'unknown_live_flag'
    row['other_style_matches'] = sorted(s for s, shape in shapes.items() if s != style and shape == live)
    row['horizontal_mirror_exact'] = {(-r, -l, b, t, f) for l, r, b, t, f in original} == live
    entry = row['entry']
    after_turn = (entry['entry_observed'] and len(row['turns']) == 1
                  and entry['facing_right'] != row['facing_right'])
    if row['horizontal_mirror_exact'] and after_turn:
        if row['other_style_matches']:
            return 'undetermined', 'both_mirror_and_style_match'
        return 'post_turn_mirror_candidate', 'single_observed_turn_and_exact_reflection'
    if row['other_style_matches']:
        return 'other_style_candidate', 'same_action_frame_other_native_style'
    if row['horizontal_mirror_exact']:
        return 'undetermined', 'single_turn_not_established'
    return 'undetermined', 'no_exact_match'


def verify_samples(root, build, pending, captures, variants):
    for cap, tasks in sorted(pending.items()):
        capture = captures[cap]
        raw = audit.verified(root, capture['file'], capture['sha256'])
        trial = raw.get('trial') or {}
        command = trial.get('command')
        capture.update(trial_name=trial.get('name'), wait=trial.get('wait'), target=trial.get('target'),
                       trial_slot=trial.get('slot'),
                       command_sha256=digest(encode(command).encode()) if command else None)
        frames = raw['frames']
        timeline = list(direction_history(frames))
        # Reuse the indexer's offline, slot, build and contiguous-clock checks.
        actors = {r[0]: r for r in motion_index.samples(raw, build, capture['kind']) if r[1] == 2}
        for row in tasks:
            i = row['idx']
            actor = actors.get(i)
            if (actor is None or actor[2] != row['source_frame']
                    or actor[5:12] != (row['character_id'], row['action'], row['action_frame'], row['state'],
                                       row['right_facing'], row['x'], row['y'])
                    or actor[-2] != row['hurt_fixed']):
                raise ValueError('Motion index and trial frame differ: ' + capture['file'])
            player = frames[i]['players'][1]
            row['hurt_fixed'] = actor[-2]
            row['facing_right'] = player['facing_right']
            del row['right_facing']
            row['entry'], row['turns'] = timeline[i]
            styles = variants[row['character_id'], row['action']]
            row['status'], row['reason'] = classify(row, styles)
            row['needs_style_recheck'] = len(styles) > 1
            row['needs_slot_swap'] = True


def mark_opposite(rows, captures):
    # Trial commands are relative and describe the plan. The action may also
    # turn between the press and a later branch. Only pair geometric evidence.
    groups = defaultdict(list)
    for row in rows:
        row['opposite_geometry_observed'] = False
        row['needs_opposite_facing'] = True
        row['needs_opposite_command_verification'] = True
        cap = captures[row['capture']]
        if (row['status'] == 'undetermined' or not row['entry']['entry_observed']
                or cap['trial_slot'] != 2 or not cap['command_sha256']):
            continue
        key = (cap['kind'], cap['trial_name'], cap['target'], cap['command_sha256'],
               row['entry']['previous_action'], row['entry']['state'],
               row['character_id'], row['action'], row['fab_style_candidate'], row['action_frame'],
               row['status'], tuple(row['other_style_matches']), row['state'], row['hurt_fixed'],
               tuple(t['action_frame'] for t in row['turns']))
        groups[key].append(row)
    for group in groups.values():
        if len({r['entry']['facing_right'] for r in group}) == 2:
            for row in group:
                row['opposite_geometry_observed'] = True


def review(root):
    root = Path(root).resolve()
    out = root/'derived'
    files = {name: (out/name).read_bytes() for name in
             ('roster.json', 'motion-index.json', 'geometry.json', 'hurt-audit.csv')}
    roster, motion, geometry = (json.loads(files[name]) for name in ('roster.json', 'motion-index.json', 'geometry.json'))
    build = roster['build']
    if geometry['build'] != build or motion['build'] != build or motion['scale'] != motion_index.SCALE:
        raise ValueError('Geometry or motion build/scale mismatch.')
    report = audit.reported_counts(files['hurt-audit.csv'], build)
    selected = definitions(root, roster, report)
    variants = defaultdict(dict)
    for d in selected:
        variants[d['character_id'], d['action']][d['fab_style_candidate']] = d
    pending, captures = differences(root, motion, geometry, report, variants)
    verify_samples(root, build, pending, captures, variants)
    rows = [row for cap in sorted(pending) for row in pending[cap]]
    mark_opposite(rows, captures)
    if len(rows) != sum(count for sha, count in report.values()):
        raise ValueError('Incomplete discrepancy coverage.')
    for d in selected:
        d['counts'] = Counter(r['status'] for r in rows if
                              (r['character_id'], r['action'], r['fab_style_candidate']) ==
                              (d['character_id'], d['action'], d['fab_style_candidate']))
    if any((out/name).read_bytes() != payload for name, payload in files.items()):
        raise ValueError('Archive changed during review.')
    result = dict(schema=1, build=build, motion_version=motion['version'], motion_file=motion['file'],
                  geometry_version=geometry['version'], geometry_file=geometry['file'],
                  input_sha256={name: digest(payload) for name, payload in files.items()},
                  definitions=selected, captures={str(k): v for k, v in captures.items()}, samples=rows,
                  scope='P2 hurt-audit discrepancies only, counted per native style. Opposite action-entry '
                        'geometry does not verify opposite command inputs. Facing retests remain required. '
                        'No runtime style, collision direction, outcome or P1 equivalence inferred.',
                  coordinates='Actor-relative forward positive. Native boxes in hundredths. Fixed hurt boxes '
                              '[left,right,bottom,top,type_flag]. Geometry omits flags. Actor x/y are world fixed.',
                  scale=motion_index.SCALE,
                  summary=dict(checked_definitions=len(report), reported_actions=sum(n > 0 for sha, n in report.values()),
                               reported_differences=len(rows), checked_captures=len(captures),
                               checked_native_sources=len({d['native_sha256'] for d in selected}),
                               counts=Counter(r['status'] for r in rows),
                               **{k: sum(r[k] for r in rows) for k in
                                  ('opposite_geometry_observed', 'needs_opposite_command_verification',
                                   'needs_opposite_facing', 'needs_slot_swap', 'needs_style_recheck')}))
    code = b''.join(Path(__file__).with_name(name+'.py').read_bytes() for name in
                    ('rectangle_review', 'atemi_audit', 'motion_index', 'audit_native_roster'))
    result['version'] = digest(code + encode(result).encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--save', action='store_true', help='Replace derived/rectangle-review.json atomically.')
    args = parser.parse_args()
    result = review(args.root)
    if args.save:
        save(args.root/'derived'/'rectangle-review.json', encode(result).encode())
    print(encode(dict(build=result['build'], version=result['version'], **result['summary'])))


if __name__ == '__main__':
    main()
