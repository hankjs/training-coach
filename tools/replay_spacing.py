"""Replay archived measurements through the shipping Lua adviser, offline."""
import argparse
import json
import subprocess
import shutil
from collections import Counter
from pathlib import Path

if __package__:
    from .compile_spacing import ROOT
    from .evidence_store import digest, encode, save
else:
    from compile_spacing import ROOT
    from evidence_store import digest, encode, save


# Exercise slot selection and facing independently. Synthetic transforms are not new captures.
PARITY = """
local function variant(frames,side,reflect)
    local copy=require('FootworkCoach/util').copy(frames)
    for _,s in ipairs(copy)do
        if side==2 then s.players[1],s.players[2]=s.players[2],s.players[1]end
        for i,p in ipairs(s.players)do
            if p.side then p.side=i end
            if reflect then
                p.x=-p.x;p.facing_right=not p.facing_right
                local m=p.input_absolute
                if m then p.input_absolute=m+bit.band(m,4)-bit.band(m,8)/2 end
                for _,name in ipairs({'strike','hurt','other'})do
                    for _,v in ipairs(p.boxes and p.boxes[name] or {})do
                        v.left,v.right=-v.right,-v.left
                    end
                end
            end
        end
    end
    return copy
end
local function compare(frames,run)
    local base=run(variant(frames,1,false),1)
    for _,pair in ipairs({{1,true},{2,false},{2,true}})do
        local actual=run(variant(frames,pair[1],pair[2]),pair[1])
        assert(actual==base,'side '..pair[1]..' reflect '..tostring(pair[2])..' got '..tostring(actual)..' expected '..tostring(base))
    end
    print(base)
end
"""


def literal(v):
    if isinstance(v,dict):
        return '{'+','.join('['+literal(k)+']='+literal(x) for k,x in v.items())+'}'
    if isinstance(v,list):
        return '{'+','.join(map(literal,v))+'}'
    if v is None:
        return 'nil'
    if isinstance(v,str) and any(ord(c)<32 for c in v):
        raise ValueError('control byte')
    return encode(v)


def run(archive):
    out = archive/'derived'
    pack = json.loads((out/'lesson_profiles.json').read_bytes())
    audit = json.loads((out/'spacing-audit.json').read_bytes())
    curriculum = json.loads((ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_bytes())['curriculum']
    curriculum.update(order=['ingrid'],by_id={'32':'ingrid'},characters={'ingrid':curriculum['characters']['ingrid']})
    program = ["""package.path='./reframework/autorun/?.lua;'..package.path
local Profiles=require('FootworkCoach/lesson_profiles')
local Adviser=require('FootworkCoach/lesson_adviser')
local pack="""+literal(pack)+"""
local db=Profiles.new(function()return pack end)
assert(db:reload())
local a=Adviser.new({}, {curriculum="""+literal(curriculum)+"""}):set_profiles(db)
assert(a.reference)
"""+PARITY+"""
local function trial(prev,s,id,move)
  compare({prev,s},function(data,side)
    local prev,s=data[1],data[2]
    a:reset()
    a:update(prev,side,{spacing=true},true)
    local point=a:update(s,side,{spacing=true},true)
    local plan=false
    for _,o in ipairs(point and point.options or {}) do
        if o.id==id and o.plan then plan=true end
    end
    local projection=db:projection(s,side,{dx=0})
    local predicted=-1
    if projection then
        for _,m in ipairs(pack.reach)do
            if m.action==move and m.build==s.build_label then predicted=0 end
        end
        for _,hit in ipairs(projection.intersections)do
            if hit.action==move then predicted=hit.frame end
        end
    end
    return (plan and '1' or '0')..string.char(9)..predicted
  end)
end"""]
    dependencies = [Path(__file__),Path(shutil.which('luajit')),*sorted((ROOT/'reframework/autorun/FootworkCoach').glob('*.lua'))]
    version = digest(encode([digest(p.read_bytes()) for p in dependencies]+
                            [digest(program[0].encode()),digest(encode(audit).encode())]).encode())
    history = archive/'replays'
    history.mkdir(exist_ok=True)
    cache = history/(version+'.json')
    records = []
    lines = []
    def flush():
        if len(program)==1:
            return
        result = subprocess.run(['luajit','-'],cwd=ROOT,input='\n'.join(program),text=True,capture_output=True)
        if result.returncode:
            raise RuntimeError(f"spacing replay after {len(lines)} rows: {result.stderr}")
        batch=result.stdout.splitlines()
        if len(batch)!=len(program)-1:
            raise ValueError('unexpected number of replay results')
        lines.extend(batch)
        del program[1:]

    groups = [(p['id'],p['option_id'],p['own_action_id'],audit['accepted'][p['id']]) for p in pack['profiles'] if p['topic']=='spacing']
    groups.extend((None,None,p['binding'][4],p['trials']) for p in audit['pending'])
    ranges = {p['id']:(p['distance_min'],p['distance_max']) for p in pack['profiles']}
    for profile,option,move,items in groups:
        for item in items:
            name = item['file']
            if Path(name).name!=name:
                raise ValueError('not a filename')
            data = (archive/'raw'/name).read_bytes()
            if digest(data)!=item['sha256']:
                raise ValueError('changed trace '+name)
            if cache.exists():
                continue
            trace = json.loads(data)
            i = trace['trial']['walk']+trace['trial']['wait']
            frames = trace['frames']
            program.append('trial('+','.join(map(literal,(frames[i-1],frames[i],option,move)))+')')
            if len(program)>128:
                flush()
            records.append(dict(sha256=item['sha256'],profile=profile,move=move,
                                opponent=frames[i]['players'][1]['character'],contact=item['contact'],
                                target_action=frames[i]['players'][1]['action_id'],distance=item['distance'],
                                in_range=profile is not None and ranges[profile][0]<=item['distance']<=ranges[profile][1],
                                hit=item['contact'] is not None))
    if cache.exists():
        payload = cache.read_bytes()
        report = json.loads(payload)
        if report['version']!=version:
            raise ValueError('replay cache mismatch')
        save(out/'adviser-replay.json',payload)
        print('cached',report['counts'])
        return bool(report['counts'].get('mismatch') or not report['records'])
    flush()
    counts = Counter()
    for row,line in zip(records,lines,strict=True):
        line,elapsed = line.split()
        predicted = int(elapsed)
        row['projection_known'] = predicted>=0
        row['projected_contact'] = predicted if predicted>0 else None
        if predicted<0:
            counts['projection_unknown'] += 1
        else:
            counts['projection_checked'] += 1
            if row['projected_contact']!=row['contact']:
                counts['projection_difference'] += 1
        if row['profile'] is None:
            row['offered'] = None
            continue
        if line not in ('0','1'):
            raise ValueError(line)
        row['offered'] = line=='1'
        counts['hit' if row['hit'] else 'miss'] += 1
        if row['hit'] and not row['in_range']:
            counts['hit_outside_profile'] += 1
        if row['offered']!=(row['hit'] and row['in_range']):
            counts['mismatch'] += 1
    report = dict(version=version,scope='offline in-sample adviser replay, no UI or execution',counts=counts,records=records,
                  pack_sha256=digest((out/'lesson_profiles.json').read_bytes()))
    report['counter_verified'] = False
    payload = encode(report).encode()
    save(cache,payload,True)
    save(out/'adviser-replay.json',payload)
    print(dict(counts))
    return bool(counts['mismatch'] or not records)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    raise SystemExit(run(parser.parse_args().archive))
