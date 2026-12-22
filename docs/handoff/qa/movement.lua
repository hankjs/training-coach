-- QA only. Offline training, disabled coach, explicit request, bounded single-player input plans.
-- Put the harness before FootworkCoach in autorun only during a local capture.
-- Removing run.json or resetting scripts during a trial is not a normal termination.
local R=require('FootworkCoach/lesson_runtime')
local native=require('FootworkCoach/qa_native_frames').new(sdk)
local new=R.new
local r
R.new=function(...)r=new(...);return r end
local base='FootworkCoach/native_moves/'
local state='idle'
local q={};local c,anchor,job,deadline,frames
local function save()
 q.state=state;q.time=os.time()
 json.dump_file(base..'status.json',q)
end
local function finish(err)
 native:cancel()
 if r and c then
 if err then r.restore:cancel('qa_error');r.pause:release_all()end
 r.input:cancel('measurement_finished')
 r.pause:release('measure')
 r.restore:forget_anchor()
 end
 state='idle';q.error=err;c=nil;anchor=nil;job=nil;frames=nil;save()
end
local function load(s)
 assert(not s.paused and not s.recording_playing,'restore blocked')
 local pool=r.restore:training_slot(s,false)
 assert(r.restore:stored_training_frame(pool.object)==anchor.source_frame)
 local f=r.restore:training_snapshot_api(s):get_field('FuncList')
 local lease=r.restore:borrow_training_slot(pool,'SnapShot_Load_SlotID')
 local ok,why=pcall(function()
 f:call('SnapShotLoad',true,false,false,nil)
 r.restore:call_training_flow(pool,'LoadSnapShot',lease)
 end)
 lease.cleanup_requested=true;assert(r.restore:poll_cleanup(true));assert(ok,why)
end
local function flags(s)
 local players=sdk.find_type_definition('gBattle'):get_field('Player'):get_data(nil).mcPlayer
 for i,p in ipairs(s.players)do
  local raw={}
  for _,name in ipairs({'counter_dm_flag','counter_fw_flag','counter_trg','trade_dm_flag','sp_armor','sp_armor_timer','damage_type'})do
   local ok,v=pcall(function()return players[i-1]:get_field(name)end)
   if ok and (type(v)=='number' or type(v)=='boolean')then raw[name]=v end
  end
  p.qa_flags=raw
 end
end
local function tick()
 if not r then return end
 if not c then
 local cmd=json.load_file(base..'run.json')
 if not cmd or not cmd.id or cmd.id==q.id then return end
 assert(json.dump_file(base..'run.json',{}))
 c=cmd;q={id=c.id,paths={},trial=1,style=1,loads=0,tick=0};deadline=os.time()+180;state='begin'
 end
 q.tick=q.tick+1
 local s=r.adapter:snapshot()
 assert(s.context and s.context.mode==2 and require('FootworkCoach/core').allowed(s.context) and s.players and s.battle_instance,'training required')
 local a,b=s.players[1],s.players[2]
 assert(not r.config.enabled and not r.lesson.panel and a.character==32 and a.style=='modern' and s.build_label=='steam-build:26450656','not ready')
 assert(not q.battle or q.battle==s.battle_instance,'battle changed')
 assert(os.time()<deadline,'timeout')
 q.battle=s.battle_instance
 if state=='begin' then
 q.match=s.matchup_key;q.x={a.x,b.x};q.opp=b.character;q.paused=s.paused
 if c.probe then
 flags(s);q.flags=b.qa_flags;q.source=s.source_frame;q.pose={b.input_absolute,b.action_id,b.state_name}
 local data=r.restore:training_snapshot_api(s):call('get_GameData')
 q.native={}
 for _,field in ipairs({'IsPause','IsMenuPause','IsSnapShotLoad','IsSnapShotLoadNext','IsSnapShotLoadedPause','IsMenuOpend'})do q.native[field]=data:get_field(field)end
 local pm,bits=r.pause:manager();q.bits=bits
 if c.pulse and not s.paused then assert(r.pause:acquire('pulse'));r.pause:release('pulse')end
 finish();return end
 assert(b.character==c.opp and not s.paused and b.style=='classic','wrong opponent')
 state='start'
 save()
 end
 assert(b.character==c.opp and b.style=='classic')
 if state=='start' then
 assert(c.trials and #c.trials>0 and #c.trials<=5 and a.x==-1.5 and b.x==1.5)
 assert(not s.paused and r.input.ready and not r.input.demo and not r.input.pending,'input busy')
 assert(a.input_absolute==0 and (b.input_absolute==0 or (b.input_absolute==2 and b.action_id==4 and b.state_name=='SIT')) and a.y==0 and b.y==0 and a.facing_right and not b.facing_right,'expected neutral')
 assert(r.pause:acquire('measure'));state='capture';return
 end
 if state=='capture' then
 if not s.paused or not r.pause:confirmed() then return end
 assert(r.restore:capture(s));anchor=s;q.origin=s.source_frame
 assert(r.pause:release('measure'));state='settle';save();return
 end
 if state=='settle' then
 if s.source_frame<anchor.source_frame+5 then return end
 load(s);state='load';return
 end
 if state=='load' then
 if s.source_frame<anchor.source_frame or s.source_frame>anchor.source_frame+12 then return end
 if s.source_frame<anchor.source_frame+4 then return end
 assert(not s.paused)
 assert(r.pause:acquire('measure'));state='arm';return
 end
 if state=='arm' then
 if not s.paused or not r.pause:confirmed() then return end
 local t=c.trials[q.trial]
 local steps={}
 assert(t.wait==16 or t.wait==33)
 local function add(mask,n)steps[#steps+1]={relative_mask=mask,frames=n}end
 add(0,t.wait)
 local slot=2
 if t.kind=='special' then
  slot=t.slot
  assert(((b.character==10 and slot==1) or slot==2) and #t.command>=1 and #t.command<=24)
  for _,step in ipairs(t.command)do
   local k,n=step[1],step[2]
   assert(k%1==0 and k>=0 and k<1024 and n%1==0 and n>=1 and n<=60)
   add(k,n)
  end
  assert(t.tail==150 or t.tail==450)
  add(0,t.tail)
  flags(s)
 elseif t.kind=='motion' then
 add(8,32);add(0,14);add(4,32);add(0,14)
 add(2,32);add(0,14);add(10,16);add(0,14);add(6,16);add(0,14)
 add(1,3);add(0,80);add(9,3);add(0,80);add(5,3);add(0,80)
 add(8,2);add(0,2);add(8,2);add(0,41)
 add(4,2);add(0,2);add(4,2);add(0,42)
 else
 assert(t.kind=='normals' and (t.pose=='stand' or t.pose=='crouch' or t.pose=='jump'))
 local buttons={16,32,64,128,256,512}
 if t.isolated then
  assert(t.isolated==256 or t.isolated==512)
  buttons={t.isolated}
 end
 add(8,t.isolated and 120 or 42);add(0,20)
 for _,button in ipairs(buttons)do
  if t.pose=='jump' then
   add(1,3);add(0,9);add(button,2);add(0,86)
  elseif t.pose=='crouch' then
   add(2,7);add(button+2,2);add(0,63)
  else
   add(button,2);add(0,70)
  end
 end
 end
 t.steps=steps;t.total=0;for _,step in ipairs(steps)do t.total=t.total+step.frames end
 assert(r.input:arm({steps=steps},s,slot))
 native:begin(r,s,t.total+4,3-slot,t.kind=='special' and flags or nil)
 assert(r.pause:release('measure'));state='run';return
 end
 if state=='run' then
 local status,err,diag=native:status()
 assert(status~='error',err)
 if status~='complete' then return end
 assert(not s.paused and not s.recording_playing,'interrupted at completion')
 frames=native:take()
 assert(frames[#frames].segment_key==s.segment_key,'segment changed at completion')
 local t=c.trials[q.trial]
 local path=base..t.kind..'-'..c.id..'-'..q.trial..'.json'
 q.last={native=diag,trial=q.trial,total=t.total,status=r.input.executor.status}
 assert(q.last.status=='completed')
 assert(json.dump_file(path,{trial=t,frames=frames,summary=q.last}))
 q.paths[#q.paths+1]=path
 q.trial=q.trial+1
 if not c.trials[q.trial]then state='returning';load(s) else state='settle' end
 save()
 elseif state=='returning' and s.source_frame>=anchor.source_frame+3 and s.source_frame<anchor.source_frame+20 and not s.paused then finish()end
end
re.on_pre_application_entry('LateUpdateBehavior',function()
 local ok,e=pcall(tick);if not ok then finish(tostring(e)) end
end)

re.on_script_reset(function() if c then finish('reset') end end)
