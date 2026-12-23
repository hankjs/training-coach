"""Replay actual sweep startups through the Lua adviser with the local pack."""
import argparse
import json
import subprocess
import shutil
from pathlib import Path
if __package__:
    from .replay_spacing import PARITY, ROOT, literal, digest, encode, save
else:
    from replay_spacing import PARITY, ROOT, literal, digest, encode, save


def run(archive, block=False):
    name='block' if block else 'whiff'
    out=archive/'derived'
    pack=json.loads((out/'lesson_profiles.json').read_bytes())
    audit=json.loads((out/(name+'-trials.json')).read_bytes())
    curriculum=json.loads((ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_bytes())['curriculum']
    expected={sha:name for name,hashes in audit['accepted'].items() for sha in hashes}
    program=["""package.path='./reframework/autorun/?.lua;'..package.path
local Profiles=require('FootworkCoach/lesson_profiles')
local Adviser=require('FootworkCoach/lesson_adviser')
local pack="""+literal(pack)+"""
local db=Profiles.new(function()return pack end)
assert(db:reload())
local a=Adviser.new({}, {curriculum="""+literal(curriculum)+"""}):set_profiles(db)
assert(a.reference)
"""+PARITY+"""
local function trial(mask,frames)
  compare(frames,function(frames,side)
    a:reset()
    local point
    for _,s in ipairs(frames)do point=a:update(s,side,{whiff=true},true) end
    if point then
        frames[#frames].paused=true
        point=assert(a:revalidate(point,frames[#frames]))
    end
    local result='-'
    for _,o in ipairs(point and point.options or {})do
        if o.plan and o.plan.steps[1].relative_mask==mask and o.feasibility and o.feasibility.runtime_verified then
            assert(result=='-' and not o.feasibility.counter_verified)
            result=o.feasibility.profile_id
        end
    end
    return result
  end)
end"""]
    if block:
        program[0]=program[0].replace('{whiff=true}','{punish=true}')
    dependencies=[Path(__file__),Path(shutil.which('luajit')),*sorted((ROOT/'reframework/autorun/FootworkCoach').glob('*.lua'))]
    version=digest(encode([digest(p.read_bytes()) for p in dependencies]+[digest(program[0].encode())]).encode())
    history=archive/'replays'/name/version
    history.mkdir(parents=True,exist_ok=True)
    rows=[]
    pending=[]
    def flush():
        result=subprocess.run(['luajit','-'],input='\n'.join(program),cwd=ROOT,text=True,capture_output=True)
        if result.returncode:
            raise ValueError(result.stderr)
        for (path,row),actual in zip(pending,result.stdout.splitlines(),strict=True):
            row.update(actual=actual)
            save(path,encode(row).encode())
        del program[1:]
        pending.clear()
    reused=0
    for r in audit['trials']:
        if not r['reply']:
            continue
        data=(archive/'raw'/Path(r['file']).name).read_bytes()
        if digest(data)!=r['sha256']:
            raise ValueError('capture changed')
        row=dict(sha256=r['sha256'],mask=r['reply'],expected=expected.get(r['sha256'],'-'))
        rows.append(row)
        path=history/(digest(encode(r).encode())+'.json')
        if path.exists():
            cached=json.loads(path.read_bytes())
            if all(cached.get(k)==v for k,v in row.items()) and isinstance(cached.get('actual'),str):
                reused+=1
                row.update(actual=cached['actual'])
                continue
        pending.append((path,row))
        frames=json.loads(data)['frames'][r['walk']+r['wait']:r['trigger']+1]
        # REFramework encodes empty Lua tables as null.
        for frame in frames:
            for player in frame['players']:
                boxes=player.get('boxes')
                if boxes:
                    for field in ('strike','hurt','other'):
                        if boxes[field] is None:
                            boxes[field]=[]
        program.append('trial('+str(r['reply'])+','+literal(frames)+')')
        if len(pending)>=48:
            flush()
    if pending or not rows:
        flush()
    bad=sum(row['expected']!=row['actual'] for row in rows)
    save(out/(name+'-replay.json'),encode(dict(rows=rows,mismatches=bad,version=version,pack_sha256=digest((out/'lesson_profiles.json').read_bytes()))).encode())
    print(len(rows),name,reused,'cached,','trials,',len(expected),'expected offers,',bad,'mismatches')
    return bool(bad)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    archive=parser.parse_args().archive
    raise SystemExit(any([run(archive),run(archive,True)]))
