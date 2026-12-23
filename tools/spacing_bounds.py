"""Index measured reach brackets without extrapolating across actions or stances."""
import csv
import json
import io
from collections import defaultdict


def bracket(samples):
    points = defaultdict(dict)
    for row in samples:
        key = tuple(row[k] for k in ('instance','segment','frame','source'))
        points[row['distance']].setdefault(key, row)
    hits, misses, mixed, sparse, values = [], [], [], [], []
    for distance,group in sorted(points.items()):
        times = [s['contact'] for s in group.values()]
        n = len(times)
        count = n-times.count(None)
        values.append(dict(distance=distance,hits=count,misses=n-count,
                           contact_frames=sorted(set(times)-{None}),
                           sources=sorted(s['sha256'] for s in group.values())))
        if 0<count<n:
            mixed.append(distance)
        elif n<3:
            sparse.append(distance)
        elif count:
            hits.append(distance)
        else:
            misses.append(distance)
    lo = max(hits,default=None)
    hi = min(misses,default=None)
    if mixed or (lo is not None and any(v['misses'] and v['distance']<=lo for v in values)) or (
            hi is not None and any(v['hits'] and v['distance']>=hi for v in values)):
        status='conflict'
    elif lo is None:
        status='need_hit'
    elif hi is None:
        status='need_miss'
    else:
        status='bracketed'
    return dict(status=status,hit=lo,miss=hi,gap=hi-lo if status=='bracketed' else None,
                mixed=mixed,sparse=sparse,points=values)


def reports(pack,audit):
    combined=defaultdict(list)
    for p in pack['profiles']:
        combined[p['opponent_character'],p['own_start_action_id'],p['opponent_action_id'],
                 p['own_action_id'],p['command'],p['build']].append(p['id'])
    groups=[(*k,'|'.join(ids),[s for name in ids for s in audit['accepted'][name]]) for k,ids in combined.items()]
    for item in audit['pending']:
        build,opp,own,target,move,mask,cmd=item['binding']
        groups.append((opp,own,target,move,cmd,build,None,item['trials']))
    rows=[]
    stream=io.StringIO()
    writer=csv.writer(stream)
    writer.writerow(['版本','对手','我方起手动作','对方动作','招式编号','输入','最远重复命中','最近重复挥空',
                     '区间宽度','状态','命中次数','挥空次数','课题编号'])
    for opp,own,target,move,cmd,build,profile,samples in sorted(groups):
        result=bracket(samples)
        rows.append(dict(build=build,opponent=opp,own=own,target=target,move=move,command=cmd,
                         profile=profile,**result))
        writer.writerow([build,opp,own,target,move,cmd,result['hit'],result['miss'],result['gap'],
                         result['status'],sum(x['hits'] for x in result['points']),
                         sum(x['misses'] for x in result['points']),profile])
    return dict(scope='32 modern right vs classic left, neutral local training only',
                counter_verified=False,minimum_repeats=3,rows=rows),stream.getvalue().encode('utf-8-sig')


def effects(pack,audit,knowledge,bounds):
    """Join local measured damage sequences to FAT references, retaining both."""
    refs = {}
    for m in knowledge['moves']:
        if m['character']=='Ingrid':
            refs.setdefault(m['key'],[]).append(m['raw'])
    fighter=knowledge['curriculum']['characters']['ingrid']
    moves={m['id']:m for m in fighter['moves']}
    reference={}
    for key,link in fighter['action_links'].items():
        entries=[]
        for mid in link.get('moves',[]):
            move=moves[mid]
            for source in refs.get(move['key'],[]):
                flags=[]
                if isinstance(source.get('range'),str):
                    flags.append('range_text')
                if isinstance(source.get('dmg'),str):
                    flags.append('damage_text')
                if isinstance(source.get('active'),str):
                    flags.append('active_text')
                if source.get('hcWinNotes'):
                    flags.append('cancel_notes')
                entries.append(dict(id=mid,key=move['key'],flags=flags,source=source))
        if entries:
            reference[key]=entries
    trials={}
    for samples in list(audit['accepted'].values())+[p['trials'] for p in audit['pending']]:
        for s in samples:
            trials[s['sha256']]=s
    result=[]
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对手','对方动作','英格丽德动作','指令','起始间距','独立样本','观察帧数','观察段数','观察总伤害',
                '逐段伤害','逐段接触帧','我方动作帧(0起)','受击动作','受击硬直','对方停顿','我方停顿','来源SHA256'])
    for group in bounds['rows']:
        for point in group['points']:
            signatures=defaultdict(list)
            for sha in point['sources']:
                trial=trials[sha]
                events=[{k:v for k,v in e.items() if k!='distance'} for e in trial['events']]
                signatures[json.dumps([trial['observed_frames'],events],sort_keys=True)].append(sha)
            for key,sources in signatures.items():
                frames,events=json.loads(key)
                total=sum(e['damage'] for e in events)
                fields=('damage','elapsed','active_frame','target_action','hitstun','hitstop','own_hitstop')
                series=[' / '.join(str(e[k]) for e in events) for k in fields]
                w.writerow([group['build'],group['opponent'],group['target'],group['move'],group['command'],
                            point['distance'],len(sources),frames,len(events),total,*series,'|'.join(sources)])
                result.append(dict(build=group['build'],opponent=group['opponent'],target_action=group['target'],
                                   own=group['own'],command=group['command'],move=group['move'],distance=point['distance'],frames=frames,events=events,
                                   observed_damage=total,sources=sources))
    # The same command may have a late hit, a different reaction or fewer
    # contacts. Preserve *observed* endpoints, never guess the transition.
    transitions, follow_up = effect_changes(result)
    return dict(scope='observed HP decreases inside capture only, no cancel verification',
                transitions=transitions,follow_up=follow_up,source_moves=refs,
                fat=knowledge['sources']['fat'],reference=reference,observations=result),stream.getvalue().encode('utf-8-sig')


def effect_changes(observations):
    """Plan the next missing measurement, keeping separate native inputs and poses."""
    groups = defaultdict(lambda: defaultdict(list))
    keys = ('build','opponent','own','target_action','move','command')
    for row in observations:
        groups[tuple(row[k] for k in keys)][row['distance']].append(row)
    transitions, follow_up = [], []
    for context, points in sorted(groups.items()):
        binding = dict(zip(keys,context))
        previous = None
        for distance, variants in sorted(points.items()):
            b = variants[0]
            if len(variants) != 1 or len(set(b['sources'])) < 3:
                # Never connect the two sides of a conflicting or sparse point.
                follow_up.append(dict(**binding, reason='conflict' if len(variants)>1 else 'repeat',
                                      distance=distance, sources=[s for v in variants for s in v['sources']]))
                previous = None
                continue
            a, previous = previous, b
            if not a:
                continue
            endpoints = dict(**binding, distance_a=a['distance'], distance_b=distance,
                             samples_a=a['sources'], samples_b=b['sources'])
            if a['frames'] != b['frames']:
                follow_up.append(dict(**endpoints, reason='match_capture_length',
                                      frames=max(a['frames'],b['frames'])))
                continue
            fields=[k for k in ('elapsed','damage','target_action','hitstun','hitstop','own_hitstop')
                    if [e[k] for e in a['events']]!=[e[k] for e in b['events']]]
            if not fields:
                continue
            kind = 'contact' if bool(a['events'])!=bool(b['events']) else 'effect'
            transitions.append(dict(**endpoints, changed=fields, kind=kind))
            # One grounded forward walk frame in this particular setup is ~0.047.
            # The midpoint is a sampling target only, never a measured boundary.
            if distance-a['distance'] > 0.04701:
                reason = 'damage' if kind=='effect' and 'damage' in fields else kind
                follow_up.append(dict(**endpoints,reason=reason,distance=(distance+a['distance'])/2))
    follow_up.sort(key=lambda r:(r['reason']!='damage', -(r.get('distance_b',0)-r.get('distance_a',0))))
    return transitions, follow_up


def changes_csv(effects, roster):
    """Compact comparison for humans. Keep measured endpoints distinct from FAT."""
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对手','对手动作','我方动作','输入','参考招式','变化',
                '较近实测','近端逐段伤害','近端首帧起各段时间','近端受击动作','近端硬直','近端重复',
                '较远实测','远端逐段伤害','远端首帧起各段时间','远端受击动作','远端硬直','远端重复',
                '参考伤害','参考取消备注','近端来源','远端来源'])
    by_sha={sha:r for r in effects['observations'] for sha in r['sources']}
    def endpoint(r):
        def values(k):
            return ' / '.join(str(e[k]) for e in r['events'])
        return [r['distance'],values('damage') or '挥空',values('elapsed'),values('target_action'),
                values('hitstun'),len(r['sources'])]
    for t in sorted(effects['transitions'],key=lambda r:(r['kind']=='contact','damage' not in r['changed'])):
        a,b=(by_sha[t['samples_'+side][0]] for side in ('a','b'))
        refs=effects['reference'].get(str(t['move']),[])
        category='命中与挥空' if t['kind']=='contact' else (
            '段数或伤害' if 'damage' in t['changed'] else '时机' if t['changed']==['elapsed'] else '受击或停顿')
        w.writerow([t['build'],roster['characters'].get(str(t['opponent']),{}).get('name',t['opponent']),
                    t['target_action'],t['move'],t['command'],' | '.join(r['key'] for r in refs),category,
                    *endpoint(a),*endpoint(b),
                    *[' | '.join(str(r['source'].get(k,'')) for r in refs) for k in ('dmg','hcWinNotes')],
                    '|'.join(a['sources']),'|'.join(b['sources'])])
    return stream.getvalue().encode('utf-8-sig')
