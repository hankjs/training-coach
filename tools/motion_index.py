"""Index native collision snapshots in actor space. No advice, interpolation or hit prediction."""
import argparse
import csv
import io
import json
import sqlite3
from pathlib import Path
if __package__:
    from . import special_trials
    from .archive_io import digest,encode,save
else:
    import special_trials
    from archive_io import digest,encode,save

SCALE=6553600
# Relative to the controlled character. Release frames are part of each movement.
BLOCKS=[
    ('后走',[(8,32),(0,14)]),('前走',[(4,32),(0,14)]),('下蹲',[(2,32),(0,14)]),
    ('下后',[(10,16),(0,14)]),('下前',[(6,16),(0,14)]),
    ('原地跳',[(1,3),(0,80)]),('后跳',[(9,3),(0,80)]),('前跳',[(5,3),(0,80)]),
    ('后撤步',[(8,2),(0,2),(8,2),(0,41)]),('前冲',[(4,2),(0,2),(4,2),(0,42)])]


def require(condition,why):
    if not condition:
        raise ValueError(why)


def fixed(value):
    n=round(value*SCALE)
    require(abs(value*SCALE-n)<1e-4,'coordinate precision')
    return n


def relative_boxes(p,kind):
    boxes=p.get('boxes')
    if not boxes or not boxes.get('complete') or boxes.get('errors')!=0 or boxes.get('source')!='collision_infos':
        return None
    x,y=fixed(p['x']),fixed(p['y'])
    result=[]
    for b in boxes.get(kind) or []:
        l,r=fixed(b['left'])-x,fixed(b['right'])-x
        lo,hi=fixed(b['bottom'])-y,fixed(b['top'])-y
        require(l<r and lo<hi,'empty rectangle')
        if not p['facing_right']:
            l,r=-r,-l
        result.append((l,r,lo,hi,b.get('type_flag')))
    return tuple(sorted(result))


BUTTONS={'LP':16,'MP':32,'HP':64,'LK':128,'MK':256,'HK':512}


def normal_blocks(pose,isolated=None):
    require(pose in ('stand','crouch','jump'),'unknown normal stance')
    require(isolated in (None,256,512),'unknown isolated normal')
    result=[('拉开距离',[(8,120 if isolated else 42),(0,20)])]
    for key,mask in BUTTONS.items():
        if isolated and mask!=isolated:
            continue
        if pose=='jump':
            row=('j.'+key,[(1,3),(0,9),(mask,2),(0,86)])
        elif pose=='crouch':
            row=('2+'+key,[(2,7),(mask+2,2),(0,63)])
        else:
            row=(key,[(mask,2),(0,70)])
        result.append(row)
    return result


def schedule(t):
    require(t['kind'] in ('motion','normals') and t['wait'] in (16,33),'unknown recipe')
    blocks=[('待机',[(0,t['wait'])])]+(BLOCKS if t['kind']=='motion' else normal_blocks(t['pose'],t.get('isolated')))
    steps=[(k,n) for _,items in blocks for k,n in items]
    require(steps==[(r['relative_mask'],r['frames']) for r in t['steps']],'steps changed')
    result=[('起点',0,0)]
    for label,items in blocks:
        for i,k in enumerate(k for k,n in items for _ in range(n)):
            result.append((label,i,k))
    require(len(result)==t['total']+1,'length')
    return result+[('结束',i,0) for i in range(3)]


def samples(data,build,kind):
    frames=data['frames']
    root=frames[0]
    base=root['players']
    require(root['build_label']==build and root['battle_instance'] and base[0]['character']==32
            and base[0]['style']=='modern' and base[1]['style']=='classic','wrong pair or build')
    plan=None
    if kind in ('motion','normals'):
        require(kind==data['trial']['kind'],'filename mismatch')
        plan=schedule(data['trial'])
        require(len(plan)==len(frames) and data['summary']['status']=='completed'
                and [p['x'] for p in base]==[-1.5,1.5],'incomplete motion')
    prev=None
    for i,s in enumerate(frames):
        c=s['context']
        require(c['mode']==2 and c['training_verified'] is True and c['network_checked'] is True
                and c['network_battle'] is False and s['recording_playing'] is False,'not local')
        require(all(s[k]==root[k] for k in ('build_label','battle_instance','round','segment_key'))
                and s['source_frame']==root['source_frame']+i and s['frame']==root['frame']+i,'timeline')
        label,offset,expected=plan[i] if plan else (None,None,None)
        if plan:
            a,b=s['players']
            require(a['input_absolute']==0 and b['input_relative']==expected and s['paused']==(i==0)
                    and s['objects']['known'] and s['objects']['count']==0,'motion readback')
            if kind=='motion':
                require(all(p['hp']==base[j]['hp'] and p['hitstop']==p['hitstun']==p['blockstun']==0
                            for j,p in enumerate(s['players'])),'unexpected contact')
        for side,p in enumerate(s['players']):
            require((p['character'],p['style'])==(base[side]['character'],base[side]['style'])
                    and type(p['facing_right']) is bool,'identity')
            old=prev[side] if prev else None
            x,y=fixed(p['x']),fixed(p['y'])
            dx=x-fixed(old['x']) if old else None
            dy=y-fixed(old['y']) if old else None
            forward=dx if p['facing_right'] else -dx if dx is not None else None
            if old and old['facing_right']!=p['facing_right']:
                forward=None
            yield (i,side+1,s['source_frame'],label if side else None,offset if side else None,
                   p['character'],p['action_id'],p['action_frame'],p['state_name'],int(p['facing_right']),
                   x,y,dx,dy,forward,p['input_relative'],p['input_absolute'],p['hp'],
                   max(0,old['hp']-p['hp']) if old else None,p['drive'],p['super'],p['hitstop'],
                   p['hitstun'],p['blockstun'],relative_boxes(p,'hurt'),relative_boxes(p,'strike'))
        prev=s['players']


def schema(db):
    special_trials.schema(db)
    db.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS captures(id INTEGER PRIMARY KEY,sha TEXT UNIQUE,file TEXT,kind TEXT,
        build TEXT,opponent INTEGER,wait INTEGER,frames INTEGER);
    CREATE TABLE IF NOT EXISTS shapes(id INTEGER PRIMARY KEY,rects TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS samples(
        capture INTEGER REFERENCES captures(id) ON DELETE CASCADE,idx INTEGER,side INTEGER,source_frame INTEGER,
        movement TEXT,step_frame INTEGER,character INTEGER,action INTEGER,action_frame REAL,state TEXT,
        right_facing INTEGER,x INTEGER,y INTEGER,dx INTEGER,dy INTEGER,forward INTEGER,
        input_relative INTEGER,input_absolute INTEGER,hp INTEGER,loss INTEGER,drive INTEGER,super INTEGER,
        hitstop INTEGER,hitstun INTEGER,blockstun INTEGER,hurt INTEGER,strike INTEGER,
        PRIMARY KEY(capture,idx,side)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS by_action ON samples(character,side,action,action_frame);
    CREATE VIEW IF NOT EXISTS observed AS SELECT s.*,c.kind,c.sha,c.file,c.opponent,c.wait,
        h.rects AS hurt_local,t.rects AS strike_local FROM samples s JOIN captures c ON s.capture=c.id
        LEFT JOIN shapes h ON h.id=s.hurt LEFT JOIN shapes t ON t.id=s.strike;
    """)


def ingest(db,name,sha,kind,data,build,shapes):
    header=(sha,name,kind,build,data['frames'][0]['players'][1]['character'],data['trial'].get('wait'),len(data['frames']))
    cid=db.execute('INSERT INTO captures VALUES(NULL,?,?,?,?,?,?,?)',header).lastrowid
    def intern(rects):
        if rects is None:
            return None
        if rects not in shapes:
            shapes[rects]=db.execute('INSERT INTO shapes(rects) VALUES(?)',(encode(rects),)).lastrowid
        return shapes[rects]
    rows=((cid,*r[:-2],intern(r[-2]),intern(r[-1])) for r in samples(data,build,kind))
    db.executemany('INSERT INTO samples VALUES('+','.join('?'*27)+')',rows)
    if kind=='special':
        special_trials.record(db,cid,data)


def sources(root,read):
    expected={r['sha256'] for r in read('adviser-replay')['records']}
    for name in ('approach','impact','defense','block','whiff'):
        expected.update(r['sha256'] for r in read(name+'-trials')['trials'])
    for f in sorted((root/'raw').glob('*.json')):
        kind=f.name.split('-')[0]
        if kind not in ('motion','normals','special','air','dash','impact','block','counter','measure','defend'):
            continue
        raw=f.read_bytes()
        sha=digest(raw)
        if kind in ('motion','normals','special') or sha in expected:
            expected.discard(sha)
            yield f.name,sha,kind,raw
    require(not expected,'missing archived captures')


def summary(db,roster,folder):
    csvfile=io.StringIO()
    w=csv.writer(csvfile)
    w.writerow(['版本','角色编号','角色','输入段（含松开）','不同起点等待帧数','实录帧','缺框数据','空受击框',
                '主动向前位移帧','主动向后位移帧','上移帧','下移帧','受击框形状数','动作编号','状态','两次同帧数据分歧数','采集状态'])
    valid=partial=0
    rows=db.execute("""SELECT character,movement,count(distinct wait),count(*),sum(hurt is null),
        sum(hurt_local='[]'),sum(forward>0),sum(forward<0),sum(dy>0),sum(dy<0),count(distinct hurt),
        group_concat(distinct action),group_concat(distinct state) FROM observed WHERE side=2 AND kind='motion'
        GROUP BY character,movement""")
    groups={(c,m):row for c,m,*row in rows}
    differences=dict()
    rows=db.execute("""SELECT character,movement,count(*) FROM (
        SELECT character,movement,step_frame FROM observed WHERE side=2 AND kind='motion'
        GROUP BY character,movement,step_frame HAVING count(distinct wait)>=2 AND
        (count(distinct hurt)>1 OR count(distinct action)>1 OR count(distinct state)>1 OR
        count(distinct action_frame)>1 OR count(distinct forward)>1 OR count(distinct dy)>1))
        GROUP BY character,movement""")
    for c,m,n in rows:
        differences[c,m]=n
    for cid,entry in roster['characters'].items():
        if cid=='common':
            continue
        for label,_ in BLOCKS:
            key=int(cid),label
            row=groups.get(key)
            diff=differences.get(key,0)
            state='待采集'
            if row:
                state='有分歧' if diff else '缺框数据' if row[2] else '需复测' if row[0]<2 else '两次一致'
                if state=='两次一致':
                    valid+=1
                else:
                    partial+=1
            w.writerow([roster['build'],cid,entry['name'],label,*(row or ['']*11),diff if row else '',state])
    save(folder/'motion-coverage.csv',csvfile.getvalue().encode('utf-8-sig'))
    return dict(consistent=valid,partial=partial,groups=len(BLOCKS)*sum(k!='common' for k in roster['characters']),
                observations=db.execute('SELECT count(*) FROM samples').fetchone()[0],
                motion_captures=db.execute("SELECT count(*) FROM captures WHERE kind='motion'").fetchone()[0])


def run(root):
    folder=root/'derived'
    def read(name):
        return json.loads((folder/(name+'.json')).read_bytes())
    roster=read('roster')
    build=roster['build']
    catalog=special_trials.roster_commands
    version=digest(Path(__file__).read_bytes()+Path(special_trials.__file__).read_bytes()
                   +Path(catalog.__file__).read_bytes()+catalog.CATALOG.read_bytes()+catalog.REFERENCE.read_bytes()
                   +Path(special_trials.ingrid_extensions.__file__).read_bytes()
                   +encode([build,sorted(roster['characters'])]).encode())
    path=root/('motion-'+version[:16]+'.sqlite3')
    db=sqlite3.connect(path)
    schema(db)
    shapes={tuple(map(tuple,json.loads(v))):i for i,v in db.execute('SELECT id,rects FROM shapes')}
    cached={k for k, in db.execute('SELECT sha FROM captures')}
    active=set()
    try:
        for name,sha,kind,raw in sources(root,read):
            if sha in active:
                continue
            active.add(sha)
            if sha in cached:
                continue
            try:
                data=json.loads(raw)
                if kind=='special':
                    require(str(data['frames'][0]['players'][1]['character']) in roster['characters'],
                            'opponent not in local roster')
                ingest(db,name,sha,kind,data,build,shapes)
            except Exception as exc:
                raise ValueError(name+' '+str(exc)) from exc
            if len(active)%128==0:
                db.commit()
        with db:
            db.executemany('DELETE FROM captures WHERE sha=?',[(k,) for k in cached-active])
        result=summary(db,roster,folder)
        result.update(version=version,build=build,file=path.name,scale=SCALE,captures=len(active),
                      coordinates='rects=[left,right,bottom,top,type_flag], actor relative, positive x forward; NULL unknown, [] no observed boxes',
                      scope='observations only; identical motion does not prove contact')
        save(folder/'motion-index.json',encode(result).encode())
        print('cached',len(active & cached),result)
    finally:
        db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive)
