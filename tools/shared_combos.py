"""Join reviewed Modern guide moves and audited, complete SFStats action sequences."""
import argparse
import csv
from hashlib import sha256
import io
import json
import re
from collections import defaultdict
from pathlib import Path

from .archive_io import save
from .compile_ranked_tradeoffs import losses
from .ranked_decisions import SideTrack

SOURCES = Path(__file__).resolve().parents[1]/'data/research/modern_combo_sources.json'
TARGETS = SOURCES.with_name('official_target_pairs.json')


def compact(text):
    return (text or '').replace(' ', '').replace('+', '')


def guides(catalog, sources):
    by_name = {c['name']: (int(cid), c['actions']) for cid,c in catalog.items()}
    result = {}
    for row in sources:
        cid, actions = by_name[row['character']]
        ids = tuple(row['ids'])
        classic, modern = row['classic'].split(), row['modern'].split()
        if not (len(ids)==len(classic)==len(modern)>=2 and row['scope'] in ('full','segment')
                and row['url'].startswith('https://') and (cid,ids) not in result):
            raise ValueError('invalid combo reference')
        for i,c,m in zip(ids,classic,modern):
            move = actions[str(i)]
            if compact(move['classic'])!=c or m not in (compact(move['motion']),compact(move['modern'])):
                raise ValueError(f"stale move mapping: {cid}/{i}")
        result[cid,ids] = row
    return result


def sequences(obs, actors, catalog):
    tl = obs['timeline']['source']
    rounds = tl['rounds']
    if tl['fps']!=60 or tl['truncated']:
        raise ValueError('incomplete ranked timeline')
    players = {p['player']:SideTrack(p,rounds[0]['startFrame'],rounds[-1]['endFrame']) for p in tl['players']}
    for combo in obs['combos']['source'] or []:
        side = combo['player']
        ids = tuple(m['actionId'] for m in combo['moves'])
        if side not in actors or len(ids)<2:
            continue
        cid = obs['actions']['source']['characters'][str(side)]
        char,style = actors[side]
        entry = catalog.get(str(cid))
        if not entry or entry['name'].lower()!=char.lower():
            continue
        ticks = [(combo[k]-tl['frameOffsetSeconds'])*60 for k in ('startSeconds','endSeconds')]
        a,b = map(round,ticks)
        segment = rounds[combo['round']]
        if not segment['startFrame']<a<b<=segment['endFrame'] or any(abs(t-round(t))>.061 for t in ticks):
            continue
        me,other = players[side],players[3-side]
        # The provider can end the clip well after the last damage tick.
        # Retain repeated actions and require a loss in each interval.
        last_hit = other.latest('hp',b)[0]
        seen = []
        frame = a
        while frame<=last_hit:
            start,action,duration = me.latest('actions',frame)
            if not losses(other,'hp',frame,min(last_hit,start+duration-1)):
                break
            seen.append(action)
            frame = start+duration
        if frame<=last_hit or ids!=tuple(seen) or losses(me,'hp',a,b):
            continue
        damage = losses(other,'hp',a,b)
        if (not damage or min(damage)<=0 or sum(damage)!=combo['damage']
                or other.latest('hp',a)[0]!=a):
            continue
        yield cid,ids,style


def official_pairs(rows):
    # Only explicit, unconditioned ground target inputs, never assembled links.
    by_move = defaultdict(lambda: defaultdict(list))
    for row in rows:
        cmd = compact(row['输入指令'])
        if (row['分类']!='特殊技' or row['指令附带条件'] or '>' not in cmd
                or row['输入解析']!='已提取' or not row['招式名']):
            continue
        by_move[int(row['角色编号']),row['招式名']][row['操作方式']].append((cmd,row['官方页面']))
    pairs = defaultdict(list)
    for (cid,name),sides in sorted(by_move.items()):
        if len(sides['经典'])!=1 or len(sides['现代'])!=1:
            continue
        (c,url),(m,source) = sides['经典'][0],sides['现代'][0]
        if (source!=url or c.count('>')!=m.count('>') or not re.fullmatch(r'[1-9]?[LMH][PK](?:>[1-9]?[LMH][PK])+',c)
                or not all(re.fullmatch(r'(?:AUTO)?[1-9]?[LMH]',button) for button in m.split('>'))):
            continue
        pairs[cid,c].append(dict(cid=cid,classic=c,modern=m,name=name,url=url))
    return [v[0] for v in pairs.values() if len(v)==1]


def target(actions,ids,labels,cid,targets):
    row = targets.get((cid,''.join(labels)))
    if not row or not all(l.startswith('>') for l in labels[1:]):
        return
    buttons = row['modern'].translate(str.maketrans('LMH','弱中强')).split('>')
    if len(buttons)!=len(ids):
        return
    for j,(i,button) in enumerate(zip(ids,buttons)):
        move = actions[str(i)]
        if ('>' if j else '')+button not in (compact(move.get('motion')),compact(move.get('modern'))):
            return
    return row


def classify(counts, refs, catalog, targets):
    """An identical transition in a longer route only supports a segment."""
    found = {}
    for cid,ids in sorted({(i,seq) for i,seq,_ in counts}):
        if str(cid) not in catalog:
            continue
        classic = counts[cid,ids,'classic']
        modern = counts[cid,ids,'modern']
        actions = catalog[str(cid)]['actions']
        labels = [compact(actions.get(str(i),{}).get('classic')) for i in ids]
        if not all(labels):
            continue
        ref = refs.get((cid,ids))
        official = target(actions,ids,labels,cid,targets)
        # A branch (e.g. the final two hits of a target combo) cannot
        # stand alone even when both styles landed the same suffix.
        # Official paired commands can confirm a Modern-only observation.
        # A Modern guide alone cannot supply missing Classic evidence.
        if official or (classic and (modern or ref)):
            found[cid,ids] = dict(character=catalog[str(cid)]['name'],ids=ids,classic=' '.join(labels),
                classic_count=classic,modern_count=modern,
                shared=not labels[0].startswith('>') and bool(official or (classic and modern) or (ref and ref['scope']=='full')),
                guide=ref,official=official)
    return found


def tag(found,cid,first,follow):
    pair = (first,follow)
    exact = found.get((cid,pair))
    if exact and exact['shared']:
        return 'shared'
    if any(c==cid and ids[:2]==pair for c,ids in found):
        return 'shared_segment'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Refresh paired, named Capcom target commands')
    parser.add_argument('frames',type=Path)
    parser.add_argument('--out',type=Path,default=TARGETS)
    args=parser.parse_args()
    raw=args.frames.read_bytes()
    rows=official_pairs(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    if not rows:
        raise ValueError('no matched target commands')
    payload=dict(frames_sha256=sha256(raw).hexdigest(),pairs=rows)
    save(args.out,(json.dumps(payload,ensure_ascii=False,indent=2)+'\n').encode())
