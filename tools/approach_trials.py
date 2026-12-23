"""Repeated, observed responses to a forward empty jump or a ground dash."""
import hashlib
import json
from collections import defaultdict

if __package__:
    from .compile_spacing import require, response_profile
else:
    from compile_spacing import require, response_profile

RECIPES={('air',36):(944,'6 + SP'),('air',258):(631,'2 + 强'),('air',264):(674,'4 + 强'),
         ('dash',256):(618,'强'),('dash',128):(615,'中'),('dash',16):(612,'弱')}


def inspect(data,build):
    t,frames=data['trial'],data['frames']
    kind,reply=t['kind'],t['reply']
    move,command=RECIPES[kind,reply]
    air=kind=='air'
    pattern=[5,5,0,0,0,0] if air else [4,4,0,0,4]
    start=t['walk']+t['wait']+len(pattern)
    scheduled=start
    press=start+t['lag']+1
    require(t['delay']==len(pattern) and t['wait']>=10 and 0<=t['walk']<=60 and 0<=t['lag']<=35
            and len(frames)==t['walk']+t['wait']+81 and data['summary']['status']=='completed','recipe')
    root=frames[0]
    require(root['build_label']==build and root['battle_instance'] and
            [p['x'] for p in root['players']]==[-1.5,1.5],'origin')
    opponent=root['players'][1]['character']
    hp=root['players'][1]['hp']
    require(type(opponent)==int and 1<=opponent<=32 and 8000<=hp<=12000,'opponent')
    # Some characters have a longer prejump. Use the adviser's actual threshold.
    if air:
        start=next((i for i in range(scheduled-2,min(scheduled+5,press))
                    if frames[i-1]['players'][1]['y']<=0.08<frames[i]['players'][1]['y']),scheduled)
    events=[]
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
                and a['hp']==10000,'binding')
        j=i-scheduled+len(pattern)-1
        incoming=pattern[j] if 0<=j<len(pattern) else 4 if 0<i<=t['walk'] else 0
        require(a['input_relative']==(reply if i==press else 0) and b['input_relative']==incoming,'inputs')
        if i==press:
            require(a['action_id']==move and a['action_frame']==0,'did not start')
        if i:
            previous=frames[i-1]['players'][1]
            if b['hp']<previous['hp']:
                events.append(dict(elapsed=i-start,damage=previous['hp']-b['hp'],target_action=b['action_id'],
                    hitstun=b['hitstun'],state=b['state_name'],action=a['action_id'],hitstop=b['hitstop'],
                    own_hitstop=a['hitstop'],height=b['y'],before=previous['action_id'],before_state=previous['state_name']))
    a,b=frames[start]['players']
    old,prev=frames[start-1]['players']
    require(a['state_name']=='FOOTWORK' and a['action_id'] in (1,2,3) and a['y']==old['y']==0
            and a['facing_right'] and not b['facing_right'] and a['x']==old['x'] and b['hp']==hp,'anchor')
    require(all(p['hitstop']==p['hitstun']==p['blockstun']==0 and p['drive']==60000 for p in (a,b)),'resources')
    if air:
        require(b['state_name']=='JUMP_NORM' and b['action_id']==37 and prev['y']<=0.08<b['y'],'jump')
    else:
        require(b['state_name']=='DASH' and b['action_id']==17 and b['action_frame']==0 and
                prev['action_id']!=17 and b['y']==prev['y']==0,'dash')
    outcome='未命中'
    if events:
        e=events[0]
        if air:
            outcome='空中命中' if e['before']==37 and e['height']>0 else '落地时或落地后'
        else:
            outcome='前冲中命中' if e['before'] in (17,19) and e['before_state']=='DASH' else '前冲后命中'
    return dict(kind=kind,opponent=opponent,hp=hp,move=move,reply=reply,command=command,start=start,wait=t['wait'],
                lag=press-start-1,scheduled_lag=t['lag'],distance=b['x']-a['x'],own=a['action_id'],own_frame=a['action_frame'],
                opponent_frame=b['action_frame'],opponent_y=b['y'],opponent_dy=b['y']-prev['y'],
                opponent_dx=b['x']-prev['x'],outcome=outcome,events=events)


def profiles(rows,build,curriculum):
    groups=defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in ('kind','opponent','hp','own','distance','opponent_frame',
                                     'opponent_y','opponent_dy','opponent_dx','reply','lag'))].append(r)
    for _,group in sorted(groups.items()):
        r=group[0]
        if len({x['wait'] for x in group})<3 or r['outcome'] not in ('空中命中','前冲中命中'):
            continue
        if any(x['events']!=r['events'] for x in group):
            continue
        first=r['events'][0]
        if first['state']!='DAMAGE' or first['action']!=r['move'] or first['elapsed']<=r['lag']:
            continue
        if not first['hitstun'] and min(first['hitstop'],first['own_hitstop'])<=0:
            continue
        air=r['kind']=='air'
        # Keep only the calibrated recipes. Other timings remain observations.
        if not (air and r['reply']==36 and (r['lag'] in (7,8) or (r['opponent']==8 and r['lag']==26))
                or not air and (r['reply'],r['lag'])==(256,0)):
            continue
        binding=(build,r['opponent'],r['own'],37 if air else 17,r['move'],r['reply'],r['command'])
        char=curriculum['characters']['ingrid']
        links=char['action_links'][str(r['move'])]['moves']
        require(len(links)==1 and any(m['id']==links[0] and r['command'] in m['modern_routes']
                                     for m in char['moves']),'ambiguous response')
        for x in group:
            x['contact']=first['elapsed']
        p=response_profile(binding,group,group,links[0])
        p.update(id=r['kind']+'-'+p['evidence']['id'],topic=r['kind'],target_hp=r['hp'],
                 opponent_state='JUMP_NORM' if air else 'DASH',opponent_phase=r['kind']+'_start',
                 resources=dict(drive_min=60000,drive_max=60000))
        p['evidence']['test_id']=p['id']
        p['plan']['steps']=[dict(relative_mask=r['reply'],frames=1)]
        if r['lag']:
            p['plan']['steps'].insert(0,dict(relative_mask=0,frames=r['lag']))
        yield p,[x['sha256'] for x in group]


def compile_files(paths,build,curriculum):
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
    for profile,sources in profiles(audit['trials'],build,curriculum):
        result.append(profile)
        audit['accepted'][profile['id']]=sources
    return result,audit


def table(audit,roster):
    import csv
    import io
    output=io.StringIO()
    w=csv.writer(output)
    w.writerow(['版本','对手','主题','我方起手','对方动作帧','对方高度','起手距离','出招','等待帧','结果',
                '逐段扣血','自提示经过帧','受击时高度','受击动作','课题','原始文件','SHA256'])
    profiles={s:pid for pid,hashes in audit['accepted'].items() for s in hashes}
    for r in sorted(audit['trials'],key=lambda r:(r['opponent'],r['kind'],r['move'],r['distance'],r['lag'])):
        def field(key):
            return '/'.join(str(e[key]) for e in r['events'])
        w.writerow([audit['build'],roster['characters'][str(r['opponent'])]['name'],
                    '对空' if r['kind']=='air' else '截前冲',r['own'],r['opponent_frame'],r['opponent_y'],
                    r['distance'],r['command'],r['lag'],r['outcome'],field('damage'),field('elapsed'),
                    field('height'),field('target_action'),profiles.get(r['sha256']),r['file'],r['sha256']])
    return output.getvalue().encode('utf-8-sig')
