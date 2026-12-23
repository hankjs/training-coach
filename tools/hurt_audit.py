"""Compare observed P2 hurt rectangles to native frame spans, separating all FAB styles."""
import argparse
import csv
import io
import json
import sqlite3
from collections import Counter,defaultdict
from pathlib import Path
if __package__:
    from .motion_index import SCALE,require
    from .evidence_store import save,encode
else:
    from motion_index import SCALE,require
    from evidence_store import save,encode


def compare(frame,boxes,spans):
    if boxes is None:
        return 'unknown_live'
    if not boxes:
        return 'empty_live'
    active=[shape for lo,end,shape in spans if lo<=frame<end]
    if not active:
        return 'outside'
    if len(active)!=1 or active[0] is None:
        return 'unknown_native'
    return 'same' if boxes==active[0] else 'different'


def run(root):
    out=root/'derived'
    def read(name):
        return json.loads((out/(name+'.json')).read_bytes())
    roster,meta,geometry=map(read,['roster','motion-index','geometry'])
    require(meta['build']==geometry['build']==roster['build'] and meta['scale']==SCALE,'archive mismatch')
    db=sqlite3.connect((root/meta['file']).as_uri()+'?mode=ro',uri=True)
    native=sqlite3.connect((root/geometry['file']).as_uri()+'?mode=ro',uri=True)
    defs=sqlite3.connect((root/'evidence.sqlite3').as_uri()+'?mode=ro',uri=True)
    def shapes(conn,factor):
        return {i:tuple(sorted({tuple(v*factor for v in b[:4]) for b in json.loads(payload)}))
                for i,payload in conn.execute('SELECT id,'+('rects' if conn==db else 'boxes')+' FROM shapes')}
    actual=shapes(db,1)
    expected=shapes(native,SCALE//100)
    index=defaultdict(list)
    for sha,action,lo,hi,shape in native.execute("SELECT sha,action,lo,end_exclusive,shape FROM frames WHERE role='hurt'"):
        # The original geometry cache mirrors the defending side. Undo that
        # reflection so both observations and references face right.
        boxes=expected.get(shape)
        if boxes:
            boxes=tuple(sorted((-r,-l,b,t) for l,r,b,t in boxes))
        index[sha,action].append((lo,hi,boxes))
    seen=defaultdict(list)
    for c,a,frame,hurt,n in db.execute("""SELECT character,action,action_frame,hurt,count(*) FROM samples
        WHERE side=2 GROUP BY character,action,action_frame,hurt"""):
        seen[str(c),a].append((frame,actual.get(hurt),n))
    listing=io.StringIO()
    w=csv.writer(listing)
    w.writerow(['版本','角色','角色编号','原生形态候选','动作','受击时间段','已读到的动作帧数','有形状的实测帧数',
                '同帧不同框形的帧数','框形一致样本','框形差异样本','实测无框','读取缺失','原生条件未知','时间段外',
                '尚缺框形的原生帧数','证据','原生来源 SHA256'])
    stats=Counter()
    for c,style,action,sha in defs.execute("""SELECT fighter,style,action,sha FROM actions
                    WHERE build=? ORDER BY CAST(fighter AS INTEGER),style,action""",(meta['build'],)):
        spans=index[sha,action]
        rows=seen[c,action]
        groups=defaultdict(set)
        counts=Counter()
        for frame,boxes,n in rows:
            if boxes:
                groups[frame].add(boxes)
            counts[compare(frame,boxes,spans)]+=n
        ambiguous=sum(len(v)>1 for v in groups.values())
        missing=sum(hi-lo-sum(lo<=f<hi and int(f)==f for f in groups) for lo,hi,_ in spans)
        reason=('共享定义，未推断归属' if c=='common' else '无实测动作帧' if not rows else
                '同帧多形状' if ambiguous else '有差异' if counts['different'] else
                '部分匹配' if counts['same'] else '无可比框形')
        stats[reason]+=1
        w.writerow([meta['build'],roster['characters'][c]['name'],c,style,action,len(spans),
                    len({f for f,b,n in rows}),len(groups),ambiguous,
                    *(counts[k] for k in ('same','different','empty_live','unknown_live','unknown_native','outside')),
                    missing,reason,sha])
    require(sum(stats.values())==roster['action_entries'],'inventory incomplete')
    db.close()
    native.close()
    defs.close()
    save(out/'hurt-audit.csv',listing.getvalue().encode('utf-8-sig'))
    save(out/'hurt-audit.json',encode(dict(build=meta['build'],counts=stats,
        scope='P2 action ID comparisons only. Runtime FAB style unconfirmed. No flags, immunity or hit inference.')).encode())
    print(stats)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
