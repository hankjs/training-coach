"""Offline preflight. Official rows, executable input sequences and observed trials have different denominators."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import re

from . import training_capture as capture
from .archive_io import digest, encode
from .official_frames import _safe_cell
from .official_normal_check import _index
from .official_routes import BUTTONS, blocked_reason, command, routes
from .training_batch import DEFAULT, schedule, verified

PREFIXES = {'站立':'','蹲下':'2+','后下':'1+','前下':'3+','后':'4+','前':'6+',
            '后跳':'j7-','垂直跳':'j8-','前跳':'j9-'}
STYLES = {'classic':'经典','modern':'现代'}


def sequence(steps):
    return tuple(tuple(step) for step in steps)


def reason(row,source):
    blocked=blocked_reason(row)
    if blocked:
        return blocked
    if not row.get('has_input',True):
        return '未列输入'
    text=source['command']
    if 'AUTO' in text:
        return 'AUTO 未核验'
    if '>' in text:
        return '派生或连段'
    if 'Hold' in text or '[连打]' in text:
        return '持续按键或连打'
    if row.get('conditions') or source.get('conditions'):
        return '前置条件或状态'
    if not source.get('tokens'):
        return '未列输入'
    return '未支持的输入格式'


def receipts(qa,build,*,only_basics=False,hashes=None,pairs=None):
    """Read only committed groups. Recheck original bytes, input and clock before counting."""
    observed=defaultdict(set)
    if qa is None:
        return observed
    if not (qa/'training-batch').is_dir() and not (qa/'training-routes').is_dir():
        raise ValueError('expected a QA directory with training-batch or training-routes')
    for kind in ('training-batch','training-routes'):
        if only_basics and kind!='training-batch':
            continue
        for f in sorted((qa/kind).glob('*.json')):
            if not re.fullmatch('[a-f0-9]{64}',f.stem):
                continue
            report=json.loads(f.read_bytes())
            cid,style,opponent,other=report['pair']
            if pairs is not None and (cid,style,opponent,other) not in pairs:
                continue
            trials=[]
            for r in report['rows']:
                path=Path(r['file']).resolve()
                if not path.is_relative_to((qa/kind/'raw').resolve()):
                    raise ValueError('unexpected capture location')
                trials.append(json.loads(gzip.decompress(path.read_bytes()))['trial'])
            if report['build']!=build or not trials:
                raise ValueError('unexpected build or empty receipt '+str(f))
            options=({'masks':[t['command'][0][0] for t in trials]} if kind=='training-batch'
                     else {'routes':[t['route'] for t in trials]})
            recipe=capture.plan(cid,style,1,opponent,other,build,tail=trials[0]['tail'],**options)
            if f.stem!=digest(encode(recipe).encode()):
                raise ValueError('recipe digest mismatch '+str(f))
            verified(report,recipe)
            if hashes is not None:
                hashes.update(r['sha256'] for r in report['rows'])
            for t in recipe['trials']:
                observed[cid,style,kind].add((sequence(t['command']),t['tail'],opponent,other))
    return observed


def audit(data,config,build,observed):
    pages,_=_index(data)
    required={(c['id'],s) for c in config['characters'] for s in STYLES}
    if set(pages)!=required:
        raise ValueError(f'roster and pages differ: {sorted(set(pages)^required)}')
    expanded=routes(data)['routes']
    _,normal=schedule(config,build)
    _,extended=schedule(config,build,routes=expanded)
    planned=defaultdict(dict)
    seen=defaultdict(set)
    for kind,jobs in [('training-batch',normal),('training-routes',extended)]:
        for args,recipe in jobs:
            key=args['character'],args['style'],kind
            for t in recipe['trials']:
                seq=sequence(t['command'])
                if seq in planned[key]:
                    raise ValueError(f'duplicate physical input {key} {seq}')
                planned[key][seq]=t.get('route')
                if (seq,t['tail'],*recipe['pair'][2:]) in observed.get(key,()):
                    seen[key].add(seq)
    links=defaultdict(list)
    shared=set()
    for r in expanded:
        key=r['character'],r['style'],'training-routes'
        if planned[key].get(sequence(r['steps']))!=r['label']:
            raise ValueError('planned input differs from source expansion')
        if len(r['sources'])>1:
            shared.add((r['character'],r['style'],r['label']))
        for ref in r['sources']:
            links[ref['source_sha256'],ref['row'],ref['field']].append(r['label'])
    summary=[]
    directions=[]
    details=[]
    groups=defaultdict(Counter)
    for r in data['rows']:
        cid,style=r['character_id'],r['style']
        branches=[('primary',r)]+([('alternate',r['alternate'])] if r.get('alternate') else [])
        matched=0
        labels=[]
        gaps=[]
        for field,source in branches:
            linked=links[r['source_sha256'],r['row'],field]
            if linked:
                matched+=1
                labels.extend(linked)
            else:
                gaps.append(('主' if field=='primary' else '备')+' '+reason(r,source))
        status='无候选' if not matched else '仅部分有候选' if matched<len(branches) else '各分支有候选'
        groups[cid,style][status]+=1
        details.append(dict(ID=cid,角色=pages[cid,style]['character'],操作=STYLES[style],分类=r['category'],
                            行=r['row'],招式=r['name'],主输入=r['command'],备选=(r.get('alternate') or {}).get('command',''),
                            输入分支=status,多来源共用=' | '.join(l for l in labels if (cid,style,l) in shared),候选标签=' | '.join(labels),缺口=' | '.join(gaps),来源=r['source_sha256']))
    for c in config['characters']:
        for style in STYLES:
            cid=c['id']
            key=cid,style
            base=(*key,'training-batch')
            extra=(*key,'training-routes')
            identity=dict(ID=cid,角色=c['name'],操作=STYLES[style])
            buttons=BUTTONS if style=='classic' else ('L','M','H')
            for title,prefix in PREFIXES.items():
                wanted={sequence(command(style,prefix+b)):prefix+b for b in buttons}
                directions.append(dict(identity,场景=title,应测=len(wanted),
                    基础计划=len(wanted.keys()&planned[base].keys()),扩展计划=len(wanted.keys()&planned[extra].keys()),
                    已核输入=len(wanted.keys()&(seen[base]|seen[extra])),
                    扩展漏项=' '.join(label for seq,label in wanted.items() if seq not in planned[extra]),
                    未核输入=' '.join(label for seq,label in wanted.items() if seq not in seen[base]|seen[extra])))
            summary.append(dict(identity,官网行数=pages[key]['row_count'],
                         **{s:groups[key][s] for s in ('各分支有候选','仅部分有候选','无候选')},
                         基础计划=len(planned[base]),基础已核=len(seen[base]),
                         扩展计划=len(planned[extra]),扩展已核=len(seen[extra]),
                         两计划重合=len(planned[base].keys()&planned[extra].keys())))
    totals={k:sum(r[k] for r in summary) for k in list(summary[0])[3:]}
    totals.update({f'九方向{k}':sum(r[k] for r in directions) for k in ('应测','基础计划','扩展计划','已核输入')})
    totals.update(无官网来源探测=sum(not r['sources'] for r in expanded),共用指令数=len(shared),
                  表内主备字段数=sum(1+bool(r.get('alternate')) for r in data['rows']),有候选字段数=sum(bool(v) for v in links.values()))
    return dict(build=build,official_build_verified=False,checked_at=datetime.now(timezone.utc).isoformat(),totals=totals,
                characters=summary,directions=directions,official=details)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('official',type=Path)
    p.add_argument('--config',type=Path,default=DEFAULT)
    p.add_argument('--build')
    p.add_argument('--qa',type=Path,help='optional build-specific qa directory')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--require-all-branches',action='store_true')
    a=p.parse_args(argv)
    hashes=set()
    build=a.build or capture.BUILD
    data=audit(json.loads(a.official.read_bytes()),json.loads(a.config.read_bytes()),build,
               receipts(a.qa,build,hashes=hashes))
    if a.qa:
        data['verified_sha256']=sorted(hashes)
    else:
        data['build']=a.build
    data['receipts_checked']=a.qa is not None
    if not a.qa:
        for records in (data['characters'],data['directions'],[data['totals']]):
            for row in records:
                for key in row:
                    if '已核' in key or '未核' in key:
                        row[key]=None
    a.out.mkdir(parents=True,exist_ok=True)
    for field in ('characters','directions','official'):
        rows=data[field]
        with (a.out/(field+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f)
            writer.writerow(rows[0])
            for row in rows:
                writer.writerow(map(_safe_cell,row.values()))
    (a.out/'coverage.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    totals=data['totals']
    print(json.dumps(totals,ensure_ascii=False))
    if totals['九方向应测']!=totals['九方向扩展计划'] or (a.require_all_branches and totals['各分支有候选']!=totals['官网行数']):
        raise SystemExit(1)


if __name__=='__main__':
    main()
