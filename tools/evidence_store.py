"""Archive private Deck captures and incrementally index frame-dependent reach."""
import argparse
import csv
import hashlib
import inspect
import json
import os
import sqlite3
import tempfile
from pathlib import Path

if __package__:
    from . import compile_spacing, audit_native_roster, reach_model, spacing_bounds, distance_plan, effect_references, effect_coverage, whiff_trials, block_trials, defense_trials, cancel_lessons, matchup_summary, attack_variants, distance_guide, impact_trials, approach_trials
else:
    import compile_spacing, audit_native_roster, reach_model, spacing_bounds, distance_plan, effect_references, effect_coverage, whiff_trials, block_trials, defense_trials, cancel_lessons, matchup_summary, attack_variants, distance_guide, impact_trials, approach_trials


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def save(path, payload, immutable=False):
    if path.exists():
        if path.read_bytes() == payload:
            return
        if immutable:
            raise ValueError(f'changed capture {path.name}')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    try:
        if immutable:
            os.link(f.name, path)
        else:
            os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS trials(
        version TEXT, sha TEXT, build TEXT, opponent INTEGER, move INTEGER,
        start_action INTEGER, target_action INTEGER, distance REAL, contact INTEGER,
        binding TEXT, sample TEXT, PRIMARY KEY(version,sha));
    CREATE TABLE IF NOT EXISTS windows(
        version TEXT, build TEXT, target TEXT, style INTEGER, action INTEGER,
        frame_lo INTEGER, frame_end_exclusive INTEGER, move INTEGER, elapsed INTEGER,
        intervals TEXT, PRIMARY KEY(version,build,target,style,action,frame_lo,move,elapsed));
    CREATE TABLE IF NOT EXISTS jobs(
        version TEXT, build TEXT, target TEXT, style INTEGER, move INTEGER, source TEXT,
        trajectory TEXT, PRIMARY KEY(version,build,target,style,move));
    CREATE TABLE IF NOT EXISTS files(
        sha TEXT, name TEXT, PRIMARY KEY(sha,name));
    """)


class WhiffCache:
    def __init__(self, db, build, validator=whiff_trials.inspect, mode=""):
        self.db, self.build, self.reused = db, build, 0
        self.version = digest((mode+inspect.getsource(validator)+encode(compile_spacing.MOVES)
                               +inspect.getsource(compile_spacing.require)).encode())
        db.execute('''CREATE TABLE IF NOT EXISTS sweeps(version TEXT, build TEXT, sha TEXT,
                   opponent INTEGER, action INTEGER, distance REAL, sample TEXT, PRIMARY KEY(version,build,sha))''')

    def get(self, sha):
        row=self.db.execute('SELECT sample FROM sweeps WHERE version=? AND build=? AND sha=?',
                            (self.version,self.build,sha)).fetchone()
        if row:
            self.reused+=1
            return json.loads(row[0])

    def put(self, sha, row):
        self.db.execute('INSERT INTO sweeps VALUES (?,?,?,?,?,?,?)',
                        (self.version,self.build,sha,row['opponent'],row['sweep'],row['distance'],encode(row)))


class Cache:
    def __init__(self, db, version):
        self.db, self.version, self.reused = db, version, 0

    def get(self, sha):
        result = self.db.execute('SELECT binding,sample FROM trials WHERE version=? AND sha=?',
                                 (self.version,sha)).fetchone()
        if result:
            self.reused += 1
            row = json.loads(result[1])
            if row['sweep']:
                row['sweep'] = tuple((n,tuple(map(tuple,boxes))) for n,boxes in row['sweep'])
            return tuple(json.loads(result[0])),row

    def put(self, sha, result):
        key, row = result
        self.db.execute('INSERT INTO trials VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                        (self.version,sha,key[0],key[1],key[4],key[2],key[3],
                         row['distance'],row['contact'],encode(key),encode(row)))


def spans(action, rects, sweep):
    # Adjacent frames with the same active set share one result. End semantics
    # are provisional. No row outside sampled key ranges implies unknown.
    cuts = sorted({k[f] for k in action['keys'] or [] if k['type']=='DamageCollisionKey'
                   for f in ('start_frame','end_frame')})
    for lo, end in zip(cuts,cuts[1:]):
        for elapsed, boxes in sweep:
            r = reach_model.timeline(action,rects,[(elapsed,boxes)],lo-elapsed)[0]
            intervals = r.get('target_x_from_attack_origin_at_contact_if_grounded')
            yield action['action_id'],lo,end,elapsed,None if intervals is None else encode(intervals)


def index(db, version, cid, source, record, model):
    if record['build_label'] != model['build']:
        raise ValueError('build mismatch')
    key = (version,model['build'],cid,record['fab_style_id'],model['action'])
    fingerprint = (source,digest(encode(model['sweep']).encode()))
    where = ' WHERE version=? AND build=? AND target=? AND style=? AND move=?'
    if db.execute('SELECT source,trajectory FROM jobs'+where,key).fetchone() == fingerprint:
        return False
    rects = {(r['rect_list_id'],r['rect_id']):r for r in record['rects'] or []}
    db.execute('DELETE FROM windows'+where,key)
    db.executemany('INSERT INTO windows VALUES (?,?,?,?,?,?,?,?,?,?)',
        ((*key[:4],action,lo,end,key[4],elapsed,values) for a in record['actions'] or []
         for action,lo,end,elapsed,values in spans(a,rects,model['sweep'])))
    db.execute('INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?,?)', key+fingerprint)
    return True


def window_model_version():
    return digest(''.join(inspect.getsource(f) for f in
        (spans, index, reach_model.timeline, reach_model.damage_collision_kind,
         reach_model.overlap_distances, reach_model.union)).encode())


def inventory(db, destination, roster, pack, build, version):
    """Index all native action definitions including actions with no collision keys."""
    db.executescript("""
    CREATE TABLE IF NOT EXISTS native_actions(sha TEXT,action INTEGER,timing TEXT,keys_json TEXT,PRIMARY KEY(sha,action));
    CREATE TABLE IF NOT EXISTS native_rects(sha TEXT,list_id INTEGER,rect_id INTEGER,x INTEGER,y INTEGER,half_width INTEGER,half_height INTEGER,PRIMARY KEY(sha,list_id,rect_id));
    CREATE TABLE IF NOT EXISTS native_current(build TEXT,fighter TEXT,style INTEGER,sha TEXT,PRIMARY KEY(build,fighter,style));
    CREATE VIEW IF NOT EXISTS actions AS SELECT build,fighter,style,action,timing,keys_json,sha FROM native_current JOIN native_actions USING(sha);
    CREATE VIEW IF NOT EXISTS rectangles AS SELECT build,fighter,style,list_id,rect_id,x,y,half_width,half_height,sha FROM native_current JOIN native_rects USING(sha);
    """)
    with db:
        db.execute('DELETE FROM native_current WHERE build=?',(build,))
        for cid,c in roster['characters'].items():
            for name,sha in c['sources'].items():
                raw=(destination/'raw'/name).read_bytes()
                if digest(raw)!=sha:
                    raise ValueError('source changed '+name)
                row=json.loads(raw)
                db.execute('INSERT INTO native_current VALUES (?,?,?,?)',(build,cid,row['fab_style_id'],sha))
                if db.execute('SELECT 1 FROM native_actions WHERE sha=? LIMIT 1',(sha,)).fetchone():continue
                db.executemany('INSERT OR IGNORE INTO native_actions VALUES (?,?,?,?)',((sha,a['action_id'],json.dumps(a['action_frame']),json.dumps(a['keys']))for a in row['actions'] or []))
                db.executemany('INSERT OR IGNORE INTO native_rects VALUES (?,?,?,?,?,?,?)',((sha,r['rect_list_id'],r['rect_id'],r['OffsetX'],r['OffsetY'],r['SizeX'],r['SizeY'])for r in row['rects'] or []))
    if db.execute('SELECT count(*) FROM actions WHERE build=?',(build,)).fetchone()[0]!=roster['action_entries']:
        raise ValueError('incomplete action index')
    with (destination/'derived'/'coverage.csv').open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.writer(f);w.writerow(['游戏版本','对手编号','对手','形态数','动作条目','矩形','站弱对站姿命中','站弱对站姿挥空','实测最远命中','实测最近挥空','中立方案数','已验证确反数'])
        for cid,c in roster['characters'].items():
            row=db.execute('SELECT count(contact),count(*)-count(contact),max(iif(contact is not null,distance,null)),min(iif(contact is null,distance,null)) FROM trials WHERE version=? AND build=? AND opponent=? AND move=612 AND target_action IN (1,2,3)',(version,build,cid)).fetchone()
            w.writerow([build,cid,c['name'],len(c['style_actions']),sum(c['style_actions'].values()),c['rects'],*row,sum(str(p['opponent_character'])==cid for p in pack['profiles']),
                        sum(str(p['opponent_character'])==cid and p.get('counter_verified') is True for p in pack['profiles'])])


def update(input_dir, destination, build, excluded):
    raw, out = destination/'raw', destination/'derived'
    for path in (raw,out):
        path.mkdir(parents=True,exist_ok=True)
    if (out/'metadata.json').exists() and json.loads((out/'metadata.json').read_bytes())['build']!=build:
        raise ValueError('use a separate archive for this build')
    for pattern in ('air-*.json','dash-*.json','impact-*.json','defend-*.json','block-*.json','counter-*.json','measure-*.json','*-r*-s*.json'):
        for f in input_dir.glob(pattern):
            payload = f.read_bytes()
            if not (raw/f.name).exists():
                # Never reserve an immutable name with a partial transfer.
                json.loads(payload)
            save(raw/f.name,payload,True)
    knowledge = json.loads((compile_spacing.ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_bytes())
    curriculum = knowledge['curriculum']
    roster = {str(c['character_id']):key for key,c in curriculum['characters'].items() if key not in excluded}
    report = audit_native_roster.summarize(raw.glob('*-r*-s*.json'),build,roster)
    report['excluded'] = excluded
    # Changing trial validation must not invalidate unrelated geometry.
    version = digest((encode(compile_spacing.MOVES)+''.join(inspect.getsource(f) for f in
        (compile_spacing.inspect,compile_spacing.build_supports_push,compile_spacing.require,reach_model.extract,Cache))).encode())
    windows_version = window_model_version()
    db = sqlite3.connect(destination/'evidence.sqlite3')
    schema(db)
    with db:
        cache = Cache(db,version)
        db.executemany('INSERT OR IGNORE INTO files VALUES (?,?)',
                       ((digest(f.read_bytes()),f.name) for f in raw.glob('*.json')))
        pack,audit = compile_spacing.compile_files(raw.glob('measure-*.json'),curriculum,cache)
        if db.execute('SELECT 1 FROM trials WHERE version=? AND build<>? LIMIT 1',(version,build)).fetchone():
            raise ValueError('mixed builds in archive')
        variants=attack_variants.Index()
        jobs = reused = 0
        for cid,group in report['characters'].items():
            for name,sha in group['sources'].items():
                record = json.loads((raw/name).read_bytes())
                variants.add(cid,sha,record)
                for m in pack['reach']:
                    if index(db,windows_version,cid,sha,record,m):
                        jobs += 1
                    else:
                        reused += 1
        metadata = dict(build=build,version=version,windows_version=windows_version,attacker='32:modern:right',unit='native_x',
                        evidence_level='reference',counter_verified=False,
                        distance='grounded target root at contact relative to attacker starting root',
                        bounds='provisional [frame_lo,frame_end_exclusive), NULL or absent unknown, [] no overlap')
    inventory(db,destination,report,pack,build,version)
    plan=distance_plan.stationary(db,metadata,report,pack['reach'])
    save(out/'distance-plan.json',(encode(plan)+'\n').encode())
    with db:
        whiff_cache=WhiffCache(db,build)
        responses,whiffs=whiff_trials.compile_files(raw.glob('counter-*.json'),build,curriculum,whiff_cache)
        block_cache=WhiffCache(db,build,block_trials.inspect)
        guarded,blocks=block_trials.compile_files(raw.glob('block-*.json'),build,curriculum,block_cache)
        defense_cache=WhiffCache(db,build,block_trials.inspect,'defense')
        defenses=defense_trials.compile_files(raw.glob('defend-*.json'),build,blocks,defense_cache)
        defense_trials.attach(guarded,defenses)
        metadata.update(sweep_version=whiff_cache.version,block_version=block_cache.version,
                        defense_version=defense_cache.version)
    db.close()
    save(out/'guard-comparisons.csv',defense_trials.comparisons(defenses,report))
    save(out/'defense-trials.csv',defense_trials.table(defenses,report))
    save(out/'defense-trials.json',(encode(defenses)+'\n').encode())
    save(out/'block-trials.csv',block_trials.table(blocks,report))
    save(out/'block-trials.json',(encode(blocks)+'\n').encode())
    bounds,csv_data = spacing_bounds.reports(pack,audit)
    save(out/'spacing-bounds.csv',csv_data)
    save(out/'spacing-bounds.json',(encode(bounds)+'\n').encode())
    effects,table = spacing_bounds.effects(pack,audit,knowledge,bounds)
    references=effect_references.roster_table(knowledge,report)
    keys,events=variants.tables(report,effects)
    save(out/'attack-variants.csv',keys)
    commands=json.loads((compile_spacing.ROOT/'reframework/data/FootworkCoach/command_candidates.json').read_bytes())
    save(out/'variant-review.csv',variants.review(report,commands))
    save(out/'hit-variants.csv',events)
    save(out/'hit-effects.csv',table)
    save(out/'distance-changes.csv',spacing_bounds.changes_csv(effects,report))
    save(out/"effect-coverage.csv",effect_coverage.summary(report,pack,bounds,effects))
    save(out/"roster-effect-references.csv",references)
    save(out/"effect-references.csv",effect_references.table(effects))
    save(out/'hit-effects.json',(encode(effects)+'\n').encode())
    save(out/'whiff-trials.csv',whiff_trials.table(whiffs,report))
    save(out/'whiff-trials.json',(encode(whiffs)+'\n').encode())
    impacts,impact_audit=impact_trials.compile_files(raw.glob('impact-*.json'),build)
    save(out/'impact-trials.json',(encode(impact_audit)+'\n').encode())
    save(out/'impact-trials.csv',impact_trials.table(impact_audit))
    approaches,approach_audit=approach_trials.compile_files([*raw.glob('air-*.json'),*raw.glob('dash-*.json')],build,curriculum)
    save(out/'approach-trials.json',(encode(approach_audit)+'\n').encode())
    save(out/'approach-trials.csv',approach_trials.table(approach_audit,report))
    save(out/'distance-guide.html',distance_guide.render(report,effects,references,impact_audit,approach_audit))
    pack['profiles'].extend(responses+guarded+impacts+approaches)
    cancels=cancel_lessons.compile_files(destination,build)
    if cancels:
        pack['cancels']=cancels
    save(out/'matchup-summary.csv',matchup_summary.table(report,pack,bounds,effects,whiffs,blocks,defenses))
    # Keep the exact pack and evidence behind previous installations.
    for name in ('lesson_profiles','spacing-audit'):
        previous = out/(name+'.json')
        if previous.exists():
            history = destination/'history'/name
            history.mkdir(parents=True,exist_ok=True)
            data = previous.read_bytes()
            save(history/(digest(data)+'.json'),data,True)
    for key,value in [('roster',report),('spacing-audit',audit),('lesson_profiles',pack),('metadata',metadata)]:
        save(out/(key+'.json'),(encode(value)+'\n').encode())
    print(dict(cached_trials=cache.reused,cached_sweeps=whiff_cache.reused,cached_blocks=block_cache.reused,guard_pairs=len(defenses["pairs"]),block_profiles=len(guarded),whiff_profiles=len(responses),new_jobs=jobs,cached_jobs=reused,profiles=len(pack['profiles']),
               missing=report['missing'],errors=report['errors'],rejected=len(audit['rejected'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--build',required=True)
    parser.add_argument('--exclude',nargs='*',default=[])
    args = parser.parse_args()
    update(args.input,args.destination,args.build,args.exclude)
