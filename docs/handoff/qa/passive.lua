-- Temporary QA observer. Level and controller selection need separate menu evidence.
-- Never pauses, loads, or sends inputs. Only accepts a local training session.
local R=require('FootworkCoach/lesson_runtime')
local new=R.new
local r
R.new=function(...)r=new(...);return r end
local base='FootworkCoach/native_moves/'
local q={state='idle'}
local frames,deadline
local function finish(err)
 q.state='idle';q.error=err;frames=nil
 json.dump_file(base..'status.json',q)
end
local function tick()
 if not r then return end
 if not frames then
  local c=json.load_file(base..'run.json')
  if not c or not c.id or c.id==q.id or c.observe~=true then return end
  assert(type(c.id)=='number' and c.id>0 and c.id%1==0)
  assert(json.dump_file(base..'run.json',{}))
  frames={};deadline=os.time()+40
  q={id=c.id,state='watch',trial=1}
  json.dump_file(base..'status.json',q)
 end
 local s=r.adapter:snapshot()
 assert(s.context and s.context.mode==2 and require('FootworkCoach/core').allowed(s.context),'training only')
 assert(s.build_label=='steam-build:26450656' and s.battle_instance and not s.paused and not s.recording_playing)
 assert(not r.config.enabled and not r.lesson.panel and not r.input.demo and not r.input.pending)
 local a,b=s.players[1],s.players[2]
 assert(a.character==32 and a.style=='modern' and b.character==10 and b.style=='classic')
 assert(os.time()<deadline and a.input_absolute==0)
 if #frames>0 then
  local last=frames[#frames]
  assert(last.battle_instance==s.battle_instance and last.segment_key==s.segment_key)
  if last.source_frame==s.source_frame then return end
  assert(s.source_frame==last.source_frame+1)
 end
 frames[#frames+1]=s
 if #frames==600 then
  local path=base..'passive-'..q.id..'-1.json'
  assert(json.dump_file(path,{trial={kind='passive'},frames=frames}))
  q.paths={path};finish()
 end
end
re.on_pre_application_entry('LateUpdateBehavior',function()
 local ok,e=pcall(tick);if not ok then finish(tostring(e)) end
end)
re.on_script_reset(function()if frames then finish('reset')end end)
