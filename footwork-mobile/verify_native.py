"""Round-trip every exported row against the read-only capture index."""
import gzip,json,sqlite3,sys
from pathlib import Path
root=Path('public/native')
db=sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?immutable=1&mode=ro',uri=True)
shapes=json.loads((root/'shapes.json').read_bytes())
assert shapes=={str(k):json.loads(v) for k,v in db.execute('select id,rects from shapes')}
seen=set()
total=0
for name,(op,clips) in json.loads((root/'index.json').read_bytes()).items():
    data=(root/f'{op}.bin').read_bytes()
    for cid,kind,l,r,n,segments,a,b,sha in clips:
        assert cid not in seen
        seen.add(cid)
        assert (kind,n,op,sha)==db.execute('select kind,frames,opponent,sha from captures where id=?',(cid,)).fetchone()
        track=json.loads(gzip.decompress(data[l:r]))
        assert len(track)==n
        count=0
        for i,side,f,*fields in db.execute('''select idx,side,source_frame,x,y,right_facing,action,action_frame,hurt,strike,hp,
        hitstop,hitstun,blockstun,input_relative,drive,super from samples where capture=? order by idx,side''',(cid,)):
            assert f==track[i][0]==track[0][0]+i and fields==track[i][side],(cid,i,side)
            assert all(str(k) in shapes for k in fields[5:7])
            count+=1
        assert count==2*n
        total+=n
assert len(seen)==db.execute('select count(*) from captures').fetchone()[0]
print(len(seen),total,len(shapes))
