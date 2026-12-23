"""Project calibrated moves through actual post-block hurtboxes until recovery."""
import argparse
import csv
import io
import json
from collections import defaultdict
from pathlib import Path

if __package__:
    from .whiff_plan import project, encode, digest, save
else:
    from whiff_plan import project, encode, digest, save


def run(root):
    out=root/'derived'
    audit=json.loads((out/'block-trials.json').read_bytes())
    roster=json.loads((out/'roster.json').read_bytes())
    moves=json.loads((out/'lesson_profiles.json').read_bytes())['reach']
    version=digest(b''.join(Path(__file__).with_name(name).read_bytes() for name in
                          ('block_plan.py','whiff_plan.py','reach_model.py'))+encode(moves).encode())
    cache=root/'block-plans'/version
    cache.mkdir(parents=True,exist_ok=True)
    profiles={sha:pid for pid,hashes in audit['accepted'].items() for sha in hashes}
    responses=defaultdict(list)
    for r in audit['trials']:
        for control in r.get('controls',[]):
            responses[control,r['reply']].append(r)
    rows=[]
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(['版本','对手','扫腿动作','出招间距','防御结束间距','对照恢复帧','英格丽德动作','输入','最早相交帧',
                '推算','实测','本机课题','对照 SHA256','出手记录 SHA256'])
    reused=0
    for r in audit['trials']:
        if r['result']!='control' or not r['exit_frame']:
            continue
        raw=(root/'raw'/Path(r['file']).name).read_bytes()
        if digest(raw)!=r['sha256']:
            raise ValueError('changed control')
        file=cache/(digest(encode(r).encode())+'.json')
        if file.exists():
            candidates=json.loads(file.read_bytes())
            reused+=1
        else:
            frames=json.loads(raw)['frames']
            start=r['trigger']
            candidates=[project(frames,start,start+r['exit_frame'],m) for m in moves if m['build']==audit['build']]
            save(file,encode(candidates).encode(),True)
        for m in candidates:
            matched=responses[r['sha256'],m['mask']]
            m['tests']=[t['sha256'] for t in matched]
            m['profiles']=sorted({profiles[s] for s in m['tests'] if s in profiles})
            m['results']=sorted({t['result'] for t in matched})
            m['projection']=('unknown' if m['unknown'] else 'too_slow' if not m['checks']
                             else 'overlap' if m['first_overlap'] is not None else 'separated')
            label=dict(unknown='框不全',too_slow='最早攻击帧不早于对照恢复',overlap='可能相交',separated='窗口内未相交')
            result=dict(early='对照恢复前命中',late='偏晚',miss='挥空',unknown='对照未匹配')
            w.writerow([audit['build'],roster['characters'][str(r['opponent'])]['name'],r['sweep'],r['start_distance'],
                        r['distance'],r['exit_frame'],m['action'],next(x['command'] for x in moves if x['action']==m['action']),
                        m['first_overlap'],label[m['projection']],' / '.join(result[k] for k in m['results']) or '未测',
                        '|'.join(m['profiles']),r['sha256'],'|'.join(m['tests'])])
        rows.append(dict(source=r['sha256'],opponent=r['opponent'],sweep=r['sweep'],trigger=r['trigger'],
                         distance=r['distance'],until_exit=r['exit_frame'],candidates=candidates))
    save(out/'block-plan.json',encode(dict(build=audit['build'],version=version,rows=rows,counter_verified=False,
         scope='passive controls before recovery, no push or branches, not a validated punish')).encode())
    save(out/'block-plan.csv',stream.getvalue().encode('utf-8-sig'))
    print(len(rows),'post-block controls,',reused,'cached')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive)
