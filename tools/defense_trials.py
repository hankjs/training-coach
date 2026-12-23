"""Compare the same response into pre-held guard and a deliberately delayed control."""
import csv
import io
import json
from collections import defaultdict

if __package__:
    from .block_trials import inspect, MOVES
else:
    from block_trials import inspect, MOVES


def compile_files(paths,build,blocks,cache):
    from hashlib import sha256
    audit=dict(build=build,trials=[],rejected={},pairs=[],misses=[],counter_verified=False)
    seen=set()
    accepted={sha:pid for pid,values in blocks['accepted'].items() for sha in values}
    references=defaultdict(list)
    def key(r):
        return tuple(r[k] for k in ('opponent','walk','wait','reply','sweep','own','other','blocked_action',
                                    'guard_elapsed','own_frame','opponent_frame','start_distance'))
    for r in blocks['trials']:
        if r['sha256'] in accepted:
            references[key(r)].append(r)
    groups=defaultdict(list)
    for path in sorted(paths):
        data=path.read_bytes()
        sha=sha256(data).hexdigest()
        if sha in seen:
            continue
        seen.add(sha)
        try:
            row=cache.get(sha) if cache else None
            if row is None:
                row=inspect(json.loads(data),build,defense=True)
                if cache:
                    cache.put(sha,row)
            row.update(file=path.name,sha256=sha)
        except (ValueError,KeyError,IndexError,TypeError) as e:
            audit['rejected'][sha]=dict(file=path.name,reason=str(e))
            continue
        row['result']='mixed' if row['defended'] and row['events'] else 'guard' if row['defended'] else 'hit' if row['events'] else 'miss'
        audit['trials'].append(row)
        matches=[r for r in references[key(row)] if r['history']==row['history'] and
                 all(abs(r[k]-row[k])<=2/6553600+1e-12 for k in ('distance','block_distance','own_dx','opponent_dx'))]
        names={accepted[r['sha256']] for r in matches}
        if len(names)!=1:
            continue
        profile=names.pop()
        row['passive_sources']=[r['sha256'] for r in matches]
        row['passive_profile']=profile
        row['same_contact']=bool(row['events'] and row['exit_frame'] is None and
                                 all(row['events']==r['events'] and 3<row['contact']<r['window'] for r in matches))
        groups[profile,row['cover']].append(row)
    for (profile,cover),group in groups.items():
        immediate=[r for r in group if not r['lag']]
        if not immediate or any(not r['same_contact'] or r['result']!='hit' for r in immediate):
            continue
        for lag in sorted({r['lag'] for r in group if r['lag']}):
            delayed=[r for r in group if r['lag']==lag]
            waits={r['wait'] for r in immediate} & {r['wait'] for r in delayed}
            outcomes={r['result'] for r in delayed}
            if len(waits)<3 or outcomes not in ({'guard'},{'miss'}):
                continue
            bucket='pairs' if outcomes=={'guard'} else 'misses'
            audit[bucket].append(dict(profile=profile,cover=cover,lag=lag,waits=sorted(waits),
                immediate=[r['sha256'] for r in immediate if r['wait'] in waits],
                delayed=[r['sha256'] for r in delayed if r['wait'] in waits]))
    return audit


def attach(profiles,audit):
    # Only annotate the exact passive profile with a replicated control in
    # both directions. Never change its range, executable recipe or grade.
    covers=defaultdict(set)
    for pair in audit['pairs']:
        covers[pair['profile'],pair['lag']].add(pair['cover'])
    for p in profiles:
        delays=[lag for (pid,lag),directions in covers.items()
                if pid==p['id'] and directions=={8,10}]
        if delays:
            p['delayed_guard']=min(delays)
            continue
        for lag in sorted({m['lag'] for m in audit.get('misses',[]) if m['profile']==p['id']}):
            missed={m['cover'] for m in audit['misses'] if m['profile']==p['id'] and m['lag']==lag}
            guarded=covers[p['id'],lag]
            if guarded|missed=={8,10} and not guarded&missed:
                p['delay_test']=[lag,*('miss' if d in missed else 'guard' for d in (8,10))]
                break


def table(audit, roster):
    buf=io.StringIO()
    w=csv.writer(buf)
    w.writerow(['版本','对手','出招动作','恢复间距','反击动作','延迟帧','对手防御','防住帧','命中帧','逐段伤害',
                '结果','无防御对照课题','通过配对','文件','SHA256'])
    paired={s for pair in audit['pairs'] for s in pair['immediate']+pair['delayed']}
    for r in audit['trials']:
        w.writerow([audit['build'],roster['characters'][str(r['opponent'])]['name'],r['sweep'],r['distance'],
                    MOVES[r['reply']][0],r['lag'],'后' if r['cover']==8 else '下后',
                    '/'.join(map(str,r['defended'])),'/'.join(str(e['elapsed']) for e in r['events']),
                    '+'.join(str(e['damage']) for e in r['events']),r['result'],r.get('passive_profile'),
                    r['sha256'] in paired,r['file'],r['sha256']])
    return buf.getvalue().encode('utf-8-sig')


def comparisons(audit,roster):
    """One row per matched guard direction. Delays are measured points only."""
    by_digest={r['sha256']:r for r in audit['trials']}
    buf=io.StringIO()
    w=csv.writer(buf)
    w.writerow(['版本','对手','对手出招动作','对手恢复动作','对手动作帧','格挡后间距下限','格挡后间距上限',
                '我方动作','输入','对方防守','立即反击首个命中帧','立即反击逐段扣血','延迟帧','延迟后防住帧（自我方可动）',
                '重复条件数','课题','立即样本','延迟样本','延迟结果'])
    for pair in audit['pairs']+audit.get('misses',[]):
        early=[by_digest[s] for s in pair['immediate']]
        late=[by_digest[s] for s in pair['delayed']]
        r=early[0]
        distances=[t['distance'] for t in early+late]
        def outcomes(group,fmt):
            return ' | '.join(sorted({fmt(t) for t in group}))
        w.writerow([audit['build'],roster['characters'][str(r['opponent'])]['name'],r['sweep'],r['other'],
                    r['opponent_frame'],min(distances),max(distances),*MOVES[r['reply']],
                    '后' if pair['cover']==8 else '下后',outcomes(early,lambda t:str(t['contact'])),
                    outcomes(early,lambda t:'+'.join(str(e['damage']) for e in t['events'])),pair['lag'],
                    outcomes(late,lambda t:'/'.join(str(f+t['lag']) for f in t['defended'])),
                    len(pair['waits']),pair['profile'],'|'.join(pair['immediate']),'|'.join(pair['delayed']),'被防' if late[0]['result']=='guard' else '挥空'])
    return buf.getvalue().encode('utf-8-sig')
