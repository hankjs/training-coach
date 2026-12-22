"""Check complete per-style FAB exports against the locally available roster."""
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(row):
    if not (row['schema'] == 'footwork.move_geometry.v1' and row['exporter_version'] >= 2
            and row['mode'] == 2 and row['complete'] is True and not row['errors']
            and row['native_capture_observed'] is True and row['evidence_level'] == 'reference'
            and row['counter_verified'] is False and row['runtime_verified'] is False):
        raise ValueError('invalid capture')
    side = row['side']
    if side not in (1,2) or row['resource_index'] != (6 if row['common'] else side-1):
        raise ValueError('wrong resource')
    if (row['first'],row['last']) != (0,1000000):
        raise ValueError('partial action selection')
    styles = row['style_ids']
    if len(set(styles)) != row['style_count'] or len(styles) != len(set(styles)) or row['fab_style_id'] not in styles:
        raise ValueError('invalid style inventory')
    actions = row['actions'] or []
    if len({a['action_id'] for a in actions}) != len(actions) or len(actions) != row['selected_count'] or len(actions) != row['action_count']:
        raise ValueError('action inventory mismatch')
    rects = row['rects'] or []
    if len({(r['rect_list_id'],r['rect_id']) for r in rects}) != len(rects) or len(rects) != row['rect_count']:
        raise ValueError('rect inventory mismatch')
    for r in rects:
        if not (0 <= r['rect_list_id'] < row['rect_list_count'] and
                all(type(r[k]) in (int,float) for k in ('OffsetX','OffsetY','SizeX','SizeY'))):
            raise ValueError('invalid rectangle')
    if any(name.endswith('CollisionKey') for name in row['unread_keys'] or {}):
        raise ValueError('omitted collision keys')
    for a in actions:
        if 'MainFrame' not in a['action_frame']:
            raise ValueError('missing action timing')
        for key in a['keys'] or []:
            if not all(type(key[field]) in (int,float) for field in ('start_frame','end_frame')):
                raise ValueError('missing key timing')
    return 'common' if row['common'] else str(row['players'][side-1]['character'])


def summarize(paths, build, roster):
    errors, groups, result = {}, defaultdict(dict), {}
    for path in sorted(paths):
        try:
            payload = path.read_bytes()
            row = json.loads(payload)
            if row['build_label'] != build:
                continue
            cid = verify(row)
            key = (cid, row['battle_instance'], row['side'], tuple(row['style_ids']))
            rects = sorted(tuple(r[k] for k in ('rect_list_id','rect_id','OffsetX','OffsetY','SizeX','SizeY'))
                           for r in row['rects'] or [])
            groups[key][row['fab_style_id']] = dict(actions=row['action_count'], rects=rects,
                name=path.name, sha256=hashlib.sha256(payload).hexdigest(), time=row['sample_time'])
        except (TypeError, KeyError, IndexError, ValueError) as exc:
            errors[path.name] = str(exc)
    for (cid, instance, side, styles), records in groups.items():
        if set(records) != set(styles):
            continue
        primary = records[styles[0]]['rects']
        if not primary or not any(r['actions'] for r in records.values()) or any(r['rects'] != primary for r in records.values()):
            errors[records[styles[0]]['name']] = 'missing actions or inconsistent rectangles'
            continue
        newest = max(r['time'] for r in records.values())
        if cid in result and result[cid]['time'] > newest:
            continue
        result[cid] = dict(name=roster.get(cid,cid), time=newest, rects=len(primary),
                           style_actions={style:records[style]['actions'] for style in styles},
                           sources={r['name']:r['sha256'] for r in records.values()})
    missing = [name for cid,name in roster.items() if cid not in result]
    return dict(build=build, coverage='native identities and raw records only', characters=result,
                common='common' in result, missing=missing, errors=errors,
                action_entries=sum(sum(c['style_actions'].values()) for c in result.values()),
                rectangles=sum(c['rects'] for c in result.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--build',required=True)
    parser.add_argument('--exclude',nargs='*',default=[])
    args = parser.parse_args()
    data = json.loads((ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_text())['curriculum']
    roster = {str(c['character_id']):key for key,c in data['characters'].items() if key not in args.exclude}
    report = summarize(args.directory.glob('*-r*-s*.json'),args.build,roster)
    report['excluded'] = args.exclude
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(int(bool(report['errors'] or report['missing'] or not report['common'])))
