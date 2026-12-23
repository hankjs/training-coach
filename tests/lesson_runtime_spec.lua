package.path='./reframework/autorun/?.lua;'..package.path
local U=require('FootworkCoach/util')
local Executor=require('FootworkCoach/executor')
local RealRestore=require('FootworkCoach/restore')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function boot(options)
 options=options or{}
 local f={frame=0,bits=64,pad=0,network=false,mode=2,reads=0,writes=0,arms=0,handoffs=0,callbacks={},windows={},texts={},font_depth=0,ends=0,dumps={},time=100}
 local function context()return{mode=f.mode,network_checked=true,network_battle=f.network,training_verified=true,replay_verified=true,
  native_takeover_verified=f.takeover==true,takeover_side=f.takeover_side}end
 local function snapshot()
  f.reads=f.reads+1
  local function p(i)return{character=i==1 and 32 or 1,style='classic',x=i==1 and-1 or 1,y=0,hp=10000,drive=60000,
   action_id=i==1 and(f.action or 0)or 0,action_frame=f.action_frame or 0,action_total=30,
   state_name=i==1 and(f.state or'STAND')or'STAND',hitstun=0,blockstun=0,hitstop=0,facing_right=i==1}end
  return{context=context(),frame=f.frame,source_frame=f.frame,round=1,segment_key=f.segment or'fixture',battle_instance=99,
   paused=f.bits~=64,players={p(1),p(2)},objects={known=true,count=0}}
 end
 package.loaded['FootworkCoach/adapter']={new=function()return{context=context,snapshot=snapshot,capabilities={},diagnostics={}}end}
 package.loaded['FootworkCoach/lesson_input']={new=function()
  local i={ready=true,mapped_ready=true,status='fixture',reader={func_binding=function()return nil end},executor=options.demo_flow and Executor.new()or{},calibration_generation=0}
  function i:load_calibration(data)f.loaded_calibration=U.copy(data);return data~=nil end
  function i:export_calibration()return U.copy(f.calibration_payload or{schema='footwork-coach.input-calibration.v1',samples={new_sample=true}})end
  function i:read()return{raw_mask=f.pad,mask=f.pad,device=1}end
  function i:install()return true end
  function i:handoff(pad,s,side)
   f.handoffs=f.handoffs+1;self.last_handoff={raw=pad.raw_mask,side=side}
   if options.demo_flow then f.human_pending=true end
   return true
  end
  function i:arm(plan,s,side)
   f.arms=f.arms+1
   if options.demo_flow then local ok,why=self.executor:arm(plan,side,s,true);self.demo=ok;return ok,why end
   return true
  end
  function i:cancel()self.demo=false;if self.executor.cancel then self.executor:cancel('fixture_cancel')end end
  function i:shutdown()self:cancel()end
  return i
 end}
 package.loaded['FootworkCoach/restore']=RealRestore
 if options.demo_flow then package.loaded['FootworkCoach/restore']={new=function(_,adapter,pause)
  local restorer={status='idle',anchors={}}
  function restorer:capture(s)f.captures=(f.captures or 0)+1;if f.capture_failure then return false,'native_capture_fixture_failure'end;self.anchor=U.copy(s);return true end
  function restorer:forget_anchor()self.anchor=nil end
  function restorer:cancel(reason)self.status=reason;self.result=nil end
  function restorer:request(target)
   f.restore_calls=(f.restore_calls or 0)+1;f.restore_pending=U.copy(target);self.status='waiting_native';return true
  end
  function restorer:tick(s)
   if f.restore_pending then return self.status end
   self.result=U.copy(s);self.status='verified';pause:acquire('restored_anchor');return self.status
  end
  function restorer:poll_cleanup()
   f.cleanup_polls=(f.cleanup_polls or 0)+1;self.cleanup_pending=nil;return true
  end
  return restorer
 end}end
 local pm={get_address=function()return 111 end,get_field=function()return f.bits end,
  call=function(_,name,on,kind)
   eq(name,'requestPause');eq(kind,8);f.bits=on and 320 or 64
   if not on and f.human_pending and options.immediate_handoff then
    f.human_pending=nil;f.frame=f.frame+1;f.action=627;f.state='ATTACK';f.action_frame=0
   end
  end}
 _G.sdk={get_managed_singleton=function(name)if name=='app.PauseManager'then return pm end end,
  find_type_definition=function()return nil end}
 _G.re={on_pre_application_entry=function(name,fn)eq(name,'LateUpdateBehavior');f.callbacks.tick=fn end,
  on_frame=function(fn)f.callbacks.frame=fn end,on_draw_ui=function(fn)f.callbacks.ui=fn end,
  on_config_save=function(fn)f.callbacks.save=fn end,on_script_reset=function(fn)f.callbacks.reset=fn end}
 _G.json={load_file=function(path)
  if path=='FootworkCoach/lesson_config.json'then return options.saved_config end
  if path=='FootworkCoach/install_environment.json'then return options.environment end
  if path=='FootworkCoach/input_calibration.json'then return options.saved_calibration end
 end,dump_file=function(path,value)
  f.writes=f.writes+1;f.dumps[#f.dumps+1]={path=path,value=U.copy(value)}
  if path=='FootworkCoach/input_calibration.json'then
   if f.calibration_failure=='error'then error('fixture disk failure')end
   if f.calibration_failure then return false end
  end
  return true
 end}
 _G.imgui={load_font=function(_,size)eq(size,26);return 42 end,push_font=function()f.font_depth=f.font_depth+1 end,
  pop_font=function()f.font_depth=f.font_depth-1 end,get_display_size=function()return{x=1280,y=800}end,
  set_next_window_pos=function(pos)f.pos=pos end,set_next_window_size=function(size)f.size=size end,
  begin_window=function(name,_,flags)f.windows[#f.windows+1]={name=name,flags=flags,pos=f.pos,size=f.size};return true end,
  end_window=function()f.ends=f.ends+1 end,text=function(v)if f.throw_text then error('fixture widget failure')end;f.texts[#f.texts+1]=v end,
  button=function()return false end,same_line=function()end,collapsing_header=function()return false end,combo=function(_,v)return false,v end}
 _G.thread={};_G.log={error=function()end}
 package.loaded['FootworkCoach/lesson_runtime']=nil
 f.runtime=dofile('reframework/autorun/FootworkCoach.lua')
 f.runtime.calibration_clock=function()return f.time end;f.runtime.calibration_checked_at=f.time
 function f:calibration_writes()
  local count=0;for _,d in ipairs(self.dumps)do if d.path=='FootworkCoach/input_calibration.json'then count=count+1 end end;return count
 end
 function f:tick()
  if self.restore_pending and not self.network then
   self.frame=self.restore_pending.frame;self.segment='restored:'..self.restore_calls;self.action=0;self.state='STAND';self.action_frame=0
   self.restore_pending=nil
  elseif self.bits==64 then
   self.frame=self.frame+1
   if self.human_pending then self.human_pending=nil;self.action=627;self.state='ATTACK';self.action_frame=0 end
   if options.demo_flow and self.runtime.input.demo and not self.network then
    self.runtime.input.executor:input(snapshot(),1,false)
    if not self.runtime.input.executor.plan then self.runtime.input.demo=false end
   end
  end
  self.callbacks.tick();self.callbacks.frame()
 end
 function f:open()
  self:tick();self:tick();self.pad=16385;self:tick();self.pad=0;self:tick()
 end
 function f:start()
  self:open();self.runtime:enqueue('start');self:tick()
 end
 function f:cue(plans)
  self.runtime.adviser.update=function(_,s)
   if self.offered or s.paused then return end;self.offered=true
   local point={id='live',topic='whiff',side=1,own_character=32,title='fixture opportunity',reason='conditional fixture',options={
    {id='a',title='attack a',command='2MP > 236LP',steps={{actions={['627']=true}},{actions={['900']=true}}}},
    {id='b',title='attack b',command='2MP > 236MP',steps={{actions={['627']=true}},{actions={['901']=true}}}}}}
   if plans then for _,option in ipairs(point.options)do
    option.plan={source='notation_reference',runtime_verified=false,steps={{relative_mask=16,frames=1},{relative_mask=0,frames=1}}}
   end end
   return point
  end
  self:tick();self:tick();eq(self.runtime.lesson.phase,'prompt')
 end
 function f:complete_demos()
  self.pad=0
  for _=1,80 do self:tick();if self.runtime.demo.status=='completed'then return end end
  error('native demo flow did not reach completed: '..tostring(self.runtime.demo.status)..' / '..tostring(self.runtime.message))
 end
 return f
end
test('saved preferences do not certify a stale game version',function()
 local f=boot{saved_config={schema=2,build_label='steam-build:26450656'}}
 eq(f.runtime.config.build_label,'unverified')
 local fresh=boot{environment={schema='footwork-coach.install-environment.v1',steam_build_id='99999999'}}
 eq(fresh.runtime.config.build_label,'steam-build:99999999')
end)
test('actual autorun boots the new runtime and starts with no panel or control',function()
 local f=boot();f:tick();eq(f.runtime.config.enabled,false);eq(f.bits,64);eq(#f.windows,0);eq(f.arms,0)
end)
test('startup loads private calibration once without rewriting the saved baseline',function()
 local saved={schema='footwork-coach.input-calibration.v1',build='test-build',samples={fixture=true}}
 local f=boot{saved_calibration=saved};eq(f.loaded_calibration.build,'test-build');eq(f.runtime.calibration_status,'loaded')
 f.time=200;for _=1,20 do f:tick()end;f.callbacks.save();eq(f:calibration_writes(),0)
end)
test('new calibration samples are saved at most once in five seconds and unchanged frames stay clean',function()
 local f=boot();f.runtime.input.calibration_generation=1
 f.time=104;f:tick();eq(f:calibration_writes(),0)
 f.time=105;f:tick();eq(f:calibration_writes(),1);eq(f.runtime.calibration_saved_generation,1)
 f.time=500;for _=1,20 do f:tick()end;eq(f:calibration_writes(),1)
 f.runtime.input.calibration_generation=2;f:tick();eq(f:calibration_writes(),2)
 f.runtime.input.calibration_generation=3;f.time=504;f:tick();eq(f:calibration_writes(),2)
 f.time=505;f:tick();eq(f:calibration_writes(),3)
end)
test('failed calibration writes retain dirty samples and retry without a per-frame loop',function()
 for _,failure in ipairs({true,'error'})do
  local f=boot();f.runtime.input.calibration_generation=1;f.calibration_failure=failure
  f.time=105;f:tick();eq(f:calibration_writes(),1);eq(f.runtime.calibration_saved_generation,0);eq(f.runtime.calibration_status,'save_failed')
  f.time=109;for _=1,20 do f:tick()end;eq(f:calibration_writes(),1)
  f.calibration_failure=false;f.time=110;f:tick();eq(f:calibration_writes(),2);eq(f.runtime.calibration_saved_generation,1)
 end
end)
test('configuration save and script shutdown flush only dirty calibration before the timer',function()
 local f=boot();f.runtime.input.calibration_generation=1;f.callbacks.save();eq(f:calibration_writes(),1)
 f.callbacks.save();eq(f:calibration_writes(),1)
 f.runtime.input.calibration_generation=2;f.callbacks.reset();eq(f:calibration_writes(),2);eq(f.runtime.alive,false)
 f.callbacks.reset();eq(f:calibration_writes(),2)
end)
test('View-up opens an owned pause and controller A can start without preparation menus',function()
 local f=boot();f:open();eq(f.bits,320);eq(f.runtime.lesson.panel,true)
 for i,row in ipairs(f.runtime.ui:rows(f.runtime))do if row.id=='start'then f.runtime.ui.focus=i end end
 f.pad=32;f:tick();eq(f.runtime.config.enabled,true);eq(f.runtime.lesson.panel,false);eq(f.bits,320)
 f.pad=0;f:tick();eq(f.bits,64);eq(f.runtime.lesson.phase,'observing')
end)
test('independent transparent option HUD remains after panel closure',function()
 local f=boot();f:start();f:cue();eq(f.runtime.lesson.panel,false)
 local window=f.windows[#f.windows];eq(window.name,'SF6 Coach Options');assert(U.has(window.flags,128));assert(U.has(window.flags,512))
 eq(window.pos[1],1280*.075);eq(window.pos[2],800*.155);eq(f.font_depth,0);eq(#f.windows,f.ends)
 local text=table.concat(f.texts,'\n');assert(text:find('2MP > 236LP',1,true));assert(text:find('2MP > 236MP',1,true))
end)
test('fresh down acknowledges once and is passed to the correct gameplay side',function()
 local f=boot();f:start();f:cue();f.pad=2;f:tick()
 eq(f.handoffs,1);eq(f.runtime.input.last_handoff.raw,2);eq(f.runtime.input.last_handoff.side,1)
 eq(f.bits,64);assert(require('FootworkCoach/lesson').active[f.runtime.lesson.phase]);f:tick();eq(f.handoffs,1)
end)
test('View alone and native menu buttons do not count as a first battle input',function()
 local f=boot();f:start();f:cue();f.pad=16384;f:tick();eq(f.handoffs,0);eq(f.runtime.lesson.phase,'prompt')
 f.pad=0;f:tick();f.pad=32768;f:tick();eq(f.handoffs,0);eq(f.runtime.lesson.phase,'prompt')
 f.pad=0;f:tick();f.pad=512;f:tick();eq(f.handoffs,1)
end)
test('paused shared starter and a missed follow-up do not open another menu',function()
 local f=boot();f:start();f:cue();f.pad=2;f:tick();f.runtime.lesson:event({kind='action',action=627})
 eq(#f.runtime.lesson.matches,2);f.runtime.lesson:event({kind='miss'});eq(f.runtime.lesson.panel,false);eq(f.bits,64)
end)
test('stop from a panel does not leak its A button into battle input',function()
 local f=boot();f:start();f:open();f.pad=32;f.runtime:enqueue('stop');f:tick()
 eq(f.runtime.input.consume,true);eq(f.runtime.lesson.panel,false);eq(f.bits,64);eq(f.runtime.config.enabled,false)
 eq(f.dumps[#f.dumps].path,"FootworkCoach/lesson_config.json");eq(f.dumps[#f.dumps].value.enabled,false)
end)
test('a network transition blocks snapshots, old HUD, export and queued execution',function()
 local f=boot();f:start();f:cue();local reads,writes=f.reads,f.writes
 f.network=true;f.runtime:enqueue('export');f.pad=2;f:tick()
 eq(f.reads,reads);eq(f.writes,writes);eq(f.handoffs,0);eq(f.arms,0);eq(f.runtime.lesson:hud_visible(),false)
end)
test('scene changes preserve no stale demo ownership',function()
 local f=boot();f:start();f.runtime.input.demo=true;f.mode=14;f:tick()
 eq(f.runtime.input.demo,false);eq(f.runtime.config.enabled,false);eq(f.bits,64)
end)
test('an ImGui failure balances font/window state and releases owned pause',function()
 local f=boot();f:open();f.throw_text=true;f:tick();eq(f.font_depth,0);eq(#f.windows,f.ends);eq(f.bits,64);eq(f.runtime.config.enabled,false)
end)
test('script reset shuts down input and releases coach ownership',function()
 local f=boot();f:open();f.callbacks.reset();eq(f.bits,64);eq(f.runtime.alive,false)
 local n=#f.windows;f:tick();eq(#f.windows,n)
end)
test('coach acknowledgement starts the actual demonstration without handing its button to gameplay',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(true)
 f.pad=2;f:tick();eq(f.runtime.lesson.phase,'demonstrating');eq(f.arms,1);eq(f.captures,1)
 eq(f.handoffs,0);eq(f.runtime.input.consume,true);eq(f.runtime.lesson.panel,false);eq(f.bits,64)
 f:tick();eq(f.arms,1);eq(f.handoffs,0)
end)
test('the real multi-route demo returns to a prompt and the next fresh input starts the player attempt',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(true)
 f.pad=2;f:tick();f:complete_demos()
 assert(f.runtime.demo_archive and f.runtime.demo_archive:find('FootworkCoach/sessions/demo-',1,true))
 local archived=f.dumps[#f.dumps].value;eq(archived.counter_verified,false);eq(#archived.records,2)
 eq(f.arms,2);eq(f.restore_calls,2);eq(#f.runtime.demo.records,2);eq(f.runtime.lesson.phase,'prompt')
 eq(f.runtime.lesson.demo_finished,true);eq(f.bits,320);eq(f.runtime.lesson.panel,false);eq(f.handoffs,0)
 f.pad=2;f:tick();eq(f.handoffs,1);eq(f.runtime.input.last_handoff.raw,2);eq(f.bits,64)
 eq(f.runtime.demo.status,'idle');assert(require('FootworkCoach/lesson').active[f.runtime.lesson.phase]);eq(f.runtime.config.mode,'coach')
 f:tick();eq(f.handoffs,1);eq(f.arms,2)
end)
test('a move appearing on the first released native frame after demonstration is still matched',function()
 local f=boot{demo_flow=true,immediate_handoff=true};f.runtime.config.mode='coach';f:start();f:cue(true)
 f.pad=2;f:tick();f:complete_demos();f.pad=2;f:tick()
 eq(f.handoffs,1);eq(f.runtime.lesson.phase,'active');eq(#f.runtime.lesson.matches,2)
 eq(f.runtime.lesson.progress_count,1)
end)
test('missing compiled recipes keep all options visible and allow a second fresh input to practice',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(false)
 f.pad=2;f:tick();eq(f.runtime.demo.reason,'no_compilable_options');eq(f.runtime.lesson.phase,'prompt')
 eq(f.runtime.lesson.demo_finished,true);eq(f.handoffs,0);eq(f.arms,0);eq(f.bits,320);eq(#f.runtime.lesson.point.options,2)
 f.pad=0;f:tick();f.pad=2;f:tick();eq(f.handoffs,1);eq(f.bits,64);assert(require('FootworkCoach/lesson').active[f.runtime.lesson.phase])
end)
test('a native capture failure becomes visible practice fallback without a fake demonstration',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(true);f.capture_failure=true
 f.pad=2;f:tick();eq(f.runtime.lesson.phase,'prompt');eq(f.runtime.lesson.demo_finished,true)
 eq(f.runtime.demo.status,'failed');eq(f.arms,0);eq(f.bits,320);assert(f.runtime.lesson.notice.text:find('native_capture_fixture_failure',1,true))
 f.pad=0;f:tick();f.pad=2;f:tick();eq(f.handoffs,1);assert(require('FootworkCoach/lesson').active[f.runtime.lesson.phase])
end)
test('a fresh human operation during a demo cancels only that demonstration and keeps training observing',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(true);f.pad=2;f:tick()
 f.pad=0;f:tick();f.pad=16;f:tick()
 eq(f.runtime.demo.status,'cancelled');eq(f.runtime.demo.reason,'human_override');eq(f.runtime.input.demo,false)
 eq(f.runtime.lesson.phase,'observing');eq(f.runtime.config.enabled,true);eq(f.bits,64);eq(f.handoffs,0)
 eq(#f.runtime.demo.records,1);eq(f.runtime.demo.records[1].complete,false)
end)
test('a network transition during a real demo performs no player reads or further route arms',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(true);f.pad=2;f:tick()
 local reads,arms=f.reads,f.arms;f.network=true;f:tick()
 eq(f.reads,reads);eq(f.arms,arms);eq(f.runtime.input.demo,false);eq(f.runtime.config.enabled,false)
 eq(f.runtime.lesson.phase,'blocked');eq(f.runtime.lesson:hud_visible(),false);eq(f.bits,64)
end)
test('cancelled native cleanup continues after stop and into blocked online context without snapshots',function()
 local f=boot{demo_flow=true};f:start();f.runtime.restore.cleanup_pending=true
 f.runtime:stop();f.network=true;local reads=f.reads;local polls=f.cleanup_polls or 0;f:tick()
 eq(f.reads,reads);assert((f.cleanup_polls or 0)>polls);eq(f.runtime.restore.cleanup_pending,nil)
 eq(f.runtime.config.enabled,false);eq(f.runtime.lesson.phase,'blocked')
end)
test('stopping from the completed demonstration releases its result pause and prevents stale execution',function()
 local f=boot{demo_flow=true};f.runtime.config.mode='coach';f:start();f:cue(true);f.pad=2;f:tick();f:complete_demos()
 f.runtime:enqueue('stop');f:tick();eq(f.bits,64);eq(f.runtime.config.enabled,false);eq(f.runtime.lesson.point,nil)
 eq(f.runtime.input.demo,false);eq(f.runtime.input.prompt,false);eq(f.handoffs,0);eq(f.arms,2)
end)
test('a delayed native pause reevaluates the real frozen distance before showing executable options',function()
 local f=boot();f:start();local offered=false;local calls=0
 f.runtime.adviser.update=function(_,s)
  if offered or s.paused then return end;offered=true
  return{id='distance-cue',title='distance fixture',topic='whiff',side=1,frame=s.frame,requires_revalidation=true,
   situation={distance_native=9},options={{id='too-far-jab',steps={{actions={['627']=true}}}}}}
 end
 f.runtime.adviser.revalidate=function(_,point,s)
  calls=calls+1;eq(s.paused,true);assert(s.frame>point.frame,'fixture must model asynchronous pause delay')
  local p=U.copy(point);p.frame=s.frame;p.situation.distance_native=math.abs(s.players[1].x-s.players[2].x)
  p.options={{id='hold-position',steps={{movement='stop'}}}};return p
 end
 f:tick();f:tick();eq(calls,1);eq(f.runtime.lesson.phase,'prompt')
 eq(f.runtime.lesson.point.options[1].id,'hold-position');eq(f.runtime.lesson.point.situation.distance_native,2)
 assert(f.runtime.lesson.point.pause_frame>f.runtime.lesson.point.offered_frame)
 f:tick();eq(calls,1);eq(f.handoffs,0);eq(f.arms,0)
end)
test('an expired opportunity at the actual pause resumes observation without stale recommendations',function()
 for _,failure in ipairs({'changed','error'})do
  local f=boot();f:start();local offered=false
  f.runtime.adviser.update=function(_,s)
   if offered or s.paused then return end;offered=true
   return{id='expired-cue',title='expired fixture',topic='whiff',side=1,requires_revalidation=true,
    options={{id='jab',steps={{actions={['627']=true}}}}}}
  end
  f.runtime.adviser.revalidate=function()
   if failure=='error'then error('fixture revalidation failure')end
   return nil,'opponent_already_recovered'
  end
  f:tick();f:tick();eq(f.runtime.lesson.phase,'observing');eq(f.runtime.lesson.point,nil)
  eq(f.bits,64);eq(f.handoffs,0);eq(f.arms,0);eq(f.runtime.input.prompt,false)
 end
end)
print('lesson runtime: '..passed..' passed')
