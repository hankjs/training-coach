"""Compare the latest completed training QA runs across player slots and starting sides."""
import argparse
import json
from pathlib import Path

if __package__:
    from .evidence_store import save, encode, digest
    from .motion_index import require
else:
    from evidence_store import save, encode, digest
    from motion_index import require


def check(row):
    start, end, resume = row['start'], row['returned'], row['resumed']
    side = row['test']['side']
    x = start['x']
    require(side in (1,2) and x in (-1.5,1.5), 'unexpected player position')
    require(start['side']==side and start.get('right',x<0)==(x<0), 'wrong facing')
    require(start['paused'] and end['paused'] and end['restore']=='verified', 'not restored')
    for k in ('side','source','x','dx','y','a','af','b','bf','hp','hp1','super','mask','bmask'):
        require(start[k]==end[k], 'changed anchor '+k)
    hand = row['handoff']
    require(not resume['paused'] and resume['side']==side and hand['side']==side and
            hand['relative']==hand['absolute']==hand['mapped']==2 and
            hand['grade']=='native_pipeline_readback_observed', 'unverified input')
    primary = row['demo'][0]
    require(primary['opponent_character']==10 and primary['complete'] and primary['expected_route_observed']
            and primary['contact']=='hit' and not primary['losses_truncated'], 'incomplete demo')
    return dict(commands=row['commands'],actions=primary['actions'], distance=start['dx'],
                timing=primary['first_action_after_frames'],
                losses=[[e['elapsed'],e['amount']] for e in primary['opponent_hp_losses']],
                received=[[e['elapsed'],e['amount']] for e in primary['own_hp_losses'] or []])


def run(root):
    build=json.loads((root/'derived/roster.json').read_bytes())['build']
    report={}
    for topic in ('air','dash','impact'):
        latest={}
        for path in sorted((root/'qa').glob('topic-'+topic+'30-*.json')):
            row=json.loads(path.read_bytes())
            side=row['test'].get('side')
            if row['build']!=build or not side or row['test']['topic']!=topic:
                continue
            latest[str(side)+('L' if row['start']['x']<0 else 'R')]=(row,path)
        require(set(latest)=={'1L','1R','2L','2R'},topic+' missing player positions')
        observations={k:check(row) for k,(row,path) in latest.items()}
        require(all(v==observations['1L'] for v in observations.values()),str(observations))
        report[topic]=dict(result=observations['1L'],sources={k:dict(file=p.name,sha=digest(p.read_bytes()))
                           for k,(_,p) in latest.items()})
    save(root/'derived/side-audit.json',encode(dict(build=build,topics=report,
        scope='Ingrid modern vs Ken classic. Start positions only. No cross-up or replay takeover claim.')).encode())
    print({k:r['result'] for k,r in report.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
