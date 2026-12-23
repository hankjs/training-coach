"""Summarize continuous training observations separately from actual CPU matches."""
import argparse
import json
from pathlib import Path

if __package__:
    from .motion_index import samples,require
    from .evidence_store import digest,encode,save
    from .battle_index import observations
else:
    from motion_index import samples,require
    from evidence_store import digest,encode,save
    from battle_index import observations


def summarize(data,build):
    frames=data['frames']
    require(data['trial']['kind']=='passive' and len(frames)==600,'bad observation length')
    require(frames[0]['players'][1]['character']==10,'wrong opponent')
    # Apply the same build, training context, identity and continuity checks as the motion index.
    for _ in samples(data,build,'passive'):
        pass
    timeline=[]
    changes=[]
    for i,s in enumerate(frames):
        a,b=s['players']
        require(not s['paused'] and a['input_absolute']==0,'not passive')
        pair=[dict(p,state=p['state_name'],loss=max(0,timeline[-1][j]['hp']-p['hp']) if i else 0)
              for j,p in enumerate(s['players'])]
        if i==0 or b['action_id']!=timeline[-1][1]['action_id']:
            changes.append(dict(idx=i,action=b['action_id'],frame=b['action_frame'],
                                distance=abs(b['x']-a['x']),drive=b['drive'],super=b['super'],
                                target_action=a['action_id'],target_frame=a['action_frame']))
        timeline.append(pair)
    events=[dict(idx=i,target=j,kind=k,damage=timeline[i][j-1]['loss'],trade_candidate=trade)
            for i,j,k,trade in observations(timeline)]
    return dict(start=frames[0]['source_frame'],battle=frames[0]['battle_instance'],
                frames=len(frames),transitions=changes,contacts=events)


def run(root):
    build=json.loads((root/'derived/roster.json').read_bytes())['build']
    clips=[]
    for path in sorted((root/'raw').glob('passive-*.json')):
        raw=path.read_bytes()
        info=json.loads((root/'qa'/(path.stem+'.meta.json')).read_bytes())
        screen=root/'qa/screenshots'/info['screen']
        require(info['sha']==digest(raw) and info['screen_sha']==digest(screen.read_bytes()),'evidence changed')
        clip=summarize(json.loads(raw),build)
        require(not any(c['battle']==clip['battle'] and abs(c['start']-clip['start'])<600 for c in clips),
                'overlapping clips')
        clips.append(dict(file=path.name,**info,**clip))
    save(root/'derived/passive-audit.json',encode(dict(build=build,clips=clips,complete_matches=0,
        scope='Training only. CPU level from menu screenshot. Passive opponent, no win-rate inference.')).encode())
    print(len(clips),sum(c['frames'] for c in clips),sum(len(c['contacts']) for c in clips))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
