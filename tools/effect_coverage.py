"""Readable per-opponent report, separating untested moves from observed misses."""
import csv
import io
from collections import defaultdict

if __package__:
    from .distance_guide import excludes_crouch
else:
    from distance_guide import excludes_crouch


def summary(roster,pack,bounds,effects):
    by_context=defaultdict(list)
    for row in bounds['rows']:
        by_context[row['opponent'],row['move'],row['target']].append(row)
    changes=defaultdict(list)
    for row in effects['transitions']:
        changes[row['opponent'],row['move'],row['target_action'],row['own'],row['command']].append(row)
    observations={s:r for r in effects['observations'] for s in r['sources']}
    def label(s):
        r=observations[s]
        return f"{r['distance']:.4f} ({'+'.join(str(e['damage']) for e in r['events'])})"
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对手','招式','输入','对方动作','我方起手','样本','实测段数或伤害变化（近 → 远）',
                '时机或受击变化次数','最远重复命中','最近重复挥空','间隔','状态','已生成距离课题数'])
    for cid,c in roster['characters'].items():
        if cid=='common':
            continue
        for move in pack['reach']:
            action=move['action']
            poses=sorted({1,4}|{p for target,m,p in by_context if target==int(cid) and m==action})
            for pose in poses:
                key=int(cid),action,pose
                head=[roster['build'],c['name'],action,move['command'],pose]
                if key not in by_context:
                    w.writerow([*head,None,0,None,None,None,None,None,'untested',0])
                for r in by_context.get(key,[]):
                    diffs=changes[key+(r['own'],r['command'])]
                    text=[]
                    other=0
                    for d in diffs:
                        if d['kind']=='effect':
                            if 'damage' in d['changed']:
                                text.append(label(d['samples_a'][0])+' → '+label(d['samples_b'][0]))
                            else:
                                other+=1
                    state=r['status']
                    if (pose==4 and state=='need_hit' and r['miss'] is not None
                            and not any(x['hits'] for x in r['points'])
                            and excludes_crouch(effects.get('reference',{}).get(str(action),[]))):
                        state='资料注明打不到蹲姿，已测位置均挥空'
                    w.writerow([*head,r['own'],sum(len(p['sources']) for p in r['points']),' | '.join(text),other,
                                r['hit'],r['miss'],r['gap'],state,len(r['profile'].split('|')) if r['profile'] else 0])
    return stream.getvalue().encode('utf-8-sig')
