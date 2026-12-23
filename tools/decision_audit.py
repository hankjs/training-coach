"""Offline leave-one-fighter-out baseline for Ingrid. No game input or CPU win forecast."""
import argparse
import csv
import io
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .evidence_store import encode, save
    from .motion_index import require, SCALE
else:
    from evidence_store import encode, save
    from motion_index import require, SCALE


def predict(training, opponent, distance):
    # Keep repetitions and all distances for the held-out fighter out of training.
    bounds = defaultdict(lambda: [[], []])
    for fighter, gap, result in training:
        if fighter != opponent:
            bounds[fighter][result == 'miss'].append(gap)
    intervals = []
    for hits, misses in bounds.values():
        if hits and misses:
            if max(hits) >= min(misses):
                return 'nonmonotone'
            intervals.append((max(hits), min(misses)))
    if len(intervals) < 3:
        return 'insufficient'
    if distance <= min(h for h, _ in intervals):
        return 'hit'
    if distance >= max(m for _, m in intervals):
        return 'miss'
    return 'boundary'


def evaluate(rows):
    groups = defaultdict(list)
    for fighter, button, stance, gap, result, sha in rows:
        groups[button, stance].append((fighter, gap, result))
    for fighter, button, stance, gap, result, sha in rows:
        guess = predict(groups[button, stance], fighter, gap)
        outcome = result_code(guess,result)
        yield fighter, button, stance, gap, result, guess, outcome, sha


def trajectories(db):
    # Only unopposed misses. Each training trial must show the full 35-frame horizon or exit the action.
    data = defaultdict(lambda: defaultdict(Counter))
    rows = db.execute("""SELECT b.capture,b.p2,s.input_relative,b.press_idx,b.p1_action,a.x,a.y
        FROM battle_detail b JOIN samples s ON s.capture=b.capture AND s.idx=b.press_idx AND s.side=1
        JOIN samples a ON a.capture=b.capture AND a.idx=b.anchor_idx AND a.side=1
        WHERE b.kind='measure' AND b.result='miss' AND b.p1_right=1""")
    for capture,fighter,key,start,action,x,y in rows:
        boxes = []
        for i,move,frame,px,py,rects,stop in db.execute("""SELECT idx,action,action_frame,x,y,strike_local,hitstop
                FROM observed WHERE capture=? AND side=1 AND idx>=? ORDER BY idx""",(capture,start)):
            if i>=start+35 or move!=action:
                if boxes:
                    data[key][fighter][tuple(boxes)] += 1
                break
            if stop or frame!=i-start or rects is None:
                break
            boxes.extend((l+px-x,r+px-x,b+py-y,t+py-y) for l,r,b,t,*_ in json.loads(rects))
        else:
            if boxes and i==start+34:
                data[key][fighter][tuple(boxes)] += 1
    return data


def geometry(training, opponent, gap, hurts):
    samples = Counter()
    for fighter,tracks in training.items():
        if fighter!=opponent:
            samples.update(tracks)
    if len(samples)!=1 or sum(samples.values())<3 or not hurts:
        return 'insufficient'
    # Freeze the target at decision time. Only for testing this assumption.
    for l,r,b,t in next(iter(samples)):
        for left,right,low,high,*_ in hurts:
            if l<=gap-left and r>=gap-right and b<=high and t>=low:
                return 'hit'
    return 'miss'


def result_code(guess,actual):
    return ('correct' if guess==actual else 'false_'+guess) if guess in ('hit','miss') else guess


def run(root):
    out = root/'derived'
    meta = json.loads((out/'battle-index.json').read_bytes())
    motion = json.loads((out/'motion-index.json').read_bytes())
    require((meta['build'],meta['file']) == (motion['build'],motion['file']), 'archive mismatch')
    db = sqlite3.connect((root/meta['file']).as_uri()+'?mode=ro', uri=True)
    try:
        rows = db.execute("""SELECT b.p2,s.input_relative,b.p2_anchor_action,b.distance,b.result,b.sha
            FROM battle_detail b JOIN samples s ON s.capture=b.capture AND s.idx=b.press_idx AND s.side=1
            WHERE b.kind='measure' AND b.p1_right=1 AND b.p2_right=0 AND b.distance>0
            ORDER BY b.sha""").fetchall()
        require(len(rows)==db.execute("SELECT count(*) FROM battles WHERE phase='neutral'").fetchone()[0],
                'unsupported orientation or missing inputs')
        require(all(r[4] in ('hit','miss') for r in rows),'unknown result')
        require(not db.execute("""SELECT 1 FROM battle_detail b JOIN captures c ON b.capture=c.id
            WHERE b.kind='measure' AND (c.frames-b.press_idx<35 OR (b.result='hit' AND NOT EXISTS
            (SELECT 1 FROM contacts t WHERE t.capture=b.capture AND t.target=2
            AND t.idx BETWEEN b.press_idx AND b.press_idx+34))) LIMIT 1""").fetchone(),'inconsistent horizon')
        sweeps = trajectories(db)
        shapes = {sha:json.loads(rects) if rects else None for sha,rects in db.execute("""
            SELECT sha,rects FROM battle_detail LEFT JOIN shapes ON shapes.id=p2_hurt
            WHERE kind='measure' AND p1_height=0 AND p2_height=0""")}
        scenarios = db.execute("""SELECT kind, result, delay, count(*), count(distinct p2)
            FROM battle_detail GROUP BY kind,result,delay ORDER BY kind,result,delay""").fetchall()
        flags = dict(db.execute("""SELECT 'hit_grade',count(hit_grade) FROM contacts
            UNION ALL SELECT 'trade_candidate',sum(trade_candidate) FROM contacts
            UNION ALL SELECT 'startup_interrupt',count(startup_interrupt) FROM battles
            UNION ALL SELECT 'punish_verified',count(punish_verified) FROM battles
            UNION ALL SELECT 'clash',count(clash) FROM battles"""))
        guards = db.execute("""SELECT count(*) FROM (SELECT profile,guard,lag FROM guard_controls
            JOIN battles USING(capture) GROUP BY profile,guard,lag HAVING
            sum(role='immediate' AND result='hit')>=3 AND sum(role='delayed' AND result='guard')>=3
            AND sum(CASE WHEN role='immediate' THEN result!='hit' ELSE result!='guard' END)=0)""").fetchone()[0]
    finally:
        db.close()
    edges = [(f,key,pose,round(d*SCALE)-max(r[1] for r in shapes[sha]),actual,sha)
             for f,key,pose,d,actual,sha in rows if shapes.get(sha)]
    adjusted = {r[-1]:(r[-3],r[-2]) for r in evaluate(edges)}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['留出角色','英格丽德相对按键','出手前对手动作','起始距离','实测','模型','核对','SHA256','静态框模型','框核对','受击框前沿校准','校准核对'])
    counts = Counter()
    unique = {}
    boxes = {}
    calibrated = {}
    for row in evaluate(rows):
        fighter, button, stance, gap, result, guess, outcome, sha = row
        geo = geometry(sweeps[button],fighter,round(gap*SCALE),shapes.get(sha))
        code = result_code(geo,result)
        boxes.setdefault(row[:4],set()).add(code)
        correction,check = adjusted.get(sha,('insufficient','insufficient'))
        calibrated.setdefault(row[:4],set()).add(check)
        writer.writerow([*row,geo,code,correction,check])
        counts[row[-2]] += 1
        unique.setdefault(row[:4],set()).add(row[-2])
    save(out/'decision-audit.csv',buf.getvalue().encode('utf-8-sig'))
    report = dict(build=meta['build'], neutral_trials=len(rows), counts=counts,
                  unique_cases=len(unique), unique_counts=Counter(next(iter(v)) if len(v)==1 else 'conflict'
                  for v in unique.values()), geometry_unique=Counter(next(iter(v)) if len(v)==1 else 'conflict' for v in boxes.values()),
                  calibrated_unique=Counter(next(iter(v)) if len(v)==1 else 'conflict' for v in calibrated.values()),
                  known_flags=flags, paired_guard_groups=guards,
                  scenarios=[dict(kind=k,result=r,delay=d,trials=n,opponents=p) for k,r,d,n,p in scenarios],
                  scope='Scripted neutral hit/miss only. Held fighter excluded. Delay is extra wait after anchor. No CPU matches evaluated.')
    save(out/'decision-audit.json',encode(report).encode())
    print({k:v for k,v in report.items() if k!='scenarios'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive.resolve())
