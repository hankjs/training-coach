"""Link battle observations to reusable character actions, input anchors and ordered contacts."""
import argparse
import csv
import io
import json
import sqlite3
from pathlib import Path
if __package__:
    from .motion_index import SCALE,require
    from .archive_io import encode,save,digest
else:
    from motion_index import SCALE,require
    from archive_io import encode,save,digest


def contact(prev,p):
    hit=p['hitstun']>prev['hitstun']
    block=p['blockstun']>prev['blockstun']
    if hit and block:
        return 'unknown'
    # A stun adjustment in a continuous damage reaction (e.g. DI freeze)
    # is not another strike. Preserve its values on the sample timeline.
    if hit and not p['blockstun'] and (p['loss'] or prev['hitstun']==0):
        return 'hit'
    if block and not p['hitstun']:
        return 'block'
    if p['loss']:
        if p['blockstun'] and not p['hitstun']:
            return 'block'
        if p['hitstun'] and not p['blockstun']:
            return 'hit'
        if p['state']=='DAMAGE' and p['hitstop']>0 and not p['blockstun']:
            return 'damage_reaction'
        return 'loss_only'


def observations(frames):
    for idx in range(1,len(frames)):
        prev,current=frames[idx-1],frames[idx]
        events=[contact(old,now) for old,now in zip(prev,current)]
        trade=events==['hit','hit']
        for j,kind in enumerate(events):
            if kind:
                yield idx,j+1,kind,trade


def anchor(kind,meta,frames):
    # Decision frame precedes the response, including neutral delay.
    if kind in ('air','dash'):
        return meta['start'],meta['start']+meta['lag']+1
    if kind in ('block','defend','counter'):
        idx=meta['trigger']
        return idx,idx+meta.get('lag',0)+1 if meta['reply'] else None
    press=next(i for i,(a,_) in enumerate(frames) if a['input_relative']>=16)
    return press-1,press


def phase(kind,meta):
    if kind=='counter' and meta['reply']:
        return 'after_active'
    if kind in ('block','defend'):
        return 'after_block'
    return dict(impact='di_start',air='jump_start',dash='dash_start',measure='neutral').get(kind,'control')


def schema(db):
    for view in ('contact_aftermath','contact_detail','battle_detail'):
        db.execute('DROP VIEW IF EXISTS '+view)
    for table in ('guard_controls','contacts','battles','action_sources','native_sets','moves','fighters'):
        db.execute('DROP TABLE IF EXISTS '+table)
    sql="""
    CREATE TABLE fighters(id INTEGER PRIMARY KEY, name TEXT UNIQUE);
    CREATE TABLE moves(id INTEGER PRIMARY KEY, fighter INTEGER REFERENCES fighters, action INTEGER,
        UNIQUE(fighter,action));
    CREATE TABLE native_sets(id INTEGER PRIMARY KEY, fighter INTEGER REFERENCES fighters, fab_style INTEGER,
        sha TEXT UNIQUE, UNIQUE(fighter,fab_style));
    CREATE TABLE action_sources(move INTEGER REFERENCES moves, origin INTEGER REFERENCES native_sets,
        PRIMARY KEY(move,origin)) WITHOUT ROWID;
    CREATE TABLE battles(
        capture INTEGER PRIMARY KEY REFERENCES captures ON DELETE CASCADE,
        response INTEGER REFERENCES moves, opposition INTEGER REFERENCES moves,
        anchor_idx INTEGER, press_idx INTEGER, response_mode TEXT, opponent_mode TEXT,
        phase TEXT, result TEXT, guard_input INTEGER, delay INTEGER,
        startup_interrupt INTEGER CHECK(startup_interrupt IN(0,1)),
        punish_verified INTEGER CHECK(punish_verified IN(0,1)),
        clash INTEGER CHECK(clash IN(0,1)),clash_outcome TEXT);
    CREATE TABLE contacts(
        capture INTEGER REFERENCES battles ON DELETE CASCADE, idx INTEGER, target INTEGER, kind TEXT,
        source_action INTEGER REFERENCES moves, prior_action INTEGER REFERENCES moves, reaction INTEGER REFERENCES moves,
        trade_candidate INTEGER, hit_grade TEXT CHECK(hit_grade IN('normal','counter','punish_counter')),
        followup_outcome TEXT, PRIMARY KEY(capture,idx,target)) WITHOUT ROWID;
    CREATE TABLE guard_controls(profile TEXT,guard INTEGER,lag INTEGER,capture INTEGER REFERENCES battles ON DELETE CASCADE,
        role TEXT,PRIMARY KEY(profile,guard,lag,capture)) WITHOUT ROWID;
    CREATE VIEW battle_detail AS SELECT c.build,c.sha,c.file,c.kind,b.*,m.fighter p1,m.action p1_action,
        n.fighter p2,n.action p2_action, a.action_frame p1_anchor_frame,d.action_frame p2_anchor_frame,
        d.action p2_anchor_action,(d.x-a.x)/6553600.0 distance, a.right_facing p1_right,d.right_facing p2_right,
        a.y/6553600.0 p1_height,d.y/6553600.0 p2_height,
        a.hp p1_hp,d.hp p2_hp,a.drive p1_drive,d.drive p2_drive,a.super p1_super,d.super p2_super,
        a.hurt p1_hurt,d.hurt p2_hurt,a.strike p1_strike,d.strike p2_strike
        FROM battles b JOIN captures c ON b.capture=c.id JOIN moves m ON b.response=m.id JOIN moves n ON b.opposition=n.id
        JOIN samples a ON a.capture=b.capture AND a.idx=b.anchor_idx AND a.side=1
        JOIN samples d ON d.capture=b.capture AND d.idx=b.anchor_idx AND d.side=2;
    CREATE VIEW contact_detail AS SELECT e.*,b.sha,b.build,b.kind experiment,b.phase,b.p1_action,b.p2,b.p2_action,
        e.idx-b.anchor_idx elapsed,src.action source_move,src.action_frame source_frame_in_move,
        old.action target_before,old.action_frame target_frame_before,old.hurt target_hurt_before,
        dest.action target_after,dest.loss damage,dest.hitstop,dest.hitstun,dest.blockstun,
        dest.drive-old.drive drive_change,dest.super-old.super super_change,
        dense_rank() OVER (PARTITION BY e.capture ORDER BY e.idx) contact_step,
        (SELECT min(n.idx)-e.idx FROM contacts n WHERE n.capture=e.capture AND n.idx>e.idx) next_contact_in,
        min(120,c.frames-1-e.idx) followup_frames,
        (src.x-dest.x)/6553600.0 source_minus_target_x,src.y/6553600.0 source_height,
        dest.y/6553600.0 target_height,src.strike source_strike,src.hurt source_hurt,
        src.loss source_loss,src.hitstop source_hitstop,src.hitstun source_hitstun,
        src.drive-pre.drive source_drive_change,src.super-pre.super source_super_change
        FROM contacts e JOIN battle_detail b USING(capture)
        JOIN samples dest ON dest.capture=e.capture AND dest.idx=e.idx AND dest.side=e.target
        JOIN samples src ON src.capture=e.capture AND src.idx=e.idx AND src.side=3-e.target
        JOIN captures c ON c.id=e.capture
        JOIN samples pre ON pre.capture=e.capture AND pre.idx=e.idx-1 AND pre.side=3-e.target
        JOIN samples old ON old.capture=e.capture AND old.idx=e.idx-1 AND old.side=e.target;
    CREATE VIEW contact_aftermath AS SELECT e.capture,e.idx contact_idx,e.target,e.kind,e.trade_candidate,
        s.idx-e.idx elapsed,s.side,s.action,s.action_frame,s.state,s.hp,s.drive,s.super,s.hitstop,s.hitstun,
        s.blockstun,s.x/6553600.0 world_x,s.y/6553600.0 world_y,s.hurt,s.strike,
        g.objects,g.counter_dm_flag,g.counter_fw_flag,g.counter_trg,g.trade_dm_flag,g.sp_armor,
        g.sp_armor_timer,g.damage_type
        FROM contacts e JOIN samples s ON s.capture=e.capture AND s.idx BETWEEN e.idx AND e.idx+120
        LEFT JOIN signals g ON g.capture=s.capture AND g.idx=s.idx AND g.side=s.side;
    """
    for statement in sql.split(';'):
        if statement.strip():
            db.execute(statement)


def rebuild(db,root,read,roster):
    schema(db)
    actions={}
    def move(c,a):
        key=c,a
        if key not in actions:
            actions[key]=db.execute('INSERT INTO moves(fighter,action) VALUES(?,?)',key).lastrowid
        return actions[key]
    for cid,c in roster['characters'].items():
        if cid!='common':
            db.execute('INSERT INTO fighters VALUES(?,?)',(int(cid),c['name']))
    native=sqlite3.connect((root/'evidence.sqlite3').as_uri()+'?mode=ro',uri=True)
    sets={}
    for c,a,style,sha in native.execute("SELECT fighter,action,style,sha FROM actions WHERE build=? AND fighter!='common' ORDER BY fighter,action,style",(roster['build'],)):
        if sha not in sets:
            sets[sha]=db.execute('INSERT INTO native_sets VALUES(NULL,?,?,?)',(int(c),style,sha)).lastrowid
        db.execute('INSERT INTO action_sources VALUES(?,?)',(move(int(c),a),sets[sha]))
    native.close()
    for c,a in db.execute('SELECT DISTINCT character,action FROM samples ORDER BY character,action'):
        move(c,a)
    details={r['sha256']:r for r in read('adviser-replay')['records']}
    for name in ('whiff','defense','block','impact','approach'):
        for row in read(name+'-trials')['trials']:
            details[row['sha256']]=row
    lookup={}
    for cid,sha,kind,opp in db.execute("SELECT id,sha,kind,opponent FROM captures WHERE kind NOT IN ('motion','normals')"):
        if kind!='special':
            lookup[sha]=cid
        row=details.get(sha,{})
        data=db.execute("""SELECT idx,side,action,action_frame,state,loss,input_relative,hitstun,blockstun,hitstop
                        FROM samples WHERE capture=? ORDER BY idx,side""",(cid,))
        frames=list(zip(data,data,strict=True))
        if kind=='special':
            slot,button,observed=db.execute('SELECT slot,button_idx,observed_idx FROM commands WHERE capture=?',(cid,)).fetchone()
            # P2-only probes have no P1 response. Use the observed move, never substitute a requested ID.
            at=button-1
            pair=list(frames[at])
            pair[slot-1]=frames[observed if observed is not None else button][slot-1]
            db.execute('''INSERT INTO battles(capture,response,opposition,anchor_idx,press_idx,
                response_mode,opponent_mode,phase) VALUES(?,?,?,?,?,'modern','classic','command')''',
                (cid,move(32,pair[0]['action']),move(opp,pair[1]['action']),at,button if slot==1 else None))
        else:
            at,press=anchor(kind,row,frames)
            require(0<=at<len(frames) and (press is None or at<press<len(frames)),'invalid response frame')
            a=frames[press if press is not None else at][0]
            b=frames[at][1]
            if press is not None:
                require(a['input_relative']>=16,'missing response input')
            result=row.get('result',row.get('outcome'))
            if kind=='measure':
                result='hit' if row['hit'] else 'miss'
            db.execute("""INSERT INTO battles(capture,response,opposition,anchor_idx,press_idx,response_mode,opponent_mode,
                phase,result,guard_input,delay) VALUES(?,?,?,?,?,'modern','classic',?,?,?,?)""",
                (cid,move(32,a['action']),move(opp,row.get('sweep',b['action'])),at,press,phase(kind,row),
                 result,row.get('cover'),None if press is None else press-at-1))
        for idx,target,kind_contact,trade in observations(frames):
            src,dst=(32,opp) if target==2 else (opp,32)
            db.execute("""INSERT INTO contacts(capture,idx,target,kind,source_action,prior_action,reaction,trade_candidate)
                       VALUES(?,?,?,?,?,?,?,?)""",(cid,idx,target,kind_contact,
                move(src,frames[idx][2-target]['action']),move(dst,frames[idx-1][target-1]['action']),
                move(dst,frames[idx][target-1]['action']),int(trade)))
    defense=read('defense-trials')
    for pair in defense['pairs']+defense.get('misses',[]):
        for role in ('immediate','delayed'):
            db.executemany('INSERT INTO guard_controls VALUES(?,?,?,?,?)',
                ((pair['profile'],pair['cover'],pair['lag'],lookup[sha],role) for sha in pair[role]))
    require(set(lookup)==set(details),'refresh motion index after rebuilding lessons')
    require(not db.execute('PRAGMA foreign_key_check').fetchall(),'broken references')


def run(root):
    out=root/'derived'
    def read(name):
        return json.loads((out/(name+'.json')).read_bytes())
    meta,roster=read('motion-index'),read('roster')
    require(meta['build']==roster['build'] and meta['scale']==SCALE,'archive mismatch')
    db=sqlite3.connect((root/meta['file']).as_uri()+'?mode=rw',uri=True)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            rebuild(db,root,read,roster)
        counts={k:db.execute('SELECT count(*) FROM '+k).fetchone()[0] for k in
                ('fighters','moves','native_sets','action_sources','battles','contacts','guard_controls')}
        for view in ('contact_aftermath','contact_detail','battle_detail'):
            rows=db.execute('SELECT * FROM '+view+' ORDER BY capture'+(',idx,target' if view=='contact_detail' else ''))
            content=io.StringIO()
            w=csv.writer(content)
            w.writerow([c[0] for c in rows.description])
            w.writerows(rows)
            save(out/(view+'.csv'),content.getvalue().encode('utf-8-sig'))
        counts['contact_types']=dict(db.execute('SELECT kind,count(*) FROM contacts GROUP BY kind'))
        save(out/'battle-index.json',encode(dict(build=meta['build'],file=meta['file'],counts=counts,
             version=digest(Path(__file__).read_bytes()),scope='Local observations. NULL is untested. No ranked inference.')).encode())
        print(counts)
    finally:
        db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
