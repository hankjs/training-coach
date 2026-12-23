"""Audit prediction errors against contemporaneous, post-update boxes."""
import argparse
import json
from pathlib import Path

if __package__:
    from .evidence_store import digest, encode, save
else:
    from evidence_store import digest, encode, save


def overlap(a,b):
    width=min(a['right'],b['right'])-max(a['left'],b['left'])
    height=min(a['top'],b['top'])-max(a['bottom'],b['bottom'])
    if min(width,height)<0:
        return None
    return dict(width=width,height=height,edge_only=min(width,height)==0)


def inspect(data):
    t=data['trial']
    start=t['walk']+t['wait']+1
    frames=data['frames']
    snapshots=[]
    for i,row in enumerate(frames[start:],1):
        a,b=row['players']
        strikes=a['boxes']
        hurts=b['boxes']
        loss=frames[start+i-2]['players'][1]['hp']-b['hp']
        if strikes.get('strike') or loss>0:
            complete=all(v.get('complete') and not v.get('errors') for v in (strikes,hurts))
            pairs=[]
            if complete:
                for u,x in enumerate(strikes.get('strike') or []):
                    for v,y in enumerate(hurts.get('hurt') or []):
                        delta=overlap(x,y)
                        if delta:
                            pairs.append(dict(strike=u,hurt=v,**delta))
            snapshots.append(dict(elapsed=i,source=row['source_frame'],own=a['action_id'],target=b['action_id'],
                                  own_frame=a['action_frame'],target_frame=b['action_frame'],hp_loss=loss,
                                  intersections=pairs if complete else None))
        if loss>0:
            break
    return snapshots


def audit(root):
    out=root/'derived'
    replay=json.loads((out/'adviser-replay.json').read_bytes())
    report=json.loads((out/'spacing-audit.json').read_bytes())
    by_sha={r['sha256']:r['file'] for group in [*report['accepted'].values(),
            *[p['trials'] for p in report['pending']]] for r in group}
    version=digest(Path(__file__).read_bytes())
    cache=root/'contact-cache'/version
    cache.mkdir(exist_ok=True,parents=True)
    differences=[]
    for row in replay['records']:
        if not row['projection_known'] or row['projected_contact']==row['contact']:
            continue
        sha=row['sha256']
        name=by_sha[sha]
        if Path(name).name!=name:
            raise ValueError('not a filename')
        raw=(root/'raw'/name).read_bytes()
        if digest(raw)!=sha:
            raise ValueError('changed trace')
        path=cache/(sha+'.json')
        if not path.exists():
            save(path,encode(inspect(json.loads(raw))).encode(),True)
        snapshots=json.loads(path.read_bytes())
        differences.append(dict(**row,file=name,frames=snapshots))
    result=dict(version=version,replay_version=replay['version'],counter_verified=False,
                scope='post-update samples through first HP loss, contact-frame pose may already reflect damage',
                differences=differences)
    save(out/'contact-audit.json',(encode(result)+'\n').encode())
    print(len(differences),'differences,',sum(not r['hit'] and any(f['intersections'] for f in r['frames'])
                                               for r in differences),'whiffs with observed overlap')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    audit(parser.parse_args().root)
