"""Frame-local geometry for both attack directions. No startup or movement assumptions."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

if __package__:
    from . import reach_model
    from .evidence_store import digest, encode, save
else:
    import reach_model
    from evidence_store import digest, encode, save


def rectangle_set(active, rects, attack):
    """Integer hundredths. Attacker faces right, defender left. Unknown stays NULL."""
    boxes = set()
    for key in active:
        f = key['fields_raw']
        if not attack:
            kind = reach_model.damage_collision_kind(f)
            if kind == 'other':
                continue
            if kind == 'unknown':
                return None
        if f.get('Condition') != 0:
            return None
        if attack:
            if f.get('AttackDataListIndex',-1)<0:
                return None
        elif f.get('Immune') != 0 or f.get('TypeFlag') not in (1,3):
            return None
        root = f['RootOffset']
        for name in (('BoxList',) if attack else ('HeadList','BodyList','LegList')):
            for number in f.get(name) or []:
                r = rects.get((0 if attack else 8,number))
                if not r:
                    return None
                x = (root['X']+r['OffsetX'])*(1 if attack else -1)
                y = root['Y']+r['OffsetY']
                w,h = r['SizeX'],r['SizeY']
                if w<=0 or h<=0:
                    return None
                boxes.add((x-w,x+w,y-h,y+h))
    return tuple(sorted(boxes)) or None


def segments(action, rects, attack):
    kind = 'AttackCollisionKey' if attack else 'DamageCollisionKey'
    keys = [k for k in action['keys'] or [] if k['type']==kind and
            (not attack or k['fields_raw'].get('CollisionType')==0)]
    cuts = sorted({k[f] for k in keys for f in ('start_frame','end_frame')})
    for lo,end in zip(cuts,cuts[1:]):
        active = [k for k in keys if k['start_frame']<=lo<k['end_frame']]
        if active:
            yield lo,end,rectangle_set(active,rects,attack)


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sources(sha TEXT PRIMARY KEY, fighter TEXT, style INTEGER);
    CREATE TABLE IF NOT EXISTS shapes(id INTEGER PRIMARY KEY, boxes TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS spans(sha TEXT, action INTEGER, role TEXT, lo INTEGER,
        end_exclusive INTEGER, shape INTEGER, PRIMARY KEY(sha,action,role,lo));
    CREATE TABLE IF NOT EXISTS pairs(strike INTEGER, hurt INTEGER, distances_x100 TEXT,
        PRIMARY KEY(strike,hurt)) WITHOUT ROWID;
    CREATE VIEW IF NOT EXISTS frames AS SELECT fighter,style,action,role,lo,end_exclusive,shape,sha
        FROM sources JOIN spans USING(sha);
    """)


def ingest(db, cid, sha, record):
    style = record['fab_style_id']
    if db.execute('SELECT 1 FROM sources WHERE sha=?',(sha,)).fetchone():
        return
    db.execute('DELETE FROM sources WHERE fighter=? AND style=?',(cid,style))
    db.execute('INSERT INTO sources VALUES (?,?,?)',(sha,cid,style))
    rects = {(r['rect_list_id'],r['rect_id']):r for r in record['rects'] or []}
    db.execute('DELETE FROM spans WHERE sha=?',(sha,))
    for a in record['actions'] or []:
        for role in ('strike','hurt'):
            for lo,end,boxes in segments(a,rects,role=='strike'):
                shape = None
                if boxes:
                    data = encode(boxes)
                    db.execute('INSERT OR IGNORE INTO shapes(boxes) VALUES (?)',(data,))
                    shape = db.execute('SELECT id FROM shapes WHERE boxes=?',(data,)).fetchone()[0]
                db.execute('INSERT INTO spans VALUES (?,?,?,?,?,?)',(sha,a['action_id'],role,lo,end,shape))


def fill_pairs(db):
    shapes = {i:json.loads(v) for i,v in db.execute('SELECT id,boxes FROM shapes')}
    def ids(role,own):
        return {i for i, in db.execute('SELECT DISTINCT shape FROM frames WHERE role=? AND shape IS NOT NULL'
                                       + (" AND fighter='32'" if own else ''),(role,))}
    new = 0
    for own in (True,False):
        targets = ids('hurt',not own)
        for strike in ids('strike',own):
            missing = targets.difference(i for i, in db.execute('SELECT hurt FROM pairs WHERE strike=?',(strike,)))
            new += len(missing)
            db.executemany('INSERT INTO pairs VALUES (?,?,?)',
                ((strike,i,encode(reach_model.overlap_distances(shapes[strike],shapes[i]))) for i in missing))
    return new


def query(db, attacker, target):
    def shape(role, key):
        cid,style,action,frame = key.split('/')
        r = db.execute('SELECT shape FROM frames WHERE fighter=? AND style=? AND action=? AND role=?'
                       ' AND lo<=? AND end_exclusive>?',(cid,int(style),int(action),role,int(frame),int(frame))).fetchone()
        return r[0] if r else None
    result = db.execute('SELECT distances_x100 FROM pairs WHERE strike=? AND hurt=?',
                        (shape('strike',attacker),shape('hurt',target))).fetchone()
    return [[a/100,b/100] for a,b in json.loads(result[0])] if result else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--lookup',nargs=2,metavar=('ATTACKER','TARGET'),help='fighter/style/action/frame')
    args = parser.parse_args()
    out = args.archive/'derived'
    report = json.loads((out/'roster.json').read_bytes())
    version = hashlib.sha256(Path(__file__).read_bytes()+Path(reach_model.__file__).read_bytes()+report['build'].encode()).hexdigest()
    path = args.archive/('geometry-'+version[:16]+'.sqlite3')
    if args.lookup and not path.exists():
        parser.error('build the geometry index first')
    db = sqlite3.connect(path)
    if args.lookup:
        print(encode(dict(reference_only=True,instantaneous_native_x=query(db,*args.lookup))))
        return
    init(db)
    with db:
        expected = set()
        for cid,group in report['characters'].items():
            for name,sha in group['sources'].items():
                data = (args.archive/'raw'/name).read_bytes()
                if digest(data)!=sha:
                    raise ValueError('source changed '+name)
                expected.add(sha)
                ingest(db,cid,sha,json.loads(data))
        old = {k for k, in db.execute('SELECT sha FROM sources')}-expected
        db.executemany('DELETE FROM sources WHERE sha=?',((k,) for k in old))
        new = fill_pairs(db)
    stats = dict(version=version,file=path.name,build=report['build'],reference_only=True,
                 scope='same height, facing, instantaneous separations only, provisional exclusive end, NULL unknown',
                 **{k:db.execute('SELECT count(*) FROM '+k).fetchone()[0] for k in ('frames','shapes','pairs')})
    save(out/'geometry.json',encode(stats).encode())
    print(stats,'computed',new)


if __name__=='__main__':
    main()
