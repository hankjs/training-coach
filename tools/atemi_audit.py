"""Audit native ordinary and special DamageCollisionKey layers offline.

The comparison is geometric. A box in collision_infos.other is not proof of
armor, counter activation, a throw, immunity or the actor's current FAB style.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, contextmanager, ExitStack
import csv
import io
import json
from pathlib import Path
import sqlite3
import tempfile

if __package__:
    from .archive_io import digest, encode, save
    from .audit_native_roster import verify
else:
    from archive_io import digest, encode, save
    from audit_native_roster import verify

MEMORY_SNAPSHOT_LIMIT = 384 * 1024 * 1024


def integer(value):
    return type(value) is int or (type(value) is float and value.is_integer())


def damage_layer(fields_raw):
    """Classify a damage key only. Validate conditions and flags separately."""
    kind = fields_raw.get('CollisionType')
    if not integer(kind):
        return 'unknown'
    if kind == 0:
        return 'hurt'
    index = fields_raw.get('AtemiDataListIndex')
    if kind == 1 and integer(index) and index >= 0:
        return 'atemi'
    return 'special' if kind in (1, 2) else 'unknown'


def project(key, rects):
    """Native actor space (forward positive), coordinates in hundredths."""
    f = key['fields_raw']
    root = f.get('RootOffset')
    if not isinstance(root, dict) or not all(integer(root.get(c)) for c in ('X', 'Y')):
        return None
    boxes = set()
    for part in ('HeadList', 'BodyList', 'LegList'):
        for number in f.get(part) or []:
            rect = rects.get(number)
            if not rect:
                return None
            x, y, w, h = rect
            if w <= 0 or h <= 0:
                return None
            x, y = x + root['X'], y + root['Y']
            boxes.add((x-w, x+w, y-h, y+h, f.get('TypeFlag')))
    return sorted(boxes) or None


def layers(keys, rects):
    result = []
    for key in keys or []:
        if key['type'] != 'DamageCollisionKey':
            continue
        f = key['fields_raw']
        result.append(dict(start=key['start_frame'], end_exclusive=key['end_frame'],
                           group_index=key['group_index'], source_index=key['source_index'],
                           layer=damage_layer(f), collision_type=f.get('CollisionType'),
                           atemi_index=f.get('AtemiDataListIndex'), condition=f.get('Condition'),
                           immune=f.get('Immune'), type_flag=f.get('TypeFlag'),
                           boxes=project(key, rects)))
    return result


def scaled(boxes, unit):
    return {tuple(v*unit for v in b[:4]) + (b[4],) for b in boxes}


def compare(active, live, unit):
    """Compare exactly the same coordinate sets as the legacy P2 hurt audit."""
    if live is None:
        return 'unknown_live', None
    if not live:
        return 'empty_live', None
    if not active:
        return 'outside', None
    if any(k['layer'] == 'unknown' or k['condition'] != 0 or k['immune'] != 0
           or not integer(k['type_flag']) or k['type_flag'] not in (1, 3)
           or not k['boxes'] for k in active):
        return 'unknown_native', None
    hurt = {b for k in active if k['layer'] == 'hurt' for b in scaled(k['boxes'], unit)}
    ordinary = {b[:4] for b in hurt}
    special = {b for k in active if k['layer'] != 'hurt' for b in scaled(k['boxes'], unit)}
    observed = {tuple(b[:4]) for b in live}
    if not ordinary or ordinary != observed:
        return 'ordinary_mismatch', None
    if not special:
        return 'same', None
    if hurt != set(live) or any(not integer(b[4]) for b in live):
        return 'hurt_flag_mismatch', None
    if any(k['layer'] == 'special' for k in active):
        return 'unclassified_special', None
    return 'atemi_candidate', special


def verified(root, name, sha):
    if Path(name).name != name:
        raise ValueError('Invalid source filename.')
    payload = (root/'raw'/name).read_bytes()
    if digest(payload) != sha:
        raise ValueError('Source SHA differs: ' + name)
    return json.loads(payload)


def check_capture(root, capture, tasks, build):
    # Lazy import keeps damage_layer usable by the standalone geometry tools.
    if __package__:
        from .motion_index import relative_boxes
    else:
        from motion_index import relative_boxes
    raw = verified(root, capture['file'], capture['sha256'])
    for sample, expected, live in tasks:
        if not 0 <= sample['idx'] < len(raw['frames']):
            raise ValueError('Invalid motion frame index: ' + capture['file'])
        frame = raw['frames'][sample['idx']]
        actor = frame['players'][sample['side']-1]
        if (frame['build_label'] != build or frame['source_frame'] != sample['source_frame']
                or actor['character'] != sample['character_id'] or actor['action_id'] != sample['action']
                or actor['action_frame'] != sample['action_frame']
                or type(actor['facing_right']) is not bool
                or relative_boxes(actor, 'hurt') != live
                or any(not integer(b.get('type_flag')) for b in actor['boxes']['hurt'])):
            raise ValueError('Motion index and raw frame differ: ' + capture['file'])
        other = relative_boxes(actor, 'other')
        matching = {b for b in other or () if integer(b[4]) and b[4] in (1, 3)}
        sample['other_fixed'] = sorted(matching)
        sample['status'] = 'atemi_verified' if expected == matching else 'other_mismatch'


@contextmanager
def read_db(path):
    """Copy one index at a time sequentially, releasing the HDD before queries."""
    with ExitStack() as stack:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)) as source:
            source.execute('BEGIN')
            pages, = source.execute('PRAGMA page_count').fetchone()
            size, = source.execute('PRAGMA page_size').fetchone()
            target = ':memory:'
            if pages * size > MEMORY_SNAPSHOT_LIMIT:
                directory = stack.enter_context(tempfile.TemporaryDirectory(dir=path.parent, prefix='.atemi-'))
                target = Path(directory)/'snapshot.sqlite3'
            db = stack.enter_context(closing(sqlite3.connect(target)))
            source.backup(db)
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        yield db


def attach_geometry(root, geometry, actions, unit):
    """Bind the P2 audit to the actual cached hurt spans, including stale/mixed geometry."""
    selected = {(a['native_sha256'], a['action']): a for a in actions}
    for action in actions:
        action['geometry_spans'] = []
    with read_db(root/geometry['file']) as db:
        for sha, move, lo, hi, payload in db.execute('''SELECT f.sha,f.action,f.lo,f.end_exclusive,s.boxes
                FROM frames f LEFT JOIN shapes s ON s.id=f.shape
                WHERE f.role='hurt' ORDER BY f.sha,f.action,f.lo'''):
            action = selected.get((sha, move))
            if action is None:
                continue
            # Undo the defender reflection used by index_matchups, as in hurt_audit.run.
            boxes = None if payload is None else sorted({
                (-r*unit, -l*unit, b*unit, t*unit) for l, r, b, t, *_ in json.loads(payload)})
            action['geometry_spans'].append(dict(start=lo, end_exclusive=hi, boxes_fixed=boxes))


def geometry_difference(spans, frame, live):
    """Return the exact differing P2 geometry, or None for same/unknown/outside."""
    if not live:
        return None
    shapes = [s['boxes_fixed'] for s in spans if s['start'] <= frame < s['end_exclusive']]
    if len(shapes) != 1 or shapes[0] is None:
        return None
    return shapes[0] if set(shapes[0]) != {b[:4] for b in live} else None


def reported_counts(payload, build):
    result = {}
    for row in csv.DictReader(io.StringIO(payload.decode('utf-8-sig'))):
        if row['版本'] != build:
            raise ValueError('Hurt audit build mismatch.')
        count = int(row['框形差异样本'])
        key = (row['角色编号'], int(row['原生形态候选']), int(row['动作']))
        if key in result or count < 0:
            raise ValueError('Invalid or duplicate hurt audit count.')
        result[key] = (row['原生来源 SHA256'], count)
    return result


def native_actions(root, roster, report):
    """Read only current indexed keys. Re-open native originals for discrepancies."""
    covered = 0
    with read_db(root/'evidence.sqlite3') as db:
        sources = db.execute('''SELECT fighter,style,sha FROM native_current
            WHERE build=? ORDER BY fighter,style''', (roster['build'],)).fetchall()
        if not sources:
            raise ValueError('No active native sources.')
        for fighter, style, sha in sources:
            group = roster['characters'][fighter]
            name, = [name for name, value in group['sources'].items() if value == sha]
            rows = db.execute('SELECT action,keys_json FROM native_actions WHERE sha=? ORDER BY action',
                              (sha,)).fetchall()
            if len(rows) != group['style_actions'][str(style)]:
                raise ValueError('Incomplete native style.')
            rects = {n: (x, y, w, h) for n, x, y, w, h in db.execute('''SELECT rect_id,x,y,half_width,half_height
                FROM native_rects WHERE sha=? AND list_id=8''', (sha,))}
            for action, payload in rows:
                key = (fighter, style, action)
                if key not in report or report[key][0] != sha:
                    raise ValueError('Hurt audit native SHA mismatch or missing action.')
                covered += 1
                keys = json.loads(payload) or []
                if not report[key][1] and not any(k['type'] == 'DamageCollisionKey'
                                                   and damage_layer(k['fields_raw']) != 'hurt' for k in keys):
                    continue
                yield dict(character_id=int(fighter) if fighter != 'common' else None,
                           character=group['name'], fab_style_candidate=style, action=action,
                           native_file=name, native_sha256=sha, layers=layers(keys, rects),
                           reported_differences=report[key][1],
                           samples=[], capture_ids=[], counts=Counter())
    if not (covered == len(report) == roster['action_entries']):
        raise ValueError('Incomplete native audit.')


def verify_definitions(root, build, actions):
    by_sha = defaultdict(list)
    for action in actions:
        action['native_original_checked'] = False
        if action['samples'] or action['reported_differences']:
            by_sha[action['native_sha256']].append(action)
    for sha, group in by_sha.items():
        raw = verified(root, group[0]['native_file'], sha)
        fighter = verify(raw)
        rects = {r['rect_id']: (r['OffsetX'], r['OffsetY'], r['SizeX'], r['SizeY'])
                 for r in raw['rects'] if r['rect_list_id'] == 8}
        definitions = {a['action_id']: a for a in raw['actions']}
        for action in group:
            keys = definitions[action['action']]['keys']
            if (raw['build_label'] != build or raw['fab_style_id'] != action['fab_style_candidate']
                    or fighter != ('common' if action['character_id'] is None else str(action['character_id']))
                    or layers(keys, rects) != action['layers']):
                raise ValueError('Native index and original differ: ' + action['native_file'])
            action['native_original_checked'] = True


def observations(root, meta, actions):
    unit = meta['scale'] // 100
    captures, tasks = {}, defaultdict(list)
    with read_db(root/meta['file']) as db:
        for action in actions:
            cid, move = action['character_id'], action['action']
            if cid is None:
                continue
            refs = set()
            for side in (1, 2):
                rows = db.execute('''SELECT s.capture,s.idx,s.source_frame,s.action_frame,h.rects,
                    c.file,c.sha,c.build FROM samples s JOIN captures c ON c.id=s.capture
                    LEFT JOIN shapes h ON h.id=s.hurt
                    WHERE s.character=? AND s.side=? AND s.action=?
                    ORDER BY s.action_frame,s.capture,s.idx''', (cid, side, move)).fetchall()
                for cap, idx, source, frame, payload, path, sha, build in rows:
                    if build != meta['build']:
                        raise ValueError('Capture build mismatch.')
                    captures[cap] = dict(file=path, sha256=sha)
                    refs.add(cap)
                    live = tuple(map(tuple, json.loads(payload))) if payload is not None else None
                    active = [k for k in action['layers'] if k['start'] <= frame < k['end_exclusive']]
                    status, expected = compare(active, live, unit)
                    diff = geometry_difference(action['geometry_spans'], frame, live) if side == 2 else None
                    if diff is None and status in ('same', 'unknown_live', 'empty_live', 'unknown_native', 'outside'):
                        action['counts'][status] += 1
                        continue
                    row = dict(capture=cap, idx=idx, side=side, source_frame=source, character_id=cid,
                               action=move, action_frame=frame, status=status, hurt_fixed=live,
                               p2_geometry_difference=diff is not None)
                    action['samples'].append(row)
                    if expected is not None:
                        # A verified special layer can only explain this particular discrepancy
                        # if the cache contains precisely the union of hurt and special boxes.
                        merged = {b[:4] for b in live} | {b[:4] for b in expected}
                        row['geometry_is_merged'] = diff is not None and set(diff) == merged
                        tasks[cap].append((row, expected, live))
            action['capture_ids'] = sorted(refs)
    verify_definitions(root, meta['build'], actions)
    for cap, checks in tasks.items():
        check_capture(root, captures[cap], checks, meta['build'])
    for action in actions:
        action['counts'].update(row['status'] for row in action['samples'])
    return {str(k): dict(v, original_checked=k in tasks) for k, v in captures.items()}


def audit(root):
    root = Path(root).resolve()
    out = root/'derived'
    roster = json.loads((out/'roster.json').read_bytes())
    meta = json.loads((out/'motion-index.json').read_bytes())
    geometry = json.loads((out/'geometry.json').read_bytes())
    if not (meta['build'] == roster['build'] == geometry['build']) or meta['scale'] != 6553600:
        raise ValueError('Archive build or scale mismatch.')
    audit_csv = (out/'hurt-audit.csv').read_bytes()
    report = reported_counts(audit_csv, meta['build'])
    actions = list(native_actions(root, roster, report))
    attach_geometry(root, geometry, actions, meta['scale'] // 100)
    captures = observations(root, meta, actions)
    total = Counter()
    unresolved = 0
    gaps = [n for _, n in report.values() if n]
    for action in actions:
        total.update(action['counts'])
        p2 = [s for s in action['samples'] if s['p2_geometry_difference']]
        checked = sum(s['status'] == 'atemi_verified' and s['geometry_is_merged'] for s in p2)
        count = action['reported_differences']
        action['recomputed_p2_differences'] = len(p2)
        action['reported_unresolved'] = count - checked if count == len(p2) else count
        unresolved += action['reported_unresolved']
    result = dict(schema=2, build=meta['build'], motion_version=meta['version'], motion_file=meta['file'],
                  geometry_version=geometry['version'], geometry_file=geometry['file'],
                  hurt_audit_sha256=digest(audit_csv), captures=captures, actions=actions,
                  units=dict(native_boxes=100, observed_fixed=meta['scale']),
                  coordinates='actor-relative forward positive, [left,right,bottom,top,type_flag]. '
                              'Geometry spans use fixed coordinates without flags.',
                  scope='Indexed special variants and P2 hurt audit discrepancies. Same compares ordinary '
                        'geometry only. Atemi verifies geometry and flags on both layers. Provisional end exclusive. '
                        'Runtime FAB style and collision outcome unconfirmed.',
                  summary=dict(definitions=len(actions), reported_actions=len(gaps),
                               reported_differences=sum(gaps),
                               count_mismatches=sum(a['reported_differences'] != a['recomputed_p2_differences']
                                                    for a in actions),
                               reported_unresolved=unresolved, checked_captures=sum(
                                   c['original_checked'] for c in captures.values()), counts=total))
    source = Path(__file__)
    result['version'] = digest(source.read_bytes() + source.with_name('motion_index.py').read_bytes()
                               + source.with_name('audit_native_roster.py').read_bytes() + encode(result).encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--save', action='store_true', help='Atomically replace derived/atemi-audit.json')
    args = parser.parse_args()
    result = audit(args.root)
    if args.save:
        save(args.root/'derived/atemi-audit.json', encode(result).encode())
    print(encode(dict(version=result['version'], build=result['build'], **result['summary'])))


if __name__ == '__main__':
    main()
