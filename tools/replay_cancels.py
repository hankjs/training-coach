"""Replay the exact training prefixes and test revocation at the paused frame."""
import argparse
import json
import subprocess
from pathlib import Path
if __package__:
    from .replay_spacing import PARITY, ROOT, literal, digest, encode, save
else:
    from replay_spacing import PARITY, ROOT, literal, digest, encode, save


def run(root):
    out=root/'derived'
    pack=json.loads((out/'lesson_profiles.json').read_bytes())
    labels={sha:e['frame'] for e in pack.get('cancels',[]) for sha in e['sources']}
    traces=[]
    program=["""package.path='./reframework/autorun/?.lua;'..package.path
local Profiles=require('FootworkCoach/lesson_profiles')
local Adviser=require('FootworkCoach/lesson_adviser')
local Lesson=require('FootworkCoach/lesson')
local pack="""+literal(pack)+"""
local db=Profiles.new(function()return pack end)
assert(db:reload())
local a=Adviser.new({},{}):set_profiles(db)
"""+PARITY+"""
local function play(frames,side)
    a:reset()
    local point
    for i,s in ipairs(frames)do
        point=a:update(s,side,{confirm=true},true)
        if i<#frames then assert(not point or not point.cancel_source)end
    end
    return point
end
local function trial(frames,sha)
    compare(frames,function(frames,side)
    local s=frames[24]
    local point=assert(play(frames,side),'measured cancel missing')
    assert(point.cancel_source and point.topic=='confirm')
    local lesson=Lesson.new()
    assert(lesson:configure('coach',{confirm=true}))
    assert(lesson:offer(point,s))
    s.paused=true
    local checked=assert(a:revalidate(point,s))
    assert(lesson:refresh_paused(checked,s))
    assert(#checked.options==1 and checked.options[1].plan.steps[1].relative_mask==288)
    local me=s.players[side]
    me.super=0;assert(not a:revalidate(point,s));me.super=30000
    me.hitstop=me.hitstop-1;assert(not a:revalidate(point,s));me.hitstop=me.hitstop+1
    s.paused=false
    for _,change in ipairs({{1,1,'x',-0.03},{10,1,'input_relative',256},{13,1,'facing_right',not me.facing_right},
        {18,2,'hp',9876},{22,2,'hitstop',99}})do
        local player=frames[change[1]].players[change[2]==1 and side or 3-side]
        local key=change[3];local old=player[key];player[key]=change[4]
        local bad=play(frames,side);assert(not bad or not bad.cancel_source)
        player[key]=old
    end
    return sha
    end)
end"""]
    for path in sorted((root/'cancels').glob('cancel-window-*.json')):
        raw=path.read_bytes()
        sha=digest(raw)
        if sha not in labels:
            continue
        sample=json.loads(raw)
        base=sample['summary']['start']-2
        frames=sample['frames'][base:base+24]
        for s in frames:
            for player in s['players']:
                boxes=player.get('boxes')
                if boxes:
                    for k in ('strike','hurt','other'):
                        boxes[k]=boxes.get(k) or []
        program.append('trial('+literal(frames)+','+literal(sha)+')')
        traces.append(sha)
    if set(traces)!=set(labels):
        raise ValueError('missing local cancel capture')
    result=subprocess.run(['luajit','-'],input='\n'.join(program),cwd=ROOT,text=True,capture_output=True)
    if result.returncode or result.stdout.splitlines()!=traces:
        raise ValueError(result.stderr)
    save(out/'cancel-replay.json',encode(dict(sources=labels,mutations_per_trace=7,
         pack_sha256=digest((out/'lesson_profiles.json').read_bytes()),combo_verified=False)).encode())
    print(len(traces),'matching prefixes,',7*len(traces),'rejected mutations')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    run(parser.parse_args().archive)
