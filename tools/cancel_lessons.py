"""Compile only the repeated 618 -> 1201 recipe at the actual tested input point."""
import hashlib
import json


def signature(frames):
    out=[]
    first=frames[0]
    for i,s in enumerate(frames):
        a,b=s['players']
        c=s['context']
        if not (c['mode']==2 and c['training_verified'] and c['network_checked'] and not c['network_battle']
                and not s['recording_playing'] and s['frame']==first['frame']+i
                and s['objects']['known'] and s['objects']['count']==0
                and (a['character'],a['style'],b['character'],b['style'])==(32,'modern',10,'classic')
                and a['facing_right'] and not b['facing_right'] and not a['y'] and not b['y']
                and a['super']==30000 and not a['hitstun'] and not a['blockstun'] and not b['blockstun']
                and a['input_relative']==a['input_absolute']==(256 if i in (1,2) else 0)
                and (i==0 or a["action_id"]==618)):
            return None
        out.append([a['action_id'],a['action_frame'] if i else 0,a['hitstop'],a['drive'],a['hp'],
                    b['action_id'],b['action_frame'] if b['action_id']!=4 else 0,b['hitstop'],b['hitstun'],
                    b['hp'],b['drive'],b['x']-a['x'],b['input_relative']])
    return out


def compile_files(root,build):
    if not (root/'cancels').exists():
        return []
    if __package__:
        from .cancel_windows import analyze, group
    else:
        from cancel_windows import analyze, group
    from pathlib import Path
    version=hashlib.sha256(Path(__file__).with_name('cancel_windows.py').read_bytes()).hexdigest()
    rows=[]
    captures={}
    for path in sorted((root/'cancels').glob('cancel-window-*.json')):
        raw=path.read_bytes()
        sha=hashlib.sha256(raw).hexdigest()
        cache=root/'cancel-cache'/version/(sha+'.json')
        if cache.exists():
            row=json.loads(cache.read_bytes())
            if row.get('rejected') or row['sha256']!=sha:
                continue
        else:
            try:
                row=analyze(raw)
            except ValueError:
                continue
        if row['build']==build and row['press']==24 and row['pose']==4 and row['own']==11:
            rows.append(row)
            captures[sha]=path
    lessons=[]
    for g in group(rows):
        if g['status']!='repeated':
            continue
        r=g['results'][0]
        if (not r['direct'] or not r['super_damage'] or r['first_guard'] or not r['damage']
                or r['damage'][-1][0]>=24 or r['damage'][-1][2]!=265):
            continue
        traces=[]
        waits=set()
        for source in r['sources']:
            data=json.loads(captures[source].read_bytes())
            base=data['summary']['start']-2
            waits.add(data['trial']['wait'])
            traces.append(signature(data['frames'][base:base+24]))
        if len(waits)<3 or not traces[0] or any(t!=traces[0] for t in traces):
            continue
        lessons.append(dict(build=build,frame=r['transition'][0],sources=r['sources'],
                            trace=traces[0],damage=[e[1] for e in r['damage']]))
    return lessons
