"""Combine official move data with measured movement and geometry. No timing fallback."""
import argparse
from collections import Counter
from contextlib import closing
import csv
import io
import json
from pathlib import Path
import sqlite3

from .archive_io import save
from .official_frames import _safe_cell
from .official_normal_check import COMMANDS, FIELDS, NEUTRAL, _index, match, observe, require


def summarize(t, frames, pages, by_page, db, official):
    slot=t['slot']
    route=json.loads(t['metadata'])['trial'].get('route')
    label=route or COMMANDS.get(t['style'],{}).get(t['mask'])
    page=pages.get((t['character'],t['style']))
    require(page is not None,'missing official page')
    require(len(frames)==2*t['frames'] and len(frames)>2,'missing frame pair')
    actor=frames[slot-1::2]
    foe=frames[2-slot::2]
    zero=-actor[0]['tick']
    require(0<zero<len(actor) and actor[zero]['tick']==0,'invalid time origin')
    for side in (actor,foe):
        require(all(f['slot']==side[0]['slot'] and f['source']==side[0]['source']+i
                    and f['tick']==i-zero for i,f in enumerate(side)), 'discontinuous frames')
    require(actor[0]['source']==foe[0]['source'] and
            all((p['character'],p['style'])==(t['character'],t['style']) for p in actor)
            and all((p['character'],p['style'])==(t['opponent'],t['opponent_style']) for p in foe),
            'training identity changed')
    before=actor[zero-1]
    ref=match(page,by_page[page['source_sha256']],None if route else label,
              neutral=before['state'] in NEUTRAL and before['y']==0)
    if label and not route:
        try:
            observe(db,t,label)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            ref=dict(status='invalid_observation',error=str(exc))
    row=ref.get('official',{})
    # Only exact, unambiguous grounded normals are associated automatically.
    # The exporter keeps trace-local timings separately for input integrity.
    raw=row.get('raw',{})
    result={'原件SHA':t['sha'],'构建':t['build'],'角色':page['character'],'ID':t['character'],
            '操作':t['style'],'槽位':slot,'对手ID':t['opponent'],'对手操作':t['opponent_style'],'输入':label,
            '官网对应':'扩展输入待认招' if route else ref['status'],'官网招式':row.get('name'),
            '核验异常':ref.get('error'),'官网版本核验':official.get('version_status','unverified'),
            '官网构建':official.get('game_build'),'官网页SHA':page['source_sha256'],'官网行':row.get('row')}
    result.update({'官网'+name:raw.get(k) for k,name in zip(FIELDS,('启动','有效','收招','命中帧差','防御帧差'))})
    x0=actor[0]['x']
    direction=1 if actor[0]['facing_right'] else -1
    dx=[direction*(p['x']-x0) for p in actor]
    distances=[abs(p['x']-q['x']) for p,q in zip(actor,foe)]
    steps=[b-a for a,b in zip(dx,dx[1:])]
    front=[]
    boxes={'hurt':[],'strike':[],'exposed':[]}
    objects=[]
    actions=[]
    for p in actor:
        if not actions or actions[-1]!=p['action_id']:
            actions.append(p['action_id'])
        obj=json.loads(p['objects'] or 'null')
        if isinstance(obj,dict) and obj.get('known') and type(obj.get('count')) is int:
            objects.append(obj['count'])
        body=json.loads(p['boxes'])
        for kind in ('hurt','strike'):
            for r in body[kind] or ():
                edge=r['right'] if direction==1 else r['left']
                boxes[kind].append((direction*(edge-x0),r['bottom'],r['top']))
                if kind=='strike':
                    front.append(r['right']-p['x'] if p['facing_right'] else p['x']-r['left'])
                elif body['strike']:
                    boxes['exposed'].append(boxes['hurt'][-1])
    result.update(起始间距=distances[0],最近间距=min(distances),末帧间距=distances[-1],
                  沿初始朝向每帧位移最小=min(steps),沿初始朝向每帧位移最大=max(steps),
                  向前最大位移=max(dx),向后最大位移=-min(dx),最高位置=max(p['y'] for p in actor),
                  出招时高度=actor[zero]['y'],出招动作号=actor[zero]['action_id'],动作号序列=' > '.join(map(str,actions)),
                  空中输入已离地=(actor[zero]['y']>0 if route and route.startswith('j') else None),
                  朝向改变=any(p['facing_right']!=actor[0]['facing_right'] for p in actor),
                  双方换位=any((p['x']-q['x'])*(actor[0]['x']-foe[0]['x'])<0 for p,q in zip(actor,foe)),
                  攻击框相对自身最前点=max(front,default=None),场上物件数峰值=max(objects,default=None),
                  后段观察到中立=t['first_neutral'] is not None)
    for k,description in [('native_speed_x','原生横速原值'),('native_speed_y','原生纵速原值')]:
        speeds=[p[k] for p in actor if p[k] is not None]
        result[description+'最小']=min(speeds,default=None)
        result[description+'最大']=max(speeds,default=None)
    for kind,name in [('hurt','整段受击框'),('exposed','攻击框出现时受击框'),('strike','攻击框')]:
        result[name+'相对起点最前沿']=max((r[0] for r in boxes[kind]),default=None)
        result[name+'最低']=min((r[1] for r in boxes[kind]),default=None)
        result[name+'最高']=max((r[2] for r in boxes[kind]),default=None)
    return result


def export(official,databases,out,*,build=None,verified=None):
    pages,by_page=_index(official)
    seen=set()
    counts=Counter()
    buf=io.StringIO()
    writer=csv.writer(buf)
    for path in databases:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.row_factory=sqlite3.Row
            db.execute('BEGIN')
            for t in db.execute('SELECT * FROM trials ORDER BY character,style,mask,sha'):
                require(not build or t['build']==build,'unexpected trial build')
                require(verified is None or t['sha'] in verified,'trial without verified receipt')
                if t['sha'] in seen:
                    continue
                frames=db.execute('SELECT * FROM frames WHERE sha=? ORDER BY tick,slot',(t['sha'],)).fetchall()
                row=summarize(t,frames,pages,by_page,db,official)
                if not seen:
                    writer.writerow(row)
                writer.writerow(map(_safe_cell,row.values()))
                counts[row['官网对应']]+=1
                seen.add(t['sha'])
    require(seen,'no archived trials')
    require(verified is None or seen==verified,'verified captures missing from SQLite, finish export first')
    save(out,buf.getvalue().encode('utf-8-sig'))
    return counts


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('official',type=Path)
    p.add_argument('databases',type=Path,nargs='+')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--build')
    p.add_argument('--coverage',type=Path)
    a=p.parse_args()
    sources=[a.official,*a.databases]
    verified=None
    if a.coverage:
        sources.append(a.coverage)
        check=json.loads(a.coverage.read_bytes())
        require(a.build and check['build']==a.build and check['receipts_checked'],'coverage build mismatch')
        verified=set(check['verified_sha256'])
    require(all(a.out.resolve()!=path.resolve() and (not a.out.exists() or not a.out.samefile(path))
                for path in sources),'output aliases a source')
    print(export(json.loads(a.official.read_bytes()),a.databases,a.out,build=a.build,verified=verified))


if __name__=='__main__':
    main()
