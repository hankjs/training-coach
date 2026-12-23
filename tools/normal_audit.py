"""Verify normal inputs against observed actions and report missing collision data."""
import argparse
import csv
import io
from itertools import groupby
import json
import sqlite3
from collections import Counter,defaultdict
from pathlib import Path
if __package__:
    from .motion_index import normal_blocks,require
    from .evidence_store import save,encode
else:
    from motion_index import normal_blocks,require
    from evidence_store import save,encode


def inspect(rows,command,commands):
    pressed=next((i for i,p in enumerate(rows) if p['input_relative']>=16),None)
    require(pressed is not None,'no button')
    active=rows[pressed:]
    action=active[0]['action']
    event=commands.get(str(action),{}).get('classic')
    # The action id can persist for dozens of idle FOOTWORK frames.
    # Count only the initial uninterrupted attack state.
    observed=[]
    for p in active:
        if p['state']!='ATCK':
            break
        observed.append(p)
    strikes=[p['step_frame']-pressed for p in observed if p['strike_local'] not in (None,'[]')]
    if any(p['contact'] for p in rows):
        status='发生接触'
    elif not observed or (event and event!=command) or active[0]['action_frame']!=0:
        status='起手待核对'
    elif any(p['hurt'] is None or p['strike'] is None for p in observed):
        status='缺框数据'
    elif not strikes:
        status='未读到攻击框'
    elif len(observed)==len(active) or active[-1]['state'] not in ('STAND','FOOTWORK','SIT'):
        status='结束待核对'
    elif any(a['action']==b['action'] and a['action_frame']+1!=b['action_frame'] for a,b in zip(observed,observed[1:])):
        status='动作帧不连续'
    elif not event:
        status='缺指令参考'
    else:
        status='已观测'
    return [action,event,len(observed),len({p['hurt'] for p in observed}),len({p['strike'] for p in observed}),
            '/'.join(map(str,strikes)),
            '/'.join(f"{k}({min(g)}-{max(g)})" for k,group in groupby(observed,key=lambda p:p['action'])
                     for g in [[int(p['action_frame']) for p in group]]),status]


def run(root):
    out=root/'derived'
    roster=json.loads((out/'roster.json').read_bytes())
    meta=json.loads((out/'motion-index.json').read_bytes())
    require(meta['build']==roster['build'],'wrong archive')
    references=Path(__file__).resolve().parents[1]/'reframework/data/FootworkCoach/command_candidates.json'
    cmd=json.loads(references.read_bytes())['characters']
    db=sqlite3.connect((root/meta['file']).as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    records=defaultdict(list)
    for row in db.execute("""SELECT o.*, (o.loss>0 OR o.hitstop>0 OR o.blockstun>0 OR o.hitstun>0
            OR a.loss>0 OR a.hitstop>0 OR a.blockstun>0 OR a.hitstun>0) contact
        FROM observed o JOIN samples a ON o.capture=a.capture AND a.idx=o.idx AND a.side=1
        WHERE o.side=2 AND o.kind='normals' ORDER BY o.capture,o.idx"""):
        records[str(row['character']),row['movement'],row['sha']].append(row)
    db.close()
    groups=defaultdict(list)
    repeat=defaultdict(set)
    for (cid,name,sha),items in records.items():
        if name in ('拉开距离','起点','结束','待机'):
            continue
        report=inspect(items,name,cmd[cid]['actions'])
        groups[cid,name].append([sha,*report])
        if report[-1]=='缺指令参考':
            trace=tuple((p['action'],p['action_frame'],p['strike'],p['hurt'],p['input_relative'])
                        for p in items if p['state']=='ATCK')
            repeat[cid,name].add((items[0]['wait'],trace))
    for key,tracks in repeat.items():
        if len(tracks)>=2 and len({t for _,t in tracks})==1:
            for row in groups[key]:
                if row[-1]=='缺指令参考':
                    row[-1]='实测一致，缺指令参考'
    result=io.StringIO()
    w=csv.writer(result)
    w.writerow(['版本','对手','编号','预定指令','SHA256','起手动作','指令参考','动作实测帧数','受击框形状数（含空）',
                '攻击框形状数（含空）','观测攻击帧（按键帧为 0）','连续攻击动作（各自帧号）','状态'])
    stats=Counter()
    for cid,c in roster['characters'].items():
        if cid=='common':
            continue
        for pose in ('stand','crouch','jump'):
            for name,_ in normal_blocks(pose)[1:]:
                values=groups[cid,name] or [['']*8+['待采集']]
                for row in values:
                    w.writerow([meta['build'],c['name'],cid,name,*row])
                stats['已观测' if any(r[-1]=='已观测' for r in values) else values[0][-1]]+=1
    save(out/'normal-audit.csv',result.getvalue().encode('utf-8-sig'))
    save(out/'normal-audit.json',encode(dict(build=meta['build'],counts=stats,
         scope='P2 classic standing, crouching and neutral jump inputs. Observations are not matchup proof.')).encode())
    print(stats)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
