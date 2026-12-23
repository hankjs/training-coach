"""Check DI, jump and dash openers and paused frame using unmodified local trial snapshots."""
import argparse
import json
import subprocess
from pathlib import Path
if __package__:
    from .replay_spacing import PARITY, ROOT, literal, digest, encode, save
else:
    from replay_spacing import PARITY, ROOT, literal, digest, encode, save


def prediction(profiles,r):
    for p in profiles:
        if (p['topic']!=r.get('kind','impact') or p['opponent_character']!=r.get('opponent',10)
                or p['own_start_action_id']!=r['own'] or p.get('target_hp',10000)!=r.get('hp',10000)):
            continue
        fields=['distance','own_frame','opponent_frame','opponent_y','opponent_dx','opponent_dy']
        if all(p[k+'_min']<=r.get(k,0)<=p[k+'_max'] for k in fields):
            return p['id']
    return '-'


def run(root,approach=False):
    name='approach' if approach else 'impact'
    out=root/'derived'
    payload=(out/'lesson_profiles.json').read_bytes()
    audit=json.loads((out/(name+'-trials.json')).read_bytes())
    profiles=json.loads(payload)['profiles']
    cmd=json.loads((ROOT/'reframework/data/FootworkCoach/command_candidates.json').read_bytes())
    characters={}
    for k in {'32'}|{str(r.get('opponent',10)) for r in audit['trials']}:
        char=cmd['characters'][k]
        characters[k]=dict(char,actions={i:a for i,a in char['actions'].items() if k=='32' or i in ('17','855','862')})
    curriculum=json.loads((ROOT/'reframework/data/FootworkCoach/knowledge_pack.json').read_bytes())['curriculum']
    curriculum.update(order=['ingrid'],by_id={'32':'ingrid'},characters={'ingrid':curriculum['characters']['ingrid']})
    program=["""package.path='./reframework/autorun/?.lua;'..package.path
local Profiles=require('FootworkCoach/lesson_profiles')
local Adviser=require('FootworkCoach/lesson_adviser')
local pack="""+literal(json.loads(payload))+"""
local db=Profiles.new(function()return pack end)
assert(db:reload())
local a=Adviser.new({},{curriculum="""+literal(curriculum)+"""},{characters="""+literal(characters)+"""}):set_profiles(db)
local function offered(p)
 for _,o in ipairs(p and p.options or {})do
  if o.plan and o.feasibility and o.feasibility.runtime_verified then
   if o.id=='counter_di' then
   assert(o.plan.steps[1].relative_mask==4096 and o.plan.steps[1].frames==1 and #o.plan.steps==1) end
   return o.feasibility.profile_id
  end
 end
 return '-'
end
"""+PARITY+"""
local function play(topic,frames)
 compare(frames,function(frames,side)
 a:reset()
 local p
 for _,s in ipairs(frames)do p=a:update(s,side,{[topic]=true},true)end
 assert(p and p.topic==topic)
 local s=frames[#frames]
 s.paused=true
 local answer=offered(p)
 assert(offered(a:revalidate(p,s))==answer)
 local other=s.players[3-side];local drive=other.drive;other.drive=50000
 assert(offered(a:revalidate(p,s))=='-')
 other.drive=drive;s.paused=false
 return answer
 end)
end"""]
    rows=[]
    for r in audit['trials']:
        raw=(root/'raw'/r['file']).read_bytes()
        sha=digest(raw)
        if sha!=r['sha256']:
            raise ValueError('DI capture changed')
        data=json.loads(raw)
        t=data['trial']
        start=r['start'] if approach else t['walk']+t['wait']+1
        frames=data['frames'][start-2:start+1]
        program.append('play('+literal(r.get('kind','impact'))+','+literal(frames)+')')
        rows.append(dict(sha256=sha,expected=prediction(profiles,r)))
    result=subprocess.run(['luajit','-'],input='\n'.join(program),cwd=ROOT,text=True,capture_output=True)
    actual=result.stdout.splitlines()
    if result.returncode or len(rows)!=len(actual):
        raise ValueError(result.stderr)
    for row,value in zip(rows,actual):
        row['actual']=value
    mismatches=sum(r['actual']!=r['expected'] for r in rows)
    save(out/(name+'-replay.json'),encode(dict(pack_sha256=digest(payload),rows=rows,mismatches=mismatches)).encode())
    print(len(rows),name,'snapshots,',sum(r['expected']!='-' for r in rows),'offers,',mismatches,'mismatches')
    if mismatches:
        raise ValueError(name+' replay mismatch')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--approach',action='store_true')
    args=parser.parse_args()
    run(args.archive,args.approach)
