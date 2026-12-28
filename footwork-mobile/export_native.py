"""Lossless projection of indexed local collision captures. No role inference."""
import gzip,json,sqlite3,sys
from pathlib import Path
from itertools import groupby

out=Path('public/native')
out.mkdir(exist_ok=True)
source=Path(sys.argv[1]).resolve()
db=sqlite3.connect(source.as_uri()+'?mode=ro&immutable=1',uri=True)
pack=json.loads(Path('../reframework/data/FootworkCoach/knowledge_pack.json').read_text())
names={int(c['character_id']):c['name'] for c in pack['curriculum']['characters'].values() if c['character_id']}
def encode(x):
    return json.dumps(x,separators=(',',':'),ensure_ascii=False).encode()
shapes={k:json.loads(v) for k,v in db.execute('select id,rects from shapes')}
index={}
out.joinpath('shapes.json').write_bytes(encode(shapes))
count=missing=0
for op, in db.execute('select distinct opponent from captures order by opponent'):
    clips=[]
    with (out/(str(op)+'.bin')).open('wb') as file:
        for cid,kind,n,sha,build in db.execute('select id,kind,frames,sha,build from captures where opponent=? order by id',(op,)):
            assert build=='steam-build:26450656'
            frames=[]
            labels=[]
            ids=[set(),set()]
            rows=db.execute('''select idx,side,source_frame,movement,character,
                x,y,right_facing,action,action_frame,hurt,strike,hp,hitstop,hitstun,blockstun,input_relative,drive,super
                from samples where capture=? order by idx,side''',(cid,))
            for i,parts in groupby(rows,lambda r:r[0]):
                a,b=parts
                assert i==len(frames) and a[1]==1 and b[1]==2 and a[2]==b[2] and a[4]==32 and b[4]==op
                if frames:assert a[2]==frames[-1][0]+1
                for j,p in enumerate([a,b]):
                    if p[10] is None or p[11] is None:missing+=1
                    if p[8]>=480:ids[j].add(p[8])
                frames.append([a[2],a[5:],b[5:]])
                labels.append(b[3])
            assert len(frames)==n
            count+=n
            pos=file.tell()
            file.write(gzip.compress(encode(frames),compresslevel=3,mtime=0))
            segments=[]
            start=0
            for label,group in groupby(labels):
                end=start+len(list(group))
                if label not in (None,'起点','待机','结束','拉开距离'):
                    segments.append([label,start,end-1])
                start=end
            clips.append([cid,kind,pos,file.tell(),n,segments,*map(sorted,ids),sha])
    index[names[op]]=[op,clips]
    print(names[op],len(clips),flush=True)
out.joinpath('index.json').write_bytes(encode(index))
print('frames',count,'incomplete players',missing)
