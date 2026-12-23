"""Build candidate ground normal cancels, never replay SFStats input masks."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from . import shared_combos as shared
from .audit_shared_combos import audit as audit_reports, export_tables
from .archive_io import save
from .compile_ranked_normals import NORMALS, measured_mask, read_normals
from .compile_ranked_tradeoffs import iter_tracks, losses
from .ranked_decisions import SideTrack

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = NORMALS.with_name('match_chain_data.lua')


def name(s):
    return re.sub('[^a-z0-9]', '', s.lower())


def binding(action, style, drive, sa):
    """Only simple ground motions; exclude holds, targets, stocks and assist binds."""
    notation = (action.get('classic') or '').replace('+', '').replace(' ', '')
    if sa:
        if not re.fullmatch(r'(236236|214214)([LMH]?[PK])', notation) or drive:
            return
    elif not re.fullmatch(r'(236|214|623|421)([LMH][PK]|PP|KK)', notation):
        return
    if (notation.endswith(('PP','KK'))) != bool(drive):
        return
    if style == 'classic':
        return notation, 0
    command = (action.get('modern') or '').replace(' ', '')
    if not re.fullmatch(r'([246]\+)?SP(\+强)?', command) or ('强' in command) != bool(sa):
        return
    return command, (288 if sa else 32) + {'2':2, '4':8, '6':4}.get(command[0], 0)


def base_cap(moves, notation, sa):
    caps = []
    for m in moves:
        if m.get('numCmd') != notation or m.get('moveType') != ('super' if sa else 'special'):
            continue
        damage = re.fullmatch(r'(\d+)(?:\s*\([^()]+\))?', str(m.get('dmg')))
        if not damage:
            return
        caps.append(int(damage[1]))
    return min(caps, default=None)


def modern_motion(moves, notation):
    """Only a manual motion explicitly listed for this exact strength."""
    match = re.fullmatch(r'(236|214|623)([LMH])[PK]', notation)
    if not match:
        return
    direction, button = match.groups()
    motion = {'236':'qcf', '214':'qcb', '623':'f,d,df'}[direction]
    label = motion+'+'+button
    eligible = [m for m in moves if m.get('moveType')=='special'
                and label in (m.get('ezCmd') or '').split(' / ')]
    if len(eligible)==1 and eligible[0].get('numCmd')==notation:
        return direction+button, {'L':16,'M':128,'H':256}[button]


def pairs(obs, actors, catalog, frame_data, tables):
    tl = obs['timeline']['source']
    rounds = tl['rounds']
    if tl['fps'] != 60 or tl['truncated']:
        raise ValueError('incomplete ranked timeline')
    players = {p['player']: SideTrack(p, rounds[0]['startFrame'], rounds[-1]['endFrame'])
               for p in tl['players']}
    for combo in obs['combos']['source'] or []:
        side = combo['player']
        if side not in actors:
            continue
        char, style = actors[side]
        cid = obs['actions']['source']['characters'][str(side)]
        entry = catalog.get(str(cid))
        if not entry or name(char) != name(entry['name']) or cid not in tables[0]:
            continue
        ticks = [(combo[k]-tl['frameOffsetSeconds'])*60 for k in ('startSeconds','endSeconds')]
        a, b = map(round, ticks)
        segment = rounds[combo['round']]
        if not segment['startFrame'] < a < b <= segment['endFrame'] or any(abs(t-round(t))>.061 for t in ticks):
            continue
        me, other = players[side], players[3-side]
        start, first, duration = me.latest('actions', a)
        second = start + duration
        if not a < second < b or second-a > 24 or start < segment['startFrame']:
            continue
        if any(lo <= a <= hi for p in (me,other) for lo,hi,*_ in p.rows['airborne']):
            continue
        actions = entry['actions']
        label = (actions.get(str(first),{}).get('classic') or '').replace('+','').replace(' ','')
        if len(label)==2:
            label = '5'+label
        mask = measured_mask(tables, cid, style, label, first)
        moves = frame_data[name(char)]['moves']['normal'].values()
        starter = next((m for m in moves if m.get('moveType')=='normal' and m.get('numCmd')==label),None)
        if not mask or not starter or not isinstance(starter.get('dmg'),int):
            continue
        if not isinstance(starter.get('startup'),int) or a-start+1 != starter['startup']:
            continue
        # Count only damage inside the first follow-up action. Later hits in
        # a longer combo, or a round-ending HP clamp, cannot price this route.
        _, follow, length = me.latest('actions', second)
        end = min(b, second+length-1)
        if other.latest('hp',a)[0]!=a or other.latest('hp',b)[1]<=0 or losses(me,'hp',a,end):
            continue
        damage = losses(other,'hp',a,b)
        tail = losses(other,'hp',second,end)
        if not tail or min(damage)<=0 or sum(damage)!=combo['damage'] or len(losses(other,'hp',a,second-1))!=1:
            continue
        drive = sum(max(0,v) for v in losses(me,'drive',a,end))
        sa = sum(max(0,v) for v in losses(me,'super',a,end))
        if 19900 <= drive <= 20000:
            drive = 20000
        if drive not in (0,20000) or sa not in (0,10000,20000,30000):
            continue
        if ('su' if sa else 'sp') not in starter.get('xx',[]):
            continue
        result = binding(actions.get(str(follow),{}),style,drive,sa)
        if not result:
            continue
        command, follow_mask = result
        # No source coordinate conversion. Test actual local rectangles at dispatch.
        notation = actions[str(follow)]['classic'].replace('+','').replace(' ','')
        if sum((a.get('classic') or '').replace('+','').replace(' ','')==notation
               for a in actions.values())!=1:
            continue
        cap = base_cap(moves,notation,sa)
        if not cap or sum(tail)>cap:
            continue
        estimate = min(starter['dmg'],damage[0]),sum(tail)
        yield (cid,style,mask,first,command,follow_mask,drive,sa,False,follow), estimate
        # Same physical normal and manual special, no cross-style frequency.
        if style=='classic' and not drive and not sa:
            modern = measured_mask(tables,cid,'modern',label,first)
            manual = modern_motion(moves,command)
            if modern and manual:
                yield (cid,'modern',modern,first,*manual,0,0,True,follow), estimate


def compile_snapshot(root, report=None, tables_dir=None, *, census=None):
    audit = (root/'decision-audit.json').read_bytes()
    catalog = json.loads((ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_bytes())['commands']['characters']
    fat = json.loads((ROOT/'data/vendor/FAT/SF6FrameData.json').read_bytes())
    frames = {name(c):data for c,data in fat.items()}
    tables = read_normals(NORMALS)
    by_key = defaultdict(list)
    refs = shared.guides(catalog,json.loads(shared.SOURCES.read_bytes()))
    quota = Counter()
    for obs,actors in iter_tracks(root,audit):
        quota.update(shared.sequences(obs,actors,catalog))
        for key,estimate in pairs(obs,actors,catalog,frames,tables):
            by_key[key].append(estimate)
    if not by_key:
        raise ValueError('no matched cancels')
    # Both ranked sides can corroborate move identity. Their counts never
    # enter the quota-limited execution samples or damage estimates.
    if census is None:
        census = audit_reports(root,4)
    counts = Counter({(cid,tuple(ids),style):n for cid,ids,style,n in census['counts']})
    if sum(counts.values())!=census['stats']['checked'] or quota-counts:
        raise ValueError('full report census does not cover the ranked sample')
    raw_targets = shared.TARGETS.read_bytes()
    targets = json.loads(raw_targets)
    found = shared.classify(counts,refs,catalog,{(r['cid'],r['classic']):r for r in targets['pairs']})
    for (cid,ids),row in found.items():
        row['quota_classic'] = quota[cid,ids,'classic']
        row['quota_modern'] = quota[cid,ids,'modern']
    if report is not None:
        result = dict(audit=sha256(audit).hexdigest(),sources=sha256(shared.SOURCES.read_bytes()).hexdigest(),
                      official_frames=targets['frames_sha256'],official_pairs=sha256(raw_targets).hexdigest(),
                      checked=sum(counts.values()),quota_checked=sum(quota.values()),
                      snapshot=census['snapshot'],stats=census['stats'],routes=list(found.values()))
        save(report,(json.dumps(result,ensure_ascii=False,indent=2)+chr(10)).encode())
    lines = ['-- Generated by tools/compile_ranked_chains.py. Candidate damage only.',
             '-- Audit SHA256: '+sha256(audit).hexdigest(),
             '-- Normal table SHA256: '+sha256(NORMALS.read_bytes()).hexdigest(), 'return {']
    # Keep non-executable evidence separate from the array consumed by ipairs.
    lines.append('    -- Same actions only. No implied damage, timing or input transfer.')
    lines.append('    shared_routes={')
    for (cid, ids), row in found.items():
        if row['shared']:
            key = ':'.join(map(str, (cid,*ids)))
            lines.append(f"        ['{key}']=true,")
    lines.append('    },')
    candidates = []
    for key, values in sorted(by_key.items()):
        cid,style,mask,first,command,follow_mask,drive,sa,transfer,follow = key
        evidence = shared.tag(found,cid,first,follow)
        candidates.append((cid,style,first,follow,command,0 if transfer else len(values),evidence))
        flag = f", {evidence}=true" if evidence else ""
        base,tail = map(min,zip(*values))
        lines.append(f"    {{character={cid},style='{style}',mask={mask},action={first},follow='{command}',"
                     f"follow_mask={follow_mask},drive={drive},sa={sa},first_damage={base},damage={base+tail},samples={0 if transfer else len(values)}{flag}}},")
    if tables_dir:
        export_tables(tables_dir,catalog,counts,found,candidates)
    return '\n'.join([*lines,'}',''])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--out',type=Path,default=OUTPUT)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--tables-dir',type=Path)
    args=parser.parse_args()
    save(args.out,compile_snapshot(args.root,args.report,args.tables_dir).encode())
