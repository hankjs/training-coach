"""Rebuild a portable SQLite frame archive and CSV from completed direct training captures."""
import argparse
from collections import defaultdict
import csv
import gzip
import io
import json
from pathlib import Path
import sqlite3

from .official_routes import command as route_command
from .archive_io import digest, encode, save
from .cpu_match_audit import require, integer, number, expected_absolute

SCHEMA = """
CREATE TABLE IF NOT EXISTS trials(
 sha TEXT PRIMARY KEY, file TEXT, build TEXT, character INTEGER, style TEXT, slot INTEGER,
 opponent INTEGER, opponent_style TEXT, mask INTEGER, press_frames INTEGER, frames INTEGER,
 onset_id INTEGER, first_strike INTEGER, last_strike INTEGER, strike_ticks INTEGER,
 first_neutral INTEGER, native_speed_rows INTEGER, metadata TEXT);
CREATE TABLE IF NOT EXISTS frames(
 sha TEXT, tick INTEGER, slot INTEGER, source INTEGER, game_frame INTEGER, paused INTEGER,
 character INTEGER, style TEXT, facing_right INTEGER, action_id INTEGER, action_frame REAL,
 action_total REAL, state TEXT, hp INTEGER, drive INTEGER, super INTEGER, hitstop INTEGER,
 hitstun INTEGER, blockstun INTEGER, input_absolute INTEGER, input_relative INTEGER,
 x REAL, y REAL, delta_x REAL, delta_y REAL, native_speed_x REAL, native_speed_y REAL,
 native_motion TEXT, boxes TEXT, flags TEXT, objects TEXT, PRIMARY KEY(sha,tick,slot)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_action ON frames(character,style,action_id,action_frame);
CREATE VIEW IF NOT EXISTS rectangles AS
 SELECT f.sha,f.tick,f.slot,f.character,f.style,f.action_id,f.action_frame,
 c.key category,b.key ordinal,json_extract(b.value,'$.type_flag') type_flag,
 json_extract(b.value,'$.left') x_min,json_extract(b.value,'$.right') x_max,
 json_extract(b.value,'$.bottom') y_min,json_extract(b.value,'$.top') y_max
 FROM frames f,json_each(f.boxes) c,json_each(CASE WHEN c.type='array' THEN c.value ELSE '[]' END) b;
"""


def check_boxes(boxes):
    require(boxes['complete'] is True and boxes['errors']==0 and
            all(k in boxes and (boxes[k] in (None,{}) or isinstance(boxes[k],list))
                for k in ('hurt','strike','other')), 'incomplete boxes')
    for key in ('hurt','strike','other'):
        for rect in boxes[key] or []:
            require(all(number(rect[k]) for k in ('left','right','bottom','top')) and
                    rect['left']<=rect['right'] and rect['bottom']<=rect['top'], 'invalid rectangle')


def inspect(raw, path):
    data = json.loads(raw)
    t, frames = data['trial'], data['frames']
    slot, start = t['slot'], t['wait']+1
    mask, press = t['command'][-2]
    if 'route' in t:
        require(slot==1 and t['command']==route_command(frames[0]['players'][0]['style'],t['route']),
                'invalid route')
    else:
        require(t['command']==[[mask,press],[0,1]], 'not a completed direct trial')
    inputs=[k for k,n in t['command'] for _ in range(n)]
    require(data['summary']['status']=='completed' and slot in (1,2) and t['kind']=='special'
            and integer(mask) and mask>0 and integer(press) and press>0 and start>0
            and t['total']==t['wait']+len(inputs)+t['tail']
            and len(frames)==t['total']+4, 'not a completed direct trial')
    # tick zero is the final attack button, not the first motion or jump frame.
    first_input = start
    start += len(inputs)-press-1
    initial = frames[0]
    pair = [(p['character'],p['style']) for p in initial['players']]
    require(len(pair)==2 and all(integer(c) and c>0 and s in ('classic','modern') for c,s in pair),
            'invalid control binding')
    sha = digest(raw)
    rows, strikes = [], []
    neutral = None
    speed_rows = 0
    for i,f in enumerate(frames):
        c = f['context']
        require(c['mode']==2 and c['network_checked'] is True and c['network_battle'] is False
                and c['training_verified'] is True and c['allowed'] is True and f['recording_playing'] is False
                and f['paused'] is (i==0), 'unexpected training context')
        require(all(f[k]==initial[k] for k in ('battle_instance','segment_key','build_label','round'))
                and all(f[k]==initial[k]+i for k in ('frame','source_frame'))
                and [(p['character'],p['style']) for p in f['players']]==pair, 'binding or clock changed')
        for j,p in enumerate(f['players'],1):
            boxes = p['boxes']
            check_boxes(boxes)
            expected = inputs[i-first_input] if j==slot and first_input<=i<first_input+len(inputs) else 0
            absolute = expected_absolute(expected,frames[max(i-1,0)]['players'][j-1]['facing_right'])
            require(absolute is not None and p['input_absolute']==absolute and p['input_relative']==expected, 'direct input differs')
            require(number(p['x']) and number(p['y']) and type(p['facing_right']) is bool, 'invalid position')
            motion = p.get('qa_motion') or {}
            speed = motion.get('speed') or {}
            if speed:
                require(all(number(speed[k]) for k in ('x','y')), 'invalid native velocity')
                speed_rows += 1
            previous = frames[i-1]['players'][j-1] if i else None
            dx,dy = (p['x']-previous['x'],p['y']-previous['y']) if previous else (None,None)
            if j==slot and i>=start:
                if boxes['strike']:
                    strikes.append(i-start+1)
                if neutral is None and i>start and p['state_name'] in ('STAND','FOOTWORK','SIT'):
                    neutral = i-start+1
            rows.append((sha,i-start,j,f['source_frame'],f['frame'],f['paused'],
                         *(p[k] for k in ('character','style','facing_right','action_id','action_frame',
                                          'action_total','state_name','hp','drive','super','hitstop','hitstun',
                                          'blockstun','input_absolute','input_relative','x','y')),
                         dx,dy,speed.get('x'),speed.get('y'),encode(motion),encode(boxes),
                         encode(p.get('qa_flags')),encode(f['objects'])))
    trial = (sha,str(path.resolve()),initial['build_label'],*pair[slot-1],slot,*pair[2-slot],mask,press,
             len(frames),frames[start]['players'][slot-1]['action_id'],min(strikes,default=None),
             max(strikes,default=None),len(strikes),neutral,speed_rows,encode(dict(trial=t,summary=data['summary'])))
    return trial,rows


def export(paths, output):
    output.mkdir(parents=True,exist_ok=True)
    db = sqlite3.connect(output/'training.sqlite3')
    try:
        db.execute("PRAGMA cache_size=-65536")
        db.executescript(SCHEMA)
        with db:
            for path in paths:
                raw = gzip.decompress(path.read_bytes()) if path.suffix=='.gz' else path.read_bytes()
                sha = digest(raw)
                sidecar = Path(str(path)+'.sha256')
                if sidecar.exists():
                    require(sidecar.read_text().split()[0]==sha, f'checksum mismatch {path}')
                if db.execute('SELECT 1 FROM trials WHERE sha=?',(sha,)).fetchone():
                    continue
                try:
                    trial, rows = inspect(raw,path)
                except (ValueError,KeyError,TypeError,IndexError) as exc:
                    raise ValueError(f'{path}: {exc}') from exc
                db.execute('INSERT INTO trials VALUES ('+','.join('?'*len(trial))+')',trial)
                db.executemany('INSERT INTO frames VALUES ('+','.join('?'*len(rows[0]))+')',rows)
        cur = db.execute('SELECT * FROM trials ORDER BY build,character,style,slot,mask,sha')
        text = io.StringIO()
        csv_out = csv.writer(text)
        extended = db.execute("SELECT 1 FROM trials WHERE json_extract(metadata,'$.trial.route') IS NOT NULL LIMIT 1").fetchone()
        csv_out.writerow([c[0] for c in cur.description[:-1]]+(['route'] if extended else []))
        count = 0
        for row in cur:
            csv_out.writerow([*row[:-1]]+([json.loads(row[-1])['trial'].get('route')] if extended else []))
            count += 1
        save(output/'trials.csv',text.getvalue().encode('utf-8-sig'))
        return count
    finally:
        db.close()


def signatures(database):
    """Compare matching recipes only, retaining hashes instead of claiming balance changes."""
    db = sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)
    groups = defaultdict(list)
    try:
        require(not db.execute("SELECT 1 FROM trials WHERE json_extract(metadata,'$.trial.route') IS NOT NULL LIMIT 1").fetchone(),
                'normal comparison does not support multi-step routes')
        for row in db.execute("SELECT sha,build,character,style,slot,opponent,opponent_style,mask,"
                              "press_frames,frames,onset_id,first_strike,last_strike,strike_ticks,"
                              "first_neutral FROM trials ORDER BY sha"):
            sha,build,*values = row
            key = tuple(values[:8])
            # Include initial spacing and facing to avoid conflating a setup change.
            setup = tuple(db.execute("SELECT slot,x,y,facing_right FROM frames WHERE sha=? AND tick=-1 "
                                     "ORDER BY slot",(sha,)))
            end = values[-1]
            series = list(db.execute("SELECT tick,action_id,action_frame,hitstop,x,y,native_speed_x,"
                                     "native_speed_y,boxes,action_total FROM frames WHERE sha=? AND slot=? AND "
                                     "tick>=0 AND tick<? ORDER BY tick",(sha,key[2],end-1 if end else key[-1])))
            require(len(setup)==2 and series, f'incomplete frames for {sha}')
            signatures = dict(timing=values[8:],actions=[(*x[1:4],x[9]) for x in series],
                              positions=[x[4:6] for x in series],velocity=[x[6:8] for x in series],
                              boxes=[x[8] for x in series])
            groups[key].append((build,sha,setup,{k:digest(encode(v).encode()) for k,v in signatures.items()}))
    finally:
        db.close()
    return groups


def check_baseline(previous, current):
    require(previous.is_file(), 'missing comparison database')
    require(not current.exists() or not previous.samefile(current), 'comparison needs a separate baseline')
    try:
        db = sqlite3.connect(previous.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            require(not db.execute("SELECT 1 FROM trials WHERE json_extract(metadata,'$.trial.route') IS NOT NULL LIMIT 1").fetchone(),
                    'normal comparison does not support multi-step routes')
            db.execute('SELECT sha,build,character,style,slot,opponent,opponent_style,mask,press_frames,'
                       'frames,onset_id,first_strike,last_strike,strike_ticks,first_neutral FROM trials LIMIT 0')
            db.execute('SELECT sha,tick,slot,x,y,facing_right,action_id,action_frame,hitstop,'
                       'native_speed_x,native_speed_y,boxes,action_total FROM frames LIMIT 0')
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise ValueError(f'incompatible comparison database: {previous}') from exc


def compare(previous, current, output):
    check_baseline(previous,current)
    old, new = signatures(previous), signatures(current)
    stream = io.StringIO()
    rows = csv.writer(stream)
    rows.writerow(['character','style','slot','opponent','opponent_style','mask','press_frames','frames',
                   'status','changed_fields','old_build','new_build','old_sha','new_sha'])
    for key in sorted(set(old)|set(new)):
        a,b = old[key],new[key]
        changes = []
        if not a or not b:
            status = 'new_sample' if b else 'not_resampled'
        elif len(a)!=1 or len(b)!=1:
            status = 'multiple_samples'
        elif a[0][1]==b[0][1]:
            status = 'identical_original'
        elif a[0][2]!=b[0][2]:
            status = 'different_setup'
        else:
            changes = [k for k,v in a[0][3].items() if v!=b[0][3][k]]
            status = 'check' if changes else 'same_actor_trace'
        rows.writerow([*key,status,','.join(changes),*[' '.join(r[i] for r in group) for i in (0,1) for group in (a,b)]])
    save(output,stream.getvalue().encode('utf-8-sig'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs',type=Path,nargs='+')
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    paths = sorted({p for d in args.inputs for p in (d.rglob('special-*.json.gz') if d.is_dir() else [d])})
    require(paths,'no direct training captures')
    print(export(paths,args.output),'unique trials')


if __name__ == '__main__':
    main()
