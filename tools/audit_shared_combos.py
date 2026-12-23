"""Audit whole local SFStats reports for move identity only, independent of player quotas."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from hashlib import sha256
import csv
import io
import json
from pathlib import Path
import sqlite3

from . import shared_combos as sc
from .archive_io import save
from .ranked_store import SFSTATS_CHARACTERS, import_bytes, read_local, consensus, participant_orders


def scan(record):
    rid,path,digest,raw_info,mode_ok = record
    info = json.loads(raw_info)
    payload = read_local(Path(path))
    if sha256(payload).hexdigest()!=digest:
        raise ValueError('changed report '+rid)
    doc = import_bytes(payload)
    if doc['identity']['replay_id']!=rid:
        raise ValueError('wrong report '+rid)
    obs = doc['observations']
    combos = obs['combos']['source'] or []
    stats = Counter(reports=1,raw=len(combos))
    if not info['source_complete'] or info.get('conflicting_source_hashes'):
        stats.update(incomplete=1,incomplete_combos=len(combos))
        return stats,Counter()
    stats['complete']=1
    if mode_ok!='ranked':
        stats[mode_ok]=1
        stats[mode_ok+'_combos']=len(combos)
        return stats,Counter()
    if info['character_ids']!=[p['source_character_id'] for p in doc['identity']['players']]:
        raise ValueError('wrong character '+rid)
    stats['ranked']=1
    stats['ranked_combos']=len(combos)
    stats['short']=sum(len(c['moves'])<2 for c in combos)
    actors = {}
    catalog = {}
    for p in doc['identity']['players']:
        cid = p['source_character_id']
        style = p['source_controls']
        if cid in SFSTATS_CHARACTERS and style in ('classic','modern'):
            actors[p['side']] = (SFSTATS_CHARACTERS[cid],style)
            catalog[str(cid)] = {'name':SFSTATS_CHARACTERS[cid]}
            stats[style]+=1
    counts=Counter(sc.sequences(obs,actors,catalog))
    stats['checked']=sum(counts.values())
    return stats,counts


def eligibility(info,metadata):
    if consensus(m['battle_type_id'] for m in metadata)!=1:
        return 'other_mode'
    if (consensus(m['round_count'] for m in metadata)!=info['source_round_count']
            or not any([p[1] for p in order]==info['character_ids'] for order in participant_orders(metadata))):
        return 'unmatched'
    return 'ranked'


def report_jobs(root):
    with closing(sqlite3.connect((root/'ranked.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        rows=db.execute('''SELECT replay_id,path,source_sha256,row_json FROM reports
            JOIN sources ON source_sha256=sha256 ORDER BY replay_id''').fetchall()
        if not rows or len(rows)!=db.execute('SELECT COUNT(*) FROM reports').fetchone()[0]:
            raise ValueError('missing sources')
        meta=defaultdict(list)
        valid=set()
        paths=dict(db.execute('SELECT sha256,path FROM sources'))
        complete={rid for rid,_,_,info in rows if json.loads(info)['source_complete']}
        for rid,h,source in db.execute('SELECT replay_id,source_sha256,row_json FROM metadata'):
            if rid not in complete:
                continue
            if h not in valid:
                if sha256(read_local(Path(paths[h]))).hexdigest()!=h:
                    raise ValueError('metadata changed')
                valid.add(h)
            meta[rid].append(json.loads(source))
    jobs=[]
    seen=set()
    for row in rows:
        info=json.loads(row[3])
        scope=eligibility(info,meta[row[0]])
        if info['source_complete'] and scope=='ranked':
            track=info['source_track_sha256']
            if track in seen:
                raise ValueError('duplicate ranked timeline')
            seen.add(track)
        jobs.append((*row,scope))
    return jobs


def audit(root,workers):
    jobs=report_jobs(root)
    stats,counts=Counter(),Counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n,(part,events) in enumerate(pool.map(scan,jobs,chunksize=5),1):
            stats.update(part)
            counts.update(events)
            if n%500==0:
                print(n,flush=True)
    digest=sha256(json.dumps([(rid,h,info,scope) for rid,_,h,info,scope in jobs]).encode()).hexdigest()
    return dict(snapshot=digest,stats=dict(sorted(stats.items())),
                counts=[[i,ids,s,n] for (i,ids,s),n in sorted(counts.items())])


def export_tables(folder,catalog,counts,found,candidates):
    """Public aggregates only. Never export source identifiers or raw inputs."""
    folder.mkdir(parents=True,exist_ok=True)

    def write(name,head,rows):
        out=io.StringIO()
        csv.writer(out).writerows([head,*rows])
        save(folder/name,out.getvalue().encode('utf-8-sig'))

    def character(cid):
        return catalog.get(str(cid),{}).get('name',SFSTATS_CHARACTERS.get(cid,str(cid)))

    routes=[]
    summary=defaultdict(Counter)
    for cid,ids in sorted({(i,seq) for i,seq,_ in counts}):
        info=found.get((cid,ids),{})
        moves=catalog.get(str(cid),{}).get('actions',{})
        labels=[sc.compact(moves.get(str(i),{}).get('classic')) or '?' for i in ids]
        guide=info.get('guide') or {}
        official=info.get('official') or {}
        classic,modern=counts[cid,ids,'classic'],counts[cid,ids,'modern']
        evidence=[label for ok,label in [(classic and modern,'双操作排位'),(official,'官网双表'),(guide,'现代攻略')] if ok]
        if info:
            status='整套通用' if info['shared'] else '仅片段'
        else:
            status='缺动作映射' if '?' in labels else '缺对照证据'
        total=summary[cid]
        total['classic']+=classic
        total['modern']+=modern
        total[status]+=1
        motions=[moves.get(str(i),{}).get('motion') or moves.get(str(i),{}).get('modern') or '?' for i in ids]
        routes.append([character(cid),status,' / '.join(map(str,ids)),' '.join(labels),
                       guide.get('modern',official.get('modern','')),' / '.join(motions) if info else '',classic,modern,'、'.join(evidence),
                       official.get('name',''),guide.get('note',''),guide.get('url',''),official.get('url','')])
    head=['角色','标记','动作号','经典记法','官网或攻略现代映射','逐招参考（非执行输入）','经典次数','现代次数','证据','官网招式','攻略条件','攻略','官网']
    write('全部序列.csv',head,routes)
    write('通用与片段.csv',head,[r for r in routes if r[1] in ('整套通用','仅片段')])
    keys=['整套通用','仅片段','缺动作映射','缺对照证据']
    write('角色覆盖.csv',['角色','经典次数','现代次数',*keys],
          [[character(i),*[summary[i][key] for key in ['classic','modern',*keys]]]
           for i in sorted(set(SFSTATS_CHARACTERS)|set(summary))])
    tags={'shared':'整套通用','shared_segment':'仅片段',None:'未标记'}
    write('执行候选.csv',['角色','操作','起手动作号','续招动作号','续招输入','原配额样本数','标记'],
          [[character(cid),style,a,b,cmd,n,tags[tag]] for cid,style,a,b,cmd,n,tag in candidates])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    result=audit(args.root,args.workers)
    print(result['stats'])
    save(args.out,(json.dumps(result,ensure_ascii=False)+'\n').encode())
