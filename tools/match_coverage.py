"""Identify missing training contexts in captured offline matches, without rating wins."""
import argparse
from collections import Counter, defaultdict
import json
import gzip
from pathlib import Path

from . import cpu_match_audit as audit
from .archive_io import digest, encode, save
from .match_execution import TECH, delivery, hud_comparison, motion_marker

PROFILE_FILE = 'data/FootworkCoach/lesson_profiles.json'


def bound_profiles(record, raw):
    """Absent instrumentation must never be reported as an empty lesson pack."""
    receipt = record.get('capture_status') or {}
    pack = receipt.get('status', {}).get('profile_pack')
    if not pack or not receipt.get('consistent') or not receipt.get('closed'):
        return None
    if not isinstance(pack,dict):
        raise ValueError('invalid profile receipt')
    files = (record.get('capture_command') or {}).get('files') or {}
    if files.get(PROFILE_FILE) != digest(raw):
        raise ValueError('profile file differs from deployment')
    identity = record['identity']
    profiles = json.loads(raw)['profiles']
    relevant = [p for p in profiles if p['build'] == audit.BUILD
                and p['own_character'] == identity['player']['id']
                and p['style'] == audit.STYLE[identity['player']['style']]
                and p['opponent_character'] == identity['cpu']['id']]
    selected = pack.get('selected_ids') or {}
    if not isinstance(selected,dict) or not all(isinstance(v,dict) for v in selected.values()):
        raise ValueError('invalid profile inventory')
    if (pack.get('total') != len(profiles) or pack.get('matching') != len(relevant)
            or set(selected) != {p['id'] for p in relevant} or len(selected) != len(relevant)):
        raise ValueError('loaded profile inventory mismatch')
    for p in relevant:
        actual = dict(selected[p['id']])
        # REFramework omits empty resource maps in the QA snapshot.
        if p.get('resources') == {} and actual.get('resources') is None:
            actual['resources'] = {}
        if encode(actual) != encode(p) and actual != p:
            raise ValueError('loaded profile contents mismatch')
    return {p['id']:p for p in relevant}


def check_chunks(root, sources, receipt):
    expected = (receipt or {}).get('status',{}).get('profile_pack')
    for source in sources:
        path = root/source['file']
        raw = gzip.decompress(path.read_bytes()) if path.suffix=='.gz' else path.read_bytes()
        if digest(raw) != source['sha256'] or json.loads(raw).get('profile_pack') != expected:
            raise ValueError('profile inventory changed within capture')


def free(p):
    return (p.get('state_name') in ('FOOTWORK','STAND','SIT','WALK','DUCK_WALK')
            and p.get('hitstop') == p.get('hitstun') == p.get('blockstun') == 0
            and audit.number(p.get('y')) and p['y'] <= .08)


def summarize(samples, side, profiles):
    index = defaultdict(list)
    for p in (profiles or {}).values():
        if p['kind'] == 'response':
            index[p['own_start_action_id'],p['own_state'],p['opponent_action_id'],p['opponent_state']].append(p)
    states = Counter()
    origins = Counter()
    groups = {}
    events = []
    hud = Counter()
    previous = None
    for s in samples:
        me, other = s['players'][side-1], s['players'][2-side]
        key = (me['action_id'], me['state_name'], other['action_id'], other['state_name'])
        distance = abs(me['x']-other['x'])
        matches = [p for p in index.get(key, []) if p.get('opponent_style') in (None,other.get('style'))]
        if profiles is None:
            state = 'inventory_unknown'
        elif not matches:
            state = 'no_action_state_pair'
        elif not any(p['distance_min'] <= distance <= p['distance_max'] for p in matches):
            state = 'outside_distance'
        else:
            state = 'pair_and_distance_only'
        states[state] += 1
        d = s.get('decision') or {}
        pid = d.get('profile_id')
        motion = motion_marker(s,side)
        if motion is not None:
            origin = motion['status']
        elif not d:
            origin = 'no_decision'
        elif not pid:
            origin = 'no_profile_id'
        elif pid in TECH.values():
            origin = 'training_rule'
        elif pid in (profiles or {}):
            origin = 'loaded_profile'
        else:
            origin = 'unresolved'
        origins[origin] += 1
        hud[hud_comparison(s)] += 1
        if pid or s.get('point') or motion is not None:
            event=dict(round=s['round'], source=s['source'], origin=origin, profile_id=pid,
                       condition=state, delivery=delivery(s), command=d.get('command'),
                       point_reason=(s.get('point') or {}).get('reason'))
            if motion is not None:
                event['motion']=motion
            events.append(event)
        # Collapse consecutive observations to avoid treating a long idle as repeated opportunities.
        if free(me) and free(other):
            group = groups.setdefault(key, dict(pair=key, frames=0, runs=0, examples=[]))
            group['frames'] += 1
            if previous != (s['round'],s['source']-1,key):
                group['runs'] += 1
                if len(group['examples']) < 5:
                    group['examples'].append(dict(round=s['round'],source=s['source'],distance=distance,
                        phase=[me['action_frame'],other['action_frame']],command=d.get('command')))
            previous = (s['round'],s['source'],key)
        else:
            previous = None
    return dict(samples=len(samples), conditions=dict(states), selections=dict(origins), hud_fields=dict(hud),
                events=events, neutral_pairs=sorted(groups.values(),key=lambda g:(-g['runs'],-g['frames'],g['pair'])))


def run(root, profile_path):
    raw = profile_path.read_bytes()
    report = audit.run(root)
    captures = []
    for item in report['captures']:
        row = dict(id=item['id'],sources=item['sources'],identity=item['identity'])
        captures.append(row)
        if not item['complete_match']:
            row['excluded'] = 'incomplete'
            continue
        paths = [root/c['file'] for r in item['sources'] for c in (r,*r['duplicate_copies'])]
        _, identity, command, data, sources, missing, _ = audit.load_capture(root,paths)
        if missing or sources != item['sources'] or command != item['capture_command'] or identity != item['identity']:
            raise ValueError('capture changed during comparison')
        receipt = item.get('capture_status')
        if receipt:
            if digest((root/receipt['file']).read_bytes()) != receipt['sha256']:
                raise ValueError('receipt changed')
            row['receipt'] = dict(file=receipt['file'],sha256=receipt['sha256'])
        try:
            profiles = bound_profiles(item,raw)
            if profiles is not None:
                check_chunks(root,sources,receipt)
        except ValueError as err:
            row['inventory_error'] = str(err)
            profiles = None
        row['loaded_matchup_profiles'] = None if profiles is None else len(profiles)
        row.update(summarize(data['samples'],identity['side'],profiles))
    return dict(build=audit.BUILD, profile_sha256=digest(raw), captures=captures, rejected=report['rejected'],
                scope='Action/state and distance are necessary, not sufficient. Runs count consecutive neutral '
                      'observations, not attempts. HUD fields describe the display buffer, not rendered pixels. '
                      'Selection counts include continuation frames. Recorded motion candidates are a distinct '
                      'label with matching decision and display fields, not verified profiles. '
                      'Use match_execution for action starts.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('profiles',type=Path)
    args=parser.parse_args()
    result=run(args.directory.resolve(),args.profiles)
    save(args.directory/'match-coverage.json',encode(result).encode())
    for row in result['captures']:
        print(row['id'],row.get('loaded_matchup_profiles'),row.get('conditions'),row.get('selections'))
