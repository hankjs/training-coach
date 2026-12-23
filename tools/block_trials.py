"""Pair local post-block responses with passive controls. Never certify a punish."""
import csv
import hashlib
import io
import json
from collections import defaultdict

if __package__:
    from .compile_spacing import MOVES, require, make_profile
else:
    from compile_spacing import MOVES, require, make_profile


def inspect(raw, build, *, defense=False):
    t, frames = raw['trial'], raw['frames']
    walk, wait, reply = t['walk'], t['wait'], t['reply']
    start = walk + wait
    guard = start + t['delay']
    end = guard + t['guard_frames']
    cover=t.get('cover',0)
    lag=t.get('lag',0)
    press=end+lag
    require((defense and cover in (8,10) and reply and 0<=lag<18 and press+44<len(frames))
            or (not defense and not cover and not lag), 'wrong experiment')
    defended=[]
    require(t['mask']==514 and walk>0 and wait>=3 and (not reply or reply in MOVES)
            and start<guard<end<len(frames)-(25 if not reply or end-start>55 else 35), 'invalid trial')
    root = frames[0]
    a,b = root['players']
    require(root['build_label']==build and root['battle_instance'] and a['character']==32
            and a['style']=='modern' and b['style']=='classic', 'wrong anchor')
    events, blocked, free, exit_frame = [], None, None, None
    hp = b['hp']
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
        left=10 if guard<i<=end else reply if press<i<=press+2 else 0
        right=4 if 1<=i<=walk else 514 if start<i<=start+2 else cover if press+3<i<=press+43 else 0
        require(p['input_relative']==left and p['input_absolute']==((left & ~12)|((left & 4)<<1)|((left & 8)>>1))
                and q['input_relative']==q['input_absolute']==right, 'input mismatch')
        require(p['hp']==a['hp'] and not p['hitstun'] and (defense or not q['blockstun']), 'unexpected damage or guard')
        if q['blockstun'] and (not i or q['blockstun']>frames[i-1]['players'][1]['blockstun']):
            require(press+3<i<=press+43 and p['action_id']==MOVES[reply][0] and q['state_name']=='DEF',
                    'unexpected guard contact')
            defended.append(i-press)
        if p['blockstun']>0:
            require(guard<i<=end and free is None,'unexpected block')
            if blocked is None or p['blockstun']>frames[i-1]['players'][0]['blockstun']:
                blocked=i
        elif blocked is not None and free is None:
            require(p['state_name']=='SIT' and not p['hitstop'], 'unclear guard release')
            free=i
        if reply and i==press+1:
            require(p['action_id']==MOVES[reply][0] and p['action_frame']==0,'wrong response')
        if q['hp']<hp:
            require(reply and i>press and p['action_id']==MOVES[reply][0] and q['state_name']=='DAMAGE','unexpected contact')
            events.append(dict(elapsed=i-press,damage=hp-q['hp'],target_action=q['action_id'],
                               hitstun=q['hitstun'],hitstop=q['hitstop'],own_hitstop=p['hitstop'],state=q['state_name']))
            hp=q['hp']
        if free and not events and not defended and exit_frame is None and q['state_name']!='ATCK':
            # Guard stance can start before the actual blockstun increase.
            guarding=defense and press+3<i<=press+43 and q['state_name']=='DEF'
            require((guarding or q['state_name'] in ('FOOTWORK','STAND','SIT','WALK'))
                    and not q['hitstop'],'unknown exit')
            exit_frame=i-free
    require(free and (not reply or free==end), 'not a first free response')
    p,q=frames[free]['players']
    prev=frames[free-1]['players']
    def distance(i):
        x,y=frames[i]['players']
        return y['x']-x['x']
    history=[[s['players'][1]['action_id'],s['players'][1]['action_frame']] for s in frames[start+1:free+1]]
    return dict(opponent=b['character'],sweep=history[0][0],blocked_action=frames[blocked]['players'][1]['action_id'],
                walk=walk,wait=wait,reply=reply,cover=cover,lag=lag,defended=defended,trigger=free,guard_elapsed=free-blocked,history=history,
                start_distance=distance(start),block_distance=distance(blocked),distance=distance(free),
                own=p['action_id'],own_frame=p['action_frame'],other=q['action_id'],opponent_frame=q['action_frame'],
                own_dx=p['x']-prev[0]['x'],opponent_dx=q['x']-prev[1]['x'],opponent_dy=q['y']-prev[1]['y'],
                own_y=p['y'],opponent_y=q['y'],exit_frame=exit_frame,events=events,
                contact=events[0]['elapsed'] if events else None)


def compile_files(paths,build,curriculum,cache=None):
    audit=dict(build=build,trials=[],rejected={},accepted={},counter_verified=False)
    controls,groups=defaultdict(list),defaultdict(list)
    seen=set()
    def key(r):
        return tuple(r[k] for k in ('opponent','sweep','blocked_action','guard_elapsed','start_distance',
                    'walk','own','own_frame','other','opponent_frame','opponent_dy','own_y','opponent_y'))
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
        if r['reply']:
            groups[key(r)+(r['reply'],)].append(r)
        else:
            r['result']='control'
            controls[key(r)].append(r)
    profiles=[]
    for group in groups.values():
        r=group[0]
        paired=controls[key(r)]
        # Push separation can alternate by two ticks. Check the full spread
        # across all samples, avoiding bin boundaries and transitive drift.
        samples=group+paired
        same_position=all(max(s[k] for s in samples)-min(s[k] for s in samples)<=2/6553600+1e-12
                          for k in ('block_distance','distance','own_dx','opponent_dx'))
        windows={c['exit_frame'] for c in paired}
        for row in group:
            row['controls']=[c['sha256'] for c in paired]
            row['result']='unknown'
            if same_position and len(windows)==1 and None not in windows and all(c['history']==row['history'] for c in paired):
                row['window']=next(iter(windows))
                row['result']=('miss' if not row['contact'] else 'late' if row['exit_frame'] is not None
                               or row['contact']>=row['window'] else 'early')
        if (len({s['wait'] for s in group} & {c['wait'] for c in paired})<3
                or any(s['result']!='early' or s['events']!=r['events'] for s in group)):
            continue
        move,command=MOVES[r['reply']]
        p=make_profile((build,r['opponent'],r['own'],r['other'],move,r['reply'],command),group+paired,curriculum,group)
        p.update(id='block-'+p['evidence']['id'],topic='punish',own_state='SIT',opponent_state='ATCK',
                 opponent_phase='post_block',blocked_action=r['blocked_action'],guard_elapsed=r['guard_elapsed'],
                 window_kind='action_frame',opponent_ready_frame=r['opponent_frame']+r['window'])
        p['evidence']['test_id']=p['id']
        profiles.append(p)
        audit['accepted'][p['id']]=[s['sha256'] for s in group]
    return profiles,audit


def table(audit,roster):
    ids={s:k for k,rows in audit['accepted'].items() for s in rows}
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对手','出招动作','出招间距','格挡间距','恢复时距离','防御至可动帧','对方恢复动作',
                '对照剩余帧','英格丽德动作','逐段命中帧','逐段伤害','受击动作','结果','课题','来源','SHA256'])
    for r in audit['trials']:
        def hits(field):
            return '+'.join(str(e[field]) for e in r['events'])
        w.writerow([audit['build'],roster['characters'][str(r['opponent'])]['name'],r['sweep'],r['start_distance'],
                    r['block_distance'],r['distance'],r['guard_elapsed'],r['other'],r.get('window',r['exit_frame']),
                    MOVES[r['reply']][0] if r['reply'] else '',hits('elapsed'),hits('damage'),hits('target_action'),
                    dict(early='对照恢复前命中',late='对照恢复时或之后命中',control='不出手对照',miss='挥空',unknown='待核对')[r['result']],
                    ids.get(r['sha256']),r['file'],r['sha256']])
    return stream.getvalue().encode('utf-8-sig')
