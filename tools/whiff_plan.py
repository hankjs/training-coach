"""Project candidate responses onto measured unanswered sweeps, never live advice."""
import argparse
import json
from pathlib import Path
if __package__:
    from .evidence_store import encode, digest, save
    from .reach_model import overlap_distances, union
else:
    from evidence_store import encode, digest, save
    from reach_model import overlap_distances, union


def project(frames, start, end, move):
    """Project only until the opponent exits. Coordinates relative to the cue."""
    a,b=frames[start]['players']
    distance=b['x']-a['x']
    checks=[]
    unknown=False
    for elapsed,boxes in move['sweep']:
        if start+elapsed>=end:
            break
        other=frames[start+elapsed]['players'][1]
        target=other.get('boxes')
        windows=None
        if target and target['complete'] and not target['errors'] and target.get('hurt'):
            hurts=[(h['left']-b['x'],h['right']-b['x'],h['bottom']-a['y'],h['top']-a['y'])
                   for h in target['hurt']]
            windows=overlap_distances(boxes,hurts)
        else:
            unknown=True
        checks.append(dict(elapsed=elapsed,intervals=windows,action=other['action_id'],
                           frame=other['action_frame'],dx=other['x']-b['x']))
    first=next((x['elapsed'] for x in checks if any(lo<=distance<=hi for lo,hi in x['intervals'] or [])),None)
    return dict(action=move['action'],mask=move['mask'],checks=checks,first_overlap=first,
                intervals=union(w for x in checks for w in x['intervals'] or []),unknown=unknown)


def run(root):
    out=root/'derived'
    audit=json.loads((out/'whiff-trials.json').read_bytes())
    moves=json.loads((out/'lesson_profiles.json').read_bytes())['reach']
    key=digest(Path(__file__).read_bytes()+Path(__file__).with_name('reach_model.py').read_bytes()+encode(moves).encode())
    cache=root/'whiff-plans'/key
    cache.mkdir(parents=True,exist_ok=True)
    rows=[]
    for r in audit['trials']:
        if r['result']!='unanswered' or not r['exit_frame']:
            continue
        raw=(root/'raw'/Path(r['file']).name).read_bytes()
        if digest(raw)!=r['sha256']:
            raise ValueError('changed capture')
        file=cache/(r['sha256']+'.json')
        if file.exists():
            rows.extend(json.loads(file.read_bytes()))
            continue
        frames=json.loads(raw)['frames']
        attack=r['wait']+r['walk']+1
        end=attack+r['exit_frame']
        result=[]
        for t in range(max(r['active'])+1,r['exit_frame']):
            a,b=frames[attack+t]['players']
            result.append(dict(source=r['sha256'],opponent=r['opponent'],sweep=r['sweep'],walk=r['walk'],wait=r['wait'],
                               trigger=t,distance=b['x']-a['x'],until_exit=r['exit_frame']-t,
                               candidates=[project(frames,attack+t,end,m) for m in moves if m['build']==audit['build']]))
        save(file,encode(result).encode(),True)
        rows.extend(result)
    save(out/'whiff-plan.json',encode(dict(build=audit['build'],version=key,rows=rows,counter_verified=False,
         scope='unanswered movement before first projected contact, no push, no hitstop or branches')).encode())
    print(len(rows),'projected recovery frames')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive)
