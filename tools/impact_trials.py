"""Single-frame Modern DI after the first observed frame of a classic DI."""
import hashlib
import json
from collections import defaultdict

if __package__:
    from .compile_spacing import require, response_profile
else:
    from compile_spacing import require, response_profile


def inspect(data,build):
    t,frames=data['trial'],data['frames']
    start=t['walk']+t['wait']+1
    require(t['mask']==576 and t['reply']==4096 and t['delay']==1 and t['wait']>=10 and
            t['walk']>=0 and len(frames)-start in (124,224) and data['summary']['status']=='completed','recipe')
    root=frames[0]
    require(root['build_label']==build and root['battle_instance'] and
            [p['x'] for p in root['players']]==[-1.5,1.5],'origin')
    opponent=root['players'][1]['character']
    hp=root['players'][1]['hp']
    require(type(opponent)==int and 1<=opponent<=32 and 8000<=hp<=12000,'opponent')
    own_losses,events=[],[]
    for i,s in enumerate(frames):
        c=s['context']
        require(c['mode']==2 and c['training_verified'] is True and c['network_checked'] is True
                and c['network_battle'] is False and not s['recording_playing'],'not local')
        require(all(s[k]==root[k] for k in ('build_label','battle_instance','round','segment_key'))
                and s['frame']==root['frame']+i and s['source_frame']==root['source_frame']+i
                and s['paused']==(i==0),'discontinuous')
        require(s['objects']['known'] and s['objects']['count']==0,'objects')
        a,b=s['players']
        require((a['character'],a['style'],b['character'],b['style'])==(32,'modern',opponent,'classic')
                and a['facing_right'] and not b['facing_right'],'binding')
        require(a['input_relative']==(4096 if i==start+1 else 0) and
                b['input_relative']==(576 if i==start else (8 if t.get('retreat') else 4) if 0<i<=t['walk'] else 0),'inputs')
        if i==start+1:
            require(a['action_id']==855 and a['action_frame']==0,'did not start')
        if i:
            old,other=frames[i-1]['players']
            if a['hp']<old['hp']:
                own_losses.append([i-start,old['hp']-a['hp']])
            if b['hp']<other['hp']:
                events.append(dict(elapsed=i-start,damage=other['hp']-b['hp'],target_action=b['action_id'],
                                   hitstun=b['hitstun'],state=b['state_name'],action=a['action_id']))
    a,b=frames[start]['players']
    action=862 if opponent==21 else 855
    require(a['state_name']=='FOOTWORK' and a['action_id'] in (1,2,3) and b['action_id']==action
            and b['state_name']=='SPECIAL' and b['action_frame']==0 and
            frames[start-1]['players'][1]['action_id']!=action,'wrong start')
    for p,prev in zip((a,b),frames[start-1]['players']):
        require((p['x']==prev['x'] or (p is b and p['x']<prev['x'])) and p['y']==prev['y']==0 and p['drive']==60000 and p['hp']==prev['hp']==(10000 if p is a else hp) and
                p['hitstop']==p['hitstun']==p['blockstun']==0,'start conditions')
    ended=all(p['state_name']=='FOOTWORK' and p['action_id'] in (1,2,3) for p in frames[-1]['players'])
    outcome='命中' if events else '双方挥空' if ended and not own_losses else '未确认'
    return dict(opponent=opponent,hp=hp,opponent_action=action,opponent_dx=b['x']-frames[start-1]['players'][1]['x'],frames=len(frames)-start,outcome=outcome,distance=b['x']-a['x'],own=a['action_id'],own_frame=a['action_frame'],
                wait=t['wait'],events=events,own_losses=own_losses)


def profiles(rows,build):
    groups=defaultdict(list)
    for r in rows:
        groups[r['opponent'],r['hp'],r['own'],r['distance'],r.get('opponent_dx',0)].append(r)
    for (opponent,hp,own,distance,dx),group in sorted(groups.items()):
        r=group[0]
        if len({x['wait'] for x in group})<3 or any(
                x['events']!=r['events'] or x['own_losses']!=r['own_losses'] for x in group):
            continue
        if len(r['events'])!=1 or len(r['own_losses'])!=1:
            continue
        event=r['events'][0]
        if not (event['action']==857 and event['state']=='DAMAGE' and event['hitstun']>0 and
                0<r['own_losses'][0][0]<event['elapsed']):
            continue
        binding=(build,opponent,own,r.get('opponent_action',855),855,4096,'返 DI')
        for x in group:
            x['contact']=event['elapsed']
        p=response_profile(binding,group,group,'counter_di')
        p.update(id='impact-'+p['evidence']['id'],topic='impact',opponent_state='SPECIAL',
                 target_hp=hp,impact_loss=r['own_losses'][0][1],opponent_phase='impact_start',resources=dict(drive_min=60000,drive_max=60000))
        p['evidence']['test_id']=p['id']
        p['plan']['steps']=[dict(relative_mask=4096,frames=1)]
        yield p,[x['sha256'] for x in group]


def compile_files(paths,build):
    audit=dict(build=build,trials=[],rejected={},accepted={},counter_verified=False)
    seen=set()
    for path in sorted(paths):
        raw=path.read_bytes()
        sha=hashlib.sha256(raw).hexdigest()
        if sha in seen:
            continue
        seen.add(sha)
        try:
            r=inspect(json.loads(raw),build)
            r.update(file=path.name,sha256=sha,epoch=int(path.stem.split('-')[1])/1000)
            audit['trials'].append(r)
        except (KeyError,TypeError,ValueError,IndexError) as e:
            audit['rejected'][path.name]=str(e)
    result=[]
    for profile,sources in profiles(audit['trials'],build):
        result.append(profile)
        audit['accepted'][profile['id']]=sources
    return result,audit


def table(audit):
    import csv
    import io
    output=io.StringIO()
    w=csv.writer(output)
    w.writerow(['游戏版本','我方','对手','双方动作','我方起手','起手距离','我方逐次损失','对手逐次损失',
                '我方损失时刻','对手损失时刻','等待帧','结果','记录帧数','课题','原始文件','SHA256'])
    profiles={s:pid for pid,hashes in audit['accepted'].items() for s in hashes}
    for r in sorted(audit['trials'],key=lambda x:(x['distance'],x['own'],x['wait'])):
        w.writerow([audit['build'],'现代英格丽德','经典 #'+str(r['opponent']),'DI',r['own'],r['distance'],
                    '+'.join(str(e[1]) for e in r['own_losses']) or '无扣血',
                    '+'.join(str(e['damage']) for e in r['events']) or '无扣血',
                    '/'.join(str(e[0]) for e in r['own_losses']),
                    '/'.join(str(e['elapsed']) for e in r['events']),r['wait'],r['outcome'],r['frames'],
                    profiles.get(r['sha256']),r['file'],r['sha256']])
    return output.getvalue().encode('utf-8-sig')
