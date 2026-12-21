package.path='./reframework/autorun/?.lua;'..package.path
local Config=require('FootworkCoach/config')
local U=require('FootworkCoach/util')
local original_restore=require('FootworkCoach/restore')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function boot()
 local v={mode=2,network=false,bits=64,frame=0,pad=0,arms=0,callbacks={},native_calls={},history=true,snapshots={}}
 local function context()return{mode=v.mode,network_checked=true,network_battle=v.network,training_verified=true,replay_verified=true,reason='fixture'}end
 local function snapshot()
  local function p(i)return{character=i,style=i==1 and'modern'or'classic',x=i==1 and -1 or 1,y=0,hp=10000,drive=60000,super=0,
   action_id=0,action_frame=0,action_total=30,facing_right=i==1,input_absolute=0,input_relative=0,hitstun=0,blockstun=0,hitstop=0}end
  return{context=context(),frame=v.frame,source_frame=v.frame,clock_direction=1,round=1,battle_instance=9,segment_key='fixture',paused=v.bits~=64,players={p(1),p(2)},matchup_key='fixture',recording_playing=true}
 end
 local pm={get_address=function()return 10 end,get_field=function()return v.bits end,call=function(_,name,on,kind)
  eq(name,'requestPause');eq(kind,8);v.native_calls[#v.native_calls+1]=on;v.bits=on and 320 or 64
 end}
 local rm={get_address=function()return 20 end,call=function(_,name,callback,frames)
  if name=='get_IsActiveRewind'then return v.history end
  if name=='get_IsRewindNow'then return v.rewind_pending~=nil end
  eq(name,'BackFrame(System.Action, System.Int32)');v.rewind_frames=frames;v.rewind_pending=v.frame-frames
 end}
 _G.sdk={find_type_definition=function(name)
  if name=='app.BattleReplayDataManager'then return{get_method=function()return'native rewind'end}end
 end,get_managed_singleton=function(name)if name=='app.PauseManager'then return pm elseif name=='app.BattleReplayDataManager'then return rm end end}
 local Restore=original_restore
 local original=Restore.new
 -- Exercise the real restorer with a native-owned temporary slot. The separate
 -- slot specs cover managed-array expansion and preservation of all user slots.
 package.loaded['FootworkCoach/restore']={new=function(...)
  local r=original(...)
  r.training_snapshot_api=function()error('Training must use the complete native slot wrappers')end
  r.sdk.create_instance=function()
   local o={enabled=false,Time=0,address=1000+#v.snapshots};function o:add_ref()return self end
   function o:get_address()return self.address end
   local game={get_field=function(_,k)eq(k,'stage_timer');return o.saved_stage_timer end}
   local work={call=function(_,method)eq(method,'Setup()')end,get_field=function(_,k)eq(k,'game');return game end}
   function o:get_field(k)if k=='IsEnable'then return self.enabled elseif k=='Work'then return work else return self[k]end end
   function o:set_field(k,value)
    assert(k~='Time','Training snapshot Time must remain independent of battle stage_timer')
    self[k]=value
   end
   function o:call(method)if method=='Dispose'then v.disposals=(v.disposals or 0)+1;error('native-owned slot must not be disposed')end end
   v.snapshots[#v.snapshots+1]=o;return o
  end
  local choices={SnapShot_Save_SlotID=1,SnapShot_Load_SlotID=2};v.slot_choices=choices
  local settings={get_address=function()return 2001 end,get_field=function(_,name)return choices[name]end,
   set_field=function(_,name,value)assert(name=='SnapShot_Save_SlotID'or name=='SnapShot_Load_SlotID');choices[name]=value end}
  local tdata={get_field=function(_,name)eq(name,'OtherSetting');return settings end}
  local flags={IsSnapShotLoad=false,IsSnapShotLoadNext=false,IsSnapShotLoadedPause=false,
   IsPause=false,IsMenuPause=false,IsMenuOpend=false,IsMenuOpening=false}
  local funcs={get_address=function()return 2004 end,get_field=function(_,name)eq(name,'_tData');return tdata end,
   call=function(_,method,...)
    local args={...};v.training_pause_calls=v.training_pause_calls or{}
    v.training_pause_calls[#v.training_pause_calls+1]={method=method,on=args[1]}
    if method=='SnapShotLoad'then
     eq(select('#',...),4);eq(args[1],true);eq(args[2],true);eq(args[3],false);eq(args[4],nil)
     flags.IsSnapShotLoad=true;flags.IsSnapShotLoadedPause=true
    elseif method=='SetPause'then
     eq(select('#',...),5);eq(type(args[1]),'boolean');eq(args[2],false);eq(args[3],0);eq(args[4],false);eq(args[5],false)
     flags.IsPause=args[1];if not args[1]then flags.IsSnapShotLoadedPause=false end
    else error('unexpected native training pause wrapper: '..tostring(method))end
   end}
  local object,pool
  local data={get_address=function()return 2002 end,get_field=function(_,name)
   if name=='NextStorage'then return v.next_storage end
   assert(flags[name]~=nil,'unknown native training field: '..tostring(name));return flags[name]
  end}
  local other={get_field=function(_,name)eq(name,'FuncList');return funcs end,call=function(_,method,...)
   eq(select('#',...),0)
   if method=='SaveSnapShot'then
    eq(choices.SnapShot_Save_SlotID,3);v.training_saves=(v.training_saves or 0)+1
    object.saved_stage_timer=v.frame;object.enabled=true
   elseif method=='LoadSnapShot'then
    eq(choices.SnapShot_Load_SlotID,3);eq(object.Time,0);eq(flags.IsSnapShotLoad,true);eq(flags.IsSnapShotLoadedPause,true)
    v.loaded_native_time=object.Time;v.training_loads=(v.training_loads or 0)+1
    v.next_storage=object;v.rewind_frames=v.frame-object.saved_stage_timer;v.frame=object.saved_stage_timer;flags.IsSnapShotLoad=false
   else error('unexpected native slot wrapper: '..tostring(method))end
  end}
  r.training_slot=function(_,s,create)
   eq(s.battle_instance,9)
   if not pool then
    assert(create==true,'an unsaved temporary slot cannot be loaded')
    object=r.sdk.create_instance();object:set_field('IsSetup',true)
    local array={[3]=object,get_address=function()return 2003 end}
    pool={other=other,data=data,array=array,object=object,index=3,native_owned=true,battle_instance=9,
     data_address=2002,array_address=2003,original_addresses={2011,2012,2013}}
   end
   return pool
  end
  v.restorer=r
  return r
 end}
 _G.thread={}
 _G.re={on_frame=function(fn)v.callbacks.frame=fn end,on_draw_ui=function(fn)v.callbacks.ui=fn end,
  on_config_save=function(fn)v.callbacks.save=fn end,on_script_reset=function(fn)v.callbacks.reset=fn end,
  on_pre_application_entry=function(_,fn)v.callbacks.native=fn end}
 _G.json={load_file=function()return Config.defaults()end,dump_file=function()return true end}
 _G.imgui={load_font=function()return 1 end,push_font=function()end,pop_font=function()end,
  set_next_window_size=function()end,begin_window=function()return true end,end_window=function()end,text=function()end}
 package.loaded['FootworkCoach/adapter']={new=function()return{diagnostics={},capabilities={},context=context,snapshot=snapshot}end}
 package.loaded['FootworkCoach/native']={new=function(_,_,_,executor)
  v.executor=executor
  return{hook_ready=true,diagnostic='fixture',install=function()end,shutdown=function()executor:cancel('script_reset')end,
   pad=function()return{mask=v.pad,device=1}end,func_binding=function()return nil end,
   buttons_released=function()return v.pad==0 end,
   disarm=function(_,why)executor:cancel(why)end,arm=function(_,side,s,confirmed,plan)v.arms=v.arms+1;return executor:arm(plan,side,s,confirmed)end}
 end}
 package.loaded['FootworkCoach/native_ui']={new=function(_,_,_,pause,model)
  v.model=model
  local ui={ready=true,active=false}
  function ui:open(page)self.active=true;model.session.tab=page or model.session.tab;pause:acquire('native_window');return true end
  function ui:is_open()return self.active end
  function ui:tick()end
  function ui:suspend()self.active=false;pause:release('native_window')end
  function ui:shutdown()self:suspend()end
  v.ui=ui;return ui
 end}
 dofile('legacy/FootworkCoach-0.3.0.lua')
 function v:tick()
  if self.rewind_pending then self.frame=self.rewind_pending;self.rewind_pending=nil
  elseif self.bits==64 then self.frame=self.frame+1 end
  self.callbacks.native();self.callbacks.frame()
 end
 function v:open()
  self:tick();self:tick();self.pad=16385;self:tick();self.pad=0;self:tick()
 end
 function v:setup(kind)
  self:open();self.model.configure('enabled',true);self:tick();self.model.prepare(kind);self:tick();self.model.confirm_control()
 end
 return v
end

test('idle stays hidden and View-up opens paused coach without enabling analysis or input plans',function()
 local v=boot();v:tick();eq(v.bits,64);eq(v.ui.active,false);eq(v.model.session.open,false)
 v.pad=32;v:tick();eq(v.model.session.state,'observe');eq(v.arms,0);v.pad=0
 v:open();eq(v.bits,320);eq(v.ui.active,true);eq(v.model.config.enabled,false);eq(v.arms,0)
end)
test('closing menu keeps simulation paused until the exit button is released',function()
 local v=boot();v:open();v.pad=64;v.model.closing();v.ui:suspend();v.model.closed()
 v:tick();eq(v.bits,320);v:tick();eq(v.bits,320)
 v.pad=0;v:tick();v:tick();eq(v.bits,64)
end)
test('demo launch preserves pause while button held and resumes after release',function()
 local v=boot();v:setup('demo');eq(v.model.session.state,'ready');v.pad=32;v.model.start();v:tick();eq(v.arms,0);eq(v.bits,320)
 v.pad=0;v:tick();eq(v.arms,1);eq(v.bits,320);v:tick();eq(v.bits,64);eq(v.model.session.state,'waiting_resume')
end)
test('human attempt completes at 120 simulation frames and opens paused results',function()
 local v=boot();v:setup('human');v.pad=32;v.model.start();v:tick();eq(v.bits,320);v.pad=0;v:tick();v:tick()
 for _=1,120 do v:tick()end
 eq(v.model.session.state,'result');v:tick();eq(v.bits,320);eq(v.model.session.tab,4);eq(v.model.session.result.frames,120)
end)
test('retry before another save loads the native slot and verifies its independent stored frame',function()
 local v=boot();v:setup('human');local start=v.model.session.pending.source_frame;v.model.start();v:tick();v:tick()
 eq(#v.restorer.anchors,1)
 assert(start>0);eq(#v.snapshots,1);eq(v.snapshots[1].Time,0);eq(v.snapshots[1]:get_field('Work'):get_field('game'):get_field('stage_timer'),start)
 for _=1,20 do v:tick()end;v.model.retry();v:tick();assert(v.rewind_frames and v.rewind_frames>0,v.model.session.reason)
 eq(v.training_loads,1);eq(v.loaded_native_time,0);eq(v.snapshots[1].Time,0)
 eq(v.next_storage,v.snapshots[1]);eq(v.slot_choices.SnapShot_Save_SlotID,1);eq(v.slot_choices.SnapShot_Load_SlotID,2)
 eq(v.training_pause_calls[1].method,'SnapShotLoad');eq(v.training_pause_calls[1].on,true)
 assert(v.model.session.state~='ready','one immediate native load readback must not certify a stable restore')
 eq(v.training_pause_calls[2].method,'SetPause');eq(v.training_pause_calls[2].on,true)
 eq(v.training_pause_calls[3].method,'SetPause');eq(v.training_pause_calls[3].on,false)
 v:tick();eq(v.model.session.state,'ready');eq(v.model.session.pending.source_frame,start);eq(v.model.session.control_confirmed,nil);eq(v.bits,320)
end)
test('legacy result capture replaces the single temporary point and retry rejects the overwritten start',function()
 local v=boot();v:setup('human');local start=v.model.session.pending.source_frame;v.model.start();v:tick();v:tick()
 for _=1,120 do v:tick()end;v:tick();eq(v.model.session.state,'result')
 eq(#v.snapshots,1);eq(#v.restorer.anchors,1);assert(v.snapshots[1].saved_stage_timer>start)
 v.model.retry();v:tick();eq(v.training_loads,nil);eq(v.rewind_frames,nil);eq(v.model.session.state,'restore_required')
 assert(v.model.session.reason:find('没有可恢复的起点',1,true));eq(v.snapshots[1].Time,0);eq(v.disposals,nil)
end)
test('network transition while launch pending cannot arm demo',function()
 local v=boot();v:setup('demo');v.pad=32;v.model.start();v.network=true;v.pad=0;v:tick();eq(v.arms,0);eq(v.bits,64);eq(v.model.session.state,'observe');eq(v.ui.active,false)
end)
test('unknown native rewind history produces a visible failure without fake reset',function()
 local v=boot();v:setup('human');v.history=false;v.model.session.start_snapshot=U.copy(v.model.session.pending);v.model.session.start_snapshot.source_frame=v.frame-10;v.model.retry();v:tick()
 eq(v.rewind_frames,nil);eq(v.model.session.state,'restore_required');assert(v.model.session.reason:find('原生恢复不可用',1,true))
end)
test('stop cancels launch and releases every coach-owned pause',function()
 local v=boot();v:setup('demo');v.pad=32;v.model.start();v.model.stop();v.pad=0;v:tick();eq(v.arms,0);eq(v.bits,64);eq(v.model.session.state,'observe')
end)
test('script reset leaves no armed input and releases the native window lease',function()
 local v=boot();v:setup('demo');v.model.start();v.callbacks.reset();eq(v.bits,64);eq(v.executor.plan,nil)
 eq(v.disposals,nil);eq(v.slot_choices.SnapShot_Save_SlotID,1);eq(v.slot_choices.SnapShot_Load_SlotID,2)
 local calls=#v.native_calls;v:tick();v:tick();eq(#v.native_calls,calls);eq(v.arms,0)
end)
test('comparison restores and verifies the same anchor before each branch',function()
 local v=boot();v:setup('demo');v.model.compare()
 for _=1,410 do v:tick()end
 eq(v.arms,3);eq(#v.model.session.attempts,3);eq(v.model.session.state,'result');eq(v.bits,320)
 assert(v.model.result_text():find('每项只有一次分支观测',1,true))
 for _,r in ipairs(v.model.session.attempts)do eq(r.frames,120)end
end)
test('comparison refuses to start before its private snapshot is captured',function()
 local v=boot();v:setup('demo');v.history=false;v.model.configure('module','spacing');v.model.prepare('demo');v.model.confirm_control();v.model.compare();v:tick();eq(v.arms,0);eq(v.model.session.state,'ready')
end)
test('stopping a comparison removes queued restoration and subsequent branches',function()
 local v=boot();v:setup('demo');v.model.compare();v:tick();v:tick()
 for _=1,120 do v:tick()end
 v.model.stop();v:tick();eq(v.rewind_frames,nil);eq(v.arms,1);eq(v.model.session.state,'observe')
end)
test('controller calibration can create a profile and bind both measured actions',function()
 local v=boot();v:setup('human');local m=v.model.calibration;m.new_profile();v:tick()
 assert(v.model.config.build_label:find('local-',1,true));m.set('kind',2);m.register()
 local key=Config.key(v.model.config,{character=1,style='modern',action_id=0})
 eq(v.model.config.moves[key].kind,'walk');eq(v.model.config.moves[key].verified,true)
 m.range(true);m.set('side',2);m.range(false);m.confirm_ranges();eq(v.model.config.ranges.fixture.verified,true)
 m.set('side',1);m.set('startup',7);m.response();eq(v.model.config.response_move.startup,7)
end)
test('calibration cannot store an action outside enabled paused local training',function()
 local v=boot();v:tick();local m=v.model.calibration;m.new_profile();m.register();eq(next(v.model.config.moves),nil)
 v.model.configure('enabled',true);v:tick();v.network=true;m.register();eq(next(v.model.config.moves),nil)
end)
test('leaving results returns to observation rather than pausing every frame',function()
 local v=boot();v:setup('human');v.model.start();v:tick();v:tick()
 for _=1,121 do v:tick()end;eq(v.model.session.state,'result')
 v.model.resume();for _=1,8 do v:tick()end
 eq(v.model.session.state,'observe');eq(v.bits,64);eq(v.ui.active,false)
end)
test('changing training project clears the previous prepared topic',function()
 local v=boot();v:setup('human');eq(v.model.session.topic,'spacing')
 v.model.configure('module','di');eq(v.model.session.topic,nil)
 v.model.prepare('human');eq(v.model.session.topic,'di');eq(v.model.session.control_confirmed,nil)
end)
print('workflow: '..passed..' passed')
