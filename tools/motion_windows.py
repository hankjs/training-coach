"""Starting-distance overlap candidates using repeated motion, not hit or punish claims."""
import argparse
import csv
import io
import json
import sqlite3
from pathlib import Path
if __package__:
    from .motion_index import SCALE,BLOCKS,require
    from .evidence_store import digest,save,encode
    from .reach_model import overlap_distances,union
else:
    from motion_index import SCALE,BLOCKS,require
    from evidence_store import digest,save,encode
    from reach_model import overlap_distances,union


def window(track,start,sweep):
    """A button is pressed after start. Never pad an incomplete motion with idle frames."""
    origin=track[start][0]
    contacts=[]
    for elapsed,strikes in sweep:
        if start+elapsed>=len(track):
            return None
        x,y,boxes=track[start+elapsed][:3]
        if boxes is None:
            return None
        # Target is left-facing. Convert actor-local x to world-axis offsets.
        hurts=[(-r/SCALE,-l/SCALE,b/SCALE,t/SCALE) for l,r,b,t,*_ in boxes]
        intervals=overlap_distances(strikes,hurts,(x-origin)/SCALE,y/SCALE)
        if intervals:
            contacts.append([elapsed,intervals])
    return contacts


def repeated(rows):
    tracks={}
    for capture,wait,offset,x,y,hurt,right,action,frame,state,dx,dy in rows:
        if right or hurt is None:
            return None
        seq=tracks.setdefault((capture,wait),[])
        if offset!=len(seq):
            return None
        seq.append((x,y,json.loads(hurt),action,frame,state,dx,dy))
    if len({wait for _,wait in tracks})<2:
        return None
    first=next(iter(tracks.values()))
    return first if all(seq==first for seq in tracks.values()) else None


def run(root):
    out=root/'derived'
    meta=json.loads((out/'motion-index.json').read_bytes())
    source=root/meta['file']
    pack=json.loads((out/'lesson_profiles.json').read_bytes())
    roster=json.loads((out/'roster.json').read_bytes())
    require(meta['build']==roster['build'] and meta['scale']==SCALE,'motion index mismatch')
    version=digest(Path(__file__).read_bytes()+Path(__file__).with_name('reach_model.py').read_bytes())
    db=sqlite3.connect(source.as_uri()+'?mode=rw',uri=True)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS motion_jobs(character INTEGER, movement TEXT, version TEXT, sources TEXT,
        PRIMARY KEY(character,movement));
    CREATE TABLE IF NOT EXISTS motion_windows(character INTEGER,movement TEXT,step_frame INTEGER,
        action INTEGER,action_frame REAL,state TEXT,move INTEGER,contacts TEXT,distances TEXT,
        PRIMARY KEY(character,movement,step_frame,move)) WITHOUT ROWID;
    """)
    result=io.StringIO()
    w=csv.writer(result)
    w.writerow(['对手','输入段','英格丽德动作','指令','起手帧数','后续观测不足','无相交','有相交','最远相交候选','证据'])
    work=cache=0
    with db:
        for k,c in roster['characters'].items():
            if k=='common':
                continue
            for movement,_ in BLOCKS:
                key=int(k),movement
                refs=db.execute("""SELECT DISTINCT sha FROM observed WHERE side=2 AND kind='motion'
                                AND character=? AND movement=? ORDER BY sha""",key).fetchall()
                fingerprint=digest(encode([version,refs,pack['reach']]).encode())
                if db.execute('SELECT 1 FROM motion_jobs WHERE character=? AND movement=? AND version=?',
                              (*key,fingerprint)).fetchone():
                    cache+=1
                else:
                    db.execute('DELETE FROM motion_jobs WHERE character=? AND movement=?',key)
                    db.execute('DELETE FROM motion_windows WHERE character=? AND movement=?',key)
                    if not refs:
                        continue
                    rows=db.execute("""SELECT capture,wait,step_frame,x,y,hurt_local,right_facing,action,action_frame,
                       state,dx,dy FROM observed WHERE side=2 AND kind='motion' AND character=? AND movement=?
                       ORDER BY capture,step_frame""",key)
                    track=repeated(rows)
                    if not track:
                        continue
                    for model in pack['reach']:
                        require(model['build']==meta['build'] and model['counter_verified'] is False,'wrong trajectory')
                        batch=[]
                        for start,point in enumerate(track):
                            contacts=window(track,start,model['sweep'])
                            distances=None if contacts is None else union(pair for _,ranges in contacts for pair in ranges)
                            batch.append((*key,start,*point[3:6],model['action'],
                                          None if contacts is None else encode(contacts),
                                          None if distances is None else encode(distances)))
                        db.executemany('INSERT INTO motion_windows VALUES(?,?,?,?,?,?,?,?,?)',batch)
                    db.execute('INSERT INTO motion_jobs VALUES(?,?,?,?)',(*key,fingerprint,encode(refs)))
                    work+=1
                for model in pack['reach']:
                    values=[row[0] for row in db.execute("""SELECT distances FROM motion_windows
                        WHERE character=? AND movement=? AND move=?""",(*key,model['action']))]
                    far=max((b for v in values if v for a,b in json.loads(v)),default=None)
                    w.writerow([c['name'],movement,model['action'],model['command'],len(values),values.count(None),
                                values.count('[]'),sum(v not in (None,'[]') for v in values),far,'几何候选，未验证命中'])
    n=db.execute('SELECT count(*) FROM motion_windows').fetchone()[0]
    db.close()
    save(out/'motion-windows.csv',result.getvalue().encode('utf-8-sig'))
    print('computed',work,'cached',cache,'rows',n)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
