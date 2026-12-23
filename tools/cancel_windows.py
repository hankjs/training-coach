"""Index local delayed input probes. A super start alone cannot prove a combo."""
import argparse
import csv
import io
import hashlib
import json
from collections import defaultdict
from pathlib import Path

if __package__:
    from .evidence_store import save, encode
else:
    from evidence_store import save, encode


def analyze(raw):
    data = json.loads(raw)
    trial, frames = data['trial'], data['frames']
    start = data['summary']['start'] - 1
    press = trial['super_frame']
    if start < 1 or len(frames)-start < max(60, press+10):
        raise ValueError('incomplete capture')
    base = frames[start-1]
    a,b = base['players']
    if (a['character'],a['style'],a['facing_right'],b['character'],b['style'],b['facing_right']) != (
            32,'modern',True,10,'classic',False) or a['super'] != 30000 or a['y'] or b['y']:
        raise ValueError('unexpected matchup or resources')
    if trial['mask'] != 256 or trial['super_mask'] != 288 or press < 4:
        raise ValueError('unsupported input')
    damage, super_damage, guard = [], [], []
    change = spent = None
    previous = b['hp']
    for i,row in enumerate(frames[start-1:]):
        ctx=row['context']
        if (ctx.get('mode') != 2 or ctx.get('training_verified') is not True or
                ctx.get('network_battle') is not False or ctx.get('allowed') is not True or
                row['paused'] or row['source_frame'] != base['source_frame']+i or
                any(row[k]!=base[k] for k in ('build_label','battle_instance','segment_key','matchup_key'))):
            raise ValueError('invalid timeline or context')
        me,enemy=row['players']
        expected = 256 if i in (1,2) else 288 if i in (press,press+1) else 0
        if me['input_absolute'] != expected:
            raise ValueError('input mismatch')
        if not i:
            continue
        if i == 1 and me['action_id'] != 618:
            raise ValueError('unexpected starter')
        if change is None and (me['action_id'] != 618 or me['state_name']=='FOOTWORK'):
            change = [i,me['action_id'],me['state_name']]
        if spent is None and me['super'] == 20000:
            spent = i
        if enemy['blockstun'] > 0 and not guard:
            guard.append(i)
        if previous > enemy['hp']:
            (super_damage if spent else damage).append([i,previous-enemy['hp'],enemy['action_id']])
        previous=enemy['hp']
    direct = bool(change and change[1:] == [1201,'SUPER'] and spent == change[0] and spent >= press)
    if not change:
        raise ValueError('starter still active')
    return dict(build=base['build_label'],matchup=base['matchup_key'],pose=b['action_id'],own=a['action_id'],
                distance=b['x']-a['x'],press=press,observed_frames=len(frames)-start,
                direct=direct,transition=change,meter_spent_frame=spent,damage=damage,
                super_damage=super_damage,first_guard=guard,sha256=hashlib.sha256(raw).hexdigest(),
                identity=[base[k] for k in ('battle_instance','segment_key','source_frame','frame')],wait=trial['wait'])


def group(rows):
    fields=('build','matchup','pose','own','distance','press','observed_frames')
    groups=defaultdict(dict)
    for row in rows:
        bucket=groups[tuple(row[k] for k in fields)]
        existing=bucket.setdefault(tuple(row['identity']),row)
        if existing['sha256']!=row['sha256']:
            raise ValueError('conflicting duplicate trial')
    output=[]
    for key,items in sorted(groups.items()):
        variants=defaultdict(list)
        for row in items.values():
            signature={k:v for k,v in row.items() if k not in (*fields,'identity','sha256','wait')}
            variants[encode(signature)].append(row['sha256'])
        status='conflict' if len(variants)>1 else 'repeat' if len(items)<3 else 'repeated'
        output.append(dict(**dict(zip(fields,key)),status=status,
                           results=[dict(**json.loads(k),sources=sorted(v)) for k,v in sorted(variants.items())]))
    return output


def adjacent_edges(groups):
    """Report only consecutive press frames with a repeated change of result."""
    contexts=defaultdict(dict)
    keys=('build','matchup','pose','own','distance','observed_frames')
    for g in groups:
        if g['status']!='repeated':
            continue
        outcome=g['results'][0]
        if outcome['first_guard'] or not outcome['damage']:
            continue
        contexts[tuple(g[k] for k in keys)+(encode(outcome['damage']),)][g['press']]=outcome
    edges=[]
    for context,by_press in sorted(contexts.items()):
        for press,a in sorted(by_press.items()):
            b=by_press.get(press+1)
            if b and a['direct']!=b['direct']:
                edges.append(dict(**dict(zip(keys,context)),damage=json.loads(context[-1]),
                                  success=press if a['direct'] else press+1,
                                  failure=press+1 if a['direct'] else press,
                                  samples=[a['sources'],b['sources']]))
    return edges


def table(report):
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对局','我方起手','对手动作','起手距离','站重脚命中帧','逐段伤害','受击动作',
                'SP+强输入首帧（持续两帧）','进入1201并消耗一格','转入帧','转入动作','相邻成功帧',
                '相邻失败帧','重复状态','样本','证据SHA256'])
    edges=defaultdict(list)
    for e in report['edges']:
        for sources in e['samples']:
            edges[tuple(sources)].append(e)
    for g in report['groups']:
        for r in g['results']:
            adjacent=edges[tuple(r['sources'])]
            w.writerow([g['build'],g['matchup'],g['own'],g['pose'],g['distance'],
                        *(' / '.join(str(d[i]) for d in r['damage']) for i in range(3)),
                        g['press'],r['direct'],*(r['transition'] or [None,None])[:2],
                        *(' / '.join(str(e[k]) for e in adjacent) for k in ('success','failure')),
                        g['status'],len(r['sources']),'|'.join(r['sources'])])
    return stream.getvalue().encode('utf-8-sig')


def main(root):
    version=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    rows=[]
    rejected=[]
    (root/"cancel-cache"/version).mkdir(parents=True, exist_ok=True)
    (root/"derived").mkdir(parents=True, exist_ok=True)
    for path in sorted((root/'cancels').glob('cancel-window-*.json')):
        raw=path.read_bytes()
        digest=hashlib.sha256(raw).hexdigest()
        cached=root/'cancel-cache'/version/(digest+'.json')
        if not cached.exists():
            try:
                record=analyze(raw)
            except ValueError as err:
                record=dict(rejected=str(err),sha256=digest)
            save(cached,encode(record).encode(),immutable=True)
        record=json.loads(cached.read_bytes())
        if 'rejected' in record:
            rejected.append(record)
        else:
            rows.append(record)
    result=group(rows)
    report=dict(scope='618 to 1201, H then SP+H for two frames each, 1-based game frames including hitstop',
                counter_verified=False,combo_verified=False,version=version,groups=result,rejected=rejected,edges=adjacent_edges(result))
    save(root/'derived'/'cancel-windows.json',(encode(report)+'\n').encode())
    save(root/'derived'/'cancel-windows.csv',table(report))
    for r in result:
        print(round(r['distance'],4),r['press'],r['status'],[(s['direct'],s['transition'][:2],len(s['sources'])) for s in r['results']])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    main(parser.parse_args().root)
