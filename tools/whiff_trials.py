"""Validate paired local sweep controls and first responses, preserving misses."""
import csv
import io
import hashlib
import json
from collections import defaultdict

if __package__:
    from .compile_spacing import require, make_profile, MOVES
else:
    from compile_spacing import require, make_profile, MOVES


def inspect(raw, build):
    t, frames = raw['trial'], raw['frames']
    attack = t['walk'] + t['wait'] + 1
    reply = t.get('reply')
    trigger = attack + t.get('delay', 1) - 1
    guard = t.get('guard', False)
    require(t['mask']==514 and t['walk']>0 and t['wait']>=3 and len(frames)>=attack+70, 'bad trial')
    require(not reply or (reply in MOVES and not guard and attack<trigger<len(frames)-35), 'bad response')
    root = frames[0]
    a,b = frames[trigger]['players']
    prev = frames[trigger-1]['players']
    require(root['build_label']==build and root['battle_instance'] and b['style']=='classic'
            and a['style']=='modern' and a['character']==32 and a['state_name']=='FOOTWORK'
            and b['state_name']=='ATCK' and a['x']<b['x'], 'wrong anchor')
    sweep = frames[attack]['players'][1]['action_id']
    sequence=[]
    events, exit_frame, active = [], None, []
    hp = root['players'][1]['hp']
    for i,s in enumerate(frames):
        c=s['context']
        require(c['mode']==2 and c['training_verified'] is True and c['network_checked'] is True
                and c['network_battle'] is False and not s['recording_playing'], 'not local')
        require(all(s[k]==root[k] for k in ('build_label','battle_instance','round','segment_key'))
                and s['frame']==root['frame']+i and s['source_frame']==root['source_frame']+i
                and s['paused']==(i==0), 'discontinuous')
        require(s['objects']['known'] and s['objects']['count']==0, 'objects')
        p,q=s['players']
        require(all(player[k]==ref[k] for player,ref in ((p,a),(q,b)) for k in ('character','style'))
                and p['facing_right'] is True and q['facing_right'] is False, 'identity')
        left = reply if reply and trigger<i<=trigger+2 else 0
        right = ((8 if t.get("retreat") else 4) if 1<=i<=t['walk'] else 514 if attack<=i<attack+2 else
                 8 if guard and attack+2<=i<attack+57 else 0)
        absolute=(left & ~12) | ((left & 4)<<1) | ((left & 8)>>1)
        require(p['input_relative']==left and p['input_absolute']==absolute
                and q['input_relative']==q['input_absolute']==right,
                'input mismatch')
        require(p['hp']==a['hp'] and not p['blockstun'] and not p['hitstun'] and not q['blockstun'], 'sweep connected')
        if i>=attack and not events and q['hp']==hp and exit_frame is None:
            if q['state_name']!='ATCK':
                exit_frame=i-attack
            else:
                sequence.append(q['action_id'])
                require(q['action_frame']==i-attack and q['boxes']['complete'] and not q['boxes']['errors'], 'sweep timing')
                if q['boxes']['strike']:
                    active.append(i-attack)
        if reply and i==trigger+1:
            require(p['action_id']==MOVES[reply][0] and p['action_frame']==0,'wrong response')
        if events and q['hp']==root['players'][1]['hp'] and q['state_name']=='STAND':
            hp=q['hp']
        if q['hp']!=hp:
            require(reply and i>trigger and p['action_id']==MOVES[reply][0] and q['hp']<hp
                    and q['state_name']=='DAMAGE' and q['hitstop']>0, 'unattributed damage')
            events.append(dict(elapsed=i-trigger,damage=hp-q['hp'],target_action=q['action_id'],
                               state=q['state_name'],hitstun=q['hitstun'],hitstop=q['hitstop'],own_hitstop=p['hitstop']))
            hp=q['hp']
    require(active and (not reply or max(active)<trigger-attack), 'not past active frames')
    if guard:
        require(exit_frame and exit_frame<57 and frames[attack+exit_frame]['players'][1]['state_name']=='WALK',
                'back walk not observed')
    return dict(opponent=b['character'],sweep=sweep,sequence=sequence,walk=t['walk'],retreat=bool(t.get('retreat')),wait=t['wait'],reply=reply,guard=guard,
                sweep_distance=frames[attack-1]['players'][1]['x']-frames[attack-1]['players'][0]['x'],
                active=active,exit_frame=exit_frame,trigger=trigger,events=events,own=a['action_id'],
                distance=b['x']-a['x'],own_frame=a['action_frame'],opponent_frame=b['action_frame'],
                own_dx=a['x']-prev[0]['x'],opponent_dx=b['x']-prev[1]['x'],opponent_dy=b['y']-prev[1]['y'],
                own_y=a['y'],opponent_y=b['y'],contact=events[0]['elapsed'] if events else None)


def compile_files(paths, build, curriculum, cache=None):
    audit = dict(build=build,trials=[],rejected={},accepted={},counter_verified=False)
    controls=defaultdict(list)
    contexts=defaultdict(list)
    profiles=[]
    def key(r):
        return (r['opponent'],r['sweep'],r['walk'],r['retreat'],r['wait'],r['sweep_distance'],tuple(r['active']))
    seen=set()
    for path in sorted(paths):
        data=path.read_bytes()
        sha=hashlib.sha256(data).hexdigest()
        if sha in seen:
            continue
        seen.add(sha)
        try:
            r=cache.get(sha) if cache else None
            if r is None:
                r=inspect(json.loads(data),build)
                if cache:
                    cache.put(sha,r)
            r.update(file=path.name,sha256=sha,epoch=int(path.stem.split('-')[1])/1000)
        except (ValueError,KeyError,IndexError,TypeError) as error:
            audit['rejected'][sha]=dict(file=path.name,reason=str(error))
            continue
        audit['trials'].append(r)
        if not r['reply']:
            controls[key(r)].append(r)
            r['result']='back_walk' if r['guard'] else 'unanswered'
    for r in audit['trials']:
        if not r['reply']:
            continue
        paired=controls[key(r)]
        r['controls']=[c['sha256'] for c in paired]
        ends={c['exit_frame'] for c in paired}
        if any(c['sequence'][:len(r['sequence'])]!=r['sequence'][:len(c['sequence'])] for c in paired):
            r['result']='different_branch'
            continue
        if len(ends)!=1 or not all(any(c['guard']==g for c in paired) for g in (True,False)):
            r['result']='missing_control'
            continue
        end=ends.pop()
        if not end:
            r['result']='unknown_recovery'
            continue
        r['back_walk_frame']=end
        r['result']=('miss' if not r['contact'] else
                     'late_hit' if r['exit_frame'] is not None or r['opponent_frame']+r['contact']>=end else
                     'recovery_hit')
        context=tuple(r[k] for k in ('opponent','sweep','own','reply','distance','opponent_frame',
                                     'own_dx','opponent_dx','opponent_dy','own_y','opponent_y'))
        contexts[context].append(r)
    for group in contexts.values():
        r=group[0]
        if (len({s['wait'] for s in group})<3 or any(s['result']!='recovery_hit' or
                s['events']!=r['events'] or s['back_walk_frame']!=r['back_walk_frame'] for s in group)):
            continue
        char=next((c for c in curriculum['characters'].values() if str(c['character_id'])==str(r['opponent'])),None)
        if not char:
            continue
        ids=char['action_links'].get(str(r['sweep']),{}).get('moves',[])
        moves=[m for m in char['moves'] if m['id'] in ids]
        # The entire action was observed with no response and with back held.
        # Require the same frame set even when the source has multiple variants.
        if len(r['sequence'])<=r['opponent_frame'] or any(m['notation']!='2HK' for m in moves):
            continue
        for sample in group:
            sample['source_link']='2HK' if moves else 'unmapped_observed_514'
        if any(s['active']!=r['active'] or s['sequence']!=r['sequence'] for s in group):
            continue
        move,command=MOVES[r['reply']]
        binding=(build,r['opponent'],r['own'],r['sequence'][int(r['opponent_frame'])],move,r['reply'],command)
        paired=[c for s in group for c in controls[key(s)]]
        p=make_profile(binding,group+paired,curriculum,group)
        p.update(id='whiff-'+p['evidence']['id'],topic='whiff',opponent_state='ATCK',
                 opponent_phase='recovery',observed_active=r['active'],
                 observed_actions=r['sequence'][:int(r['opponent_frame'])+1],window_kind='action_frame',opponent_ready_frame=r['back_walk_frame'])
        p['evidence']['test_id']=p['id']
        profiles.append(p)
        audit['accepted'][p['id']]=[s['sha256'] for s in group]
    return profiles,audit


def table(audit, roster):
    ids={s:k for k,rows in audit['accepted'].items() for s in rows}
    results=dict(different_branch='动作分支不同',unanswered='无响应对照',back_walk='后退对照',recovery_hit='收招中命中',
                 miss='打回挥空',late_hit='收招后命中',missing_control='缺对照',unknown_recovery='收招未明')
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对手','对手动作','对手出招距离','最后攻击框帧（从0计）','我方出手前距离',
                '出手前对手动作帧（从0计）','对照后退帧（从0计）','英格丽德动作','命中帧（从1计）',
                '逐段伤害','逐段受击动作','结果','差合课题','原始记录','SHA256'])
    for r in audit['trials']:
        def events(field):
            return '+'.join(str(e[field]) for e in r['events'])
        name=roster['characters'].get(str(r['opponent']),{}).get('name',r['opponent'])
        w.writerow([audit['build'],name,r['sweep'],r['sweep_distance'],max(r['active']),
                    r['distance'] if r['reply'] else None,r['opponent_frame'] if r['reply'] else None,
                    r.get('back_walk_frame',r['exit_frame'] if r['guard'] else None),
                    MOVES[r['reply']][0] if r['reply'] else None,events('elapsed'),events('damage'),
                    events('target_action'),results[r['result']],ids.get(r['sha256']),r['file'],r['sha256']])
    for sha,r in audit['rejected'].items():
        w.writerow([audit['build']]+[None]*11+['排除 '+r['reason'],None,r['file'],sha])
    return stream.getvalue().encode('utf-8-sig')
