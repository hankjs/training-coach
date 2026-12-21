package.path='./reframework/autorun/?.lua;'..package.path
local Restore=require('FootworkCoach/restore')
local U=require('FootworkCoach/util')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function fixture()
 local v={active=true,busy=false,mode=24,network=false,address=4,calls={}}
 local function context()return{mode=v.mode,network_checked=true,network_battle=v.network,training_verified=true,replay_verified=true,
  native_takeover_verified=v.takeover,takeover_side=v.side}end
 local function snapshot(frame)return{context=context(),frame=frame,source_frame=frame,clock_direction=1,round=1,battle_instance=10,segment_key='s',paused=true,
  players={{character=1,style='classic',x=-1,y=0,hp=10000,drive=60000,action_id=0,action_frame=0},{character=2,style='modern',x=1,y=0,hp=10000,drive=60000,action_id=0,action_frame=0}}}end
 local manager={get_address=function()return v.address end,
  get_field=function(_,name)eq(name,'<BattleCore_>k__BackingField');return{get_address=function()return v.core or 10 end}end,
  call=function(_,k,callback,frames)
  if k=='get_IsActiveRewind'then return v.active end
  if k=='get_IsRewindNow'then return v.busy end
  eq(k,'BackFrame(System.Action, System.Int32)');eq(callback,nil);v.calls[#v.calls+1]=frames;v.busy=true
 end}
 local sdk={find_type_definition=function()return{get_method=function()if not v.missing_method then return'method'end end}end,
  get_managed_singleton=function()return manager end}
 local pause={held=true,owners={},release_all=function(self)self.held=false;v.released=true end,
  acquire=function(self,key)self.owners[key]=true;self.held=true;return true end,confirmed=function(self)return self.held end,
  rearm=function(_,owner)eq(owner,'restored_anchor');v.rearms=(v.rearms or 0)+1;return true end}
 pause.acquire_replay=pause.acquire
 local adapter={context=context}
 function adapter:invalidate(reason)v.invalidations=v.invalidations or{};v.invalidations[#v.invalidations+1]=reason end
 v.target=snapshot(100);v.current=snapshot(180)
 adapter.snapshot=function()return v.current end
 return v,Restore.new(sdk,adapter,pause),pause
end

test('native rewind receives a bounded delta and never writes player fields',function()
 local v,r,p=fixture();assert(r:request(v.target,v.current));eq(v.calls[1],80);assert(v.released);eq(r.status,'waiting_native')
 eq(v.invalidations[1],'before_native_replay_rewind');eq(v.invalidations[2],'after_native_replay_rewind')
end)
test('success requires native completion and exact observed anchor readback',function()
 local v,r,p=fixture();assert(r:request(v.target,v.current));eq(r:tick(v.current),'waiting_native')
 v.busy=false;local restored=U.copy(v.target);restored.paused=false;eq(r:tick(restored),'verifying_pause');assert(p.owners.restored_anchor)
 restored.paused=true;eq(r:tick(restored),'verified');eq(r.result.source_frame,100)
end)
test('matching position with wrong HP is never called restored',function()
 local v,r=fixture();r:request(v.target,v.current);v.busy=false;local s=U.copy(v.target);s.players[1].hp=9000
 for _=1,601 do r:tick(s)end;eq(r.status,'native_restore_not_verified');eq(r.result,nil)
end)
test('native manager availability alone does not mean history is active',function()
 local v,r=fixture();v.active=false;eq(r:request(v.target,v.current),false);eq(#v.calls,0)
end)
test('unresolved frame direction does not guess the rewind argument',function()
 local v,r=fixture();v.current.clock_direction=nil;eq(r:request(v.target,v.current),false);eq(#v.calls,0)
end)
test('descending source clock is converted into a positive native delta',function()
 local v,r=fixture();v.target.source_frame=180;v.current.source_frame=100;v.current.clock_direction=-1;assert(r:request(v.target,v.current));eq(v.calls[1],80)
end)
test('cross-round and cross-battle bookmarks cannot request rollback',function()
 local v,r=fixture();v.current.round=2;eq(r:request(v.target,v.current),false);v.current.round=1;v.current.battle_instance=11;eq(r:request(v.target,v.current),false);eq(#v.calls,0)
end)
test('unknown battle identity cannot be treated as the same battle',function()
 local v,r=fixture();v.target.battle_instance=nil;v.current.battle_instance=nil;eq(r:request(v.target,v.current),false)
end)
test('a stale native history from another battle cannot be loaded',function()
 local v,r=fixture();v.core=99;eq(r:request(v.target,v.current),false);eq(#v.calls,0)
end)
test('restoration into a future target does not invent native seek semantics',function()
 local v,r=fixture();v.target.source_frame=200;eq(r:request(v.target,v.current),false);eq(#v.calls,0)
end)
test('network transition cancels polling without extra native mutations',function()
 local v,r=fixture();r:request(v.target,v.current);v.network=true;eq(r:tick(v.current),'mode_changed');eq(#v.calls,1)
end)
test('replacement native singleton cannot complete an old request',function()
 local v,r=fixture();r:request(v.target,v.current);v.address=5;assert(r:tick(v.current):find('rewind_session_replaced',1,true))
end)
test('already matching paused anchor preserves a lease through UI closure',function()
 local v,r,p=fixture();assert(r:request(v.target,U.copy(v.target)));eq(r.status,'verified');eq(#v.calls,0);assert(p.owners.restored_anchor)
end)
test('incomplete snapshots reject capture, matching and active restore polling without a runtime exception',function()
 local v,r=fixture();local malformed=U.copy(v.target);malformed.context=nil
 eq(r:capture(malformed),false);eq(r:request(v.target,malformed),false)
 malformed=U.copy(v.target);malformed.players[2]=nil;eq(r:capture(malformed),false);eq(r:request(v.target,malformed),false)
 assert(r:request(v.target,v.current));eq(r:tick({}),'mode_changed');eq(r.result,nil)
end)

test('training without a private snapshot never queues the inactive replay flow',function()
 local v,r=fixture();v.mode=2;v.target.context.mode=2;v.current.context.mode=2
 eq(r:request(v.target,v.current),false);eq(#v.calls,0)
end)
local function takeover_fixture()
 local v,r,p=fixture();v.takeover=true;v.side=2
 for _,s in ipairs({v.target,v.current})do s.context.native_takeover_verified=true;s.context.takeover_side=2 end
 local object={get_address=function()return 80 end,get_field=function(_,k)if k=='Time'then return v.origin_frame or 100 end;if k=='IsEnable'then return true end;error(k)end,
  call=function()error('game-owned snapshot must not be disposed or loaded directly')end}
 v.original=object;v.slot=object
 local hijack={get_address=function()return 81 end,call=function(_,k,value)
  if k=='get_IsEnded'then return v.ended==true elseif k=='get_TargetPlayerId'then return 1 elseif k=='get__SnapShot'then return v.slot
  elseif k=='set__SnapShot'then v.sets=v.sets or{};v.sets[#v.sets+1]=value:get_address();v.slot=value;return
  elseif k=='get__CountDownFrame'then return v.countdown or 0
  elseif k=='HijackRestart'then v.restarts=(v.restarts or 0)+1;if v.restart_error then error('native_restart_failed')end;return end;error(k)
 end}
 local controller={get_address=function()return v.controller or 82 end,call=function(_,k)eq(k,'get_HijackController');return hijack end}
 local singleton=r.sdk.get_managed_singleton
 r.sdk.get_managed_singleton=function(name)
  if name=='app.GuiManager'then return{call=function(_,k)eq(k,'get_Esports');return{call=function(_,method)eq(method,'GetReplayUICtrl');return controller end}end}end
  return singleton(name)
 end
 return v,r,p
end
test('origin capture does not require private-snapshot support or dispose a game-owned snapshot',function()
 local v,r=takeover_fixture();v.current=U.copy(v.target);assert(r:capture(v.current));eq(r.native_anchor.kind,'native_hijack_origin')
 r:forget_anchor();eq(#r.anchors,0)
 v.current.source_frame=101;local ok,why=r:capture(v.current);eq(ok,false);assert(why:find('native_takeover_private_snapshot_api_unavailable',1,true))
end)
test('takeover retry uses native restart and waits for fresh exact readback after countdown',function()
 local v,r,p=takeover_fixture();local later=v.current;v.current=U.copy(v.target);assert(r:capture(v.current));v.current=later
 assert(r:request(v.target,v.current));eq(v.restarts,1);eq(#v.calls,0);assert(v.released)
 eq(v.invalidations[1],'before_native_takeover_restart');eq(v.invalidations[2],'after_native_takeover_restart')
 v.current=U.copy(v.target);eq(r:tick(v.current),'waiting_native');eq(r.result,nil)
 v.takeover=false;v.current.context.native_takeover_verified=false;v.countdown=60;eq(r:tick(v.current),'waiting_native')
 v.countdown=0
 v.takeover=true;v.current=U.copy(v.target);v.current.paused=false
 eq(r:tick(v.current),'verifying_pause');v.current.paused=true;eq(r:tick(v.current),'verified')
end)
test('a replaced native takeover controller cannot reuse an origin snapshot',function()
 local v,r=takeover_fixture();local later=v.current;v.current=U.copy(v.target);assert(r:capture(v.current));v.current=later;v.controller=90
 local ok,why=r:request(v.target,v.current);eq(ok,false);assert(why:find('native_takeover_origin_changed',1,true));eq(v.restarts,nil)
end)
local function private_fixture()
 local v,r,p=takeover_fixture();v.target.source_frame=145;v.target.frame=145;v.current=U.copy(v.target)
 r.sdk.create_instance=function(name)
  eq(name,'app.training.tf_OtherSetting.LocalSnapShot');v.allocations=(v.allocations or 0)+1
  local fields={IsEnable=false,Time=v.native_time or 0};local o={get_address=function()return 900+v.allocations end}
  function o:add_ref()return self end
  function o:set_field(k,value)
   assert(k=='Time'or k=='IsSetup','only private snapshot metadata may be stamped')
   if k=='Time'then v.time_writes=(v.time_writes or 0)+1;assert(not v.forbid_time_write,'Training must preserve native Time')end
   fields[k]=value
  end
  function o:get_field(k)
   if k=='Work'then return{call=function(_,method)eq(method,'Setup()');v.work_setup=true end,
    get_field=function(_,name)eq(name,'game');return{get_field=function(_,name)eq(name,'stage_timer');return fields.saved_stage_timer end}end}end
   return fields[k]
  end
  function o:call(method)
   if method=='Dispose'then v.disposed=(v.disposed or 0)+1;return end
   if method=='InitReplayMode()'then v.replay_init=true;return end
   assert(method=='.ctor(System.Boolean)'or method=='Init()',method)
  end
  o.fields=fields;v.private=o;return o
 end
 r.training_snapshot_api=function()
  return{call=function(_,method,object,enable)
   if method=='Load_SnapShot'then v.loads=(v.loads or 0)+1;v.loaded_native_time=object.fields.Time;return end
   eq(method,'ToSaveSnapShot');eq(enable,true);v.saves=(v.saves or 0)+1
   object.fields.IsEnable=true;object.fields.saved_stage_timer=v.stored_frame or v.current.source_frame
   if v.change_capture then v.current.players[1].hp=9999 end
  end}
 end
 return v,r,p
end
local function training_private_fixture()
 local v,r,p=private_fixture();v.mode=2;v.takeover=false;v.forbid_time_write=true
 for _,s in ipairs({v.target,v.current})do s.context.mode=2;s.context.native_takeover_verified=false;s.source_frame=14556;s.frame=10 end
 local object=r.sdk.create_instance('app.training.tf_OtherSetting.LocalSnapShot',true)
 object:set_field('IsSetup',true)
 local choices={SnapShot_Save_SlotID=1,SnapShot_Load_SlotID=2}
 local settings={get_address=function()return 9010 end,get_field=function(_,name)return choices[name]end,
  set_field=function(_,name,value)assert(name=='SnapShot_Save_SlotID'or name=='SnapShot_Load_SlotID');choices[name]=value end}
 local data={get_field=function(_,name)
  if name=='NextStorage'then return v.next_storage end
  if name=='IsSnapShotLoad'then return v.load_requested==true end
  if name=='IsSnapShotLoadedPause'then return v.loaded_pause==true end
  if name=='IsPause'then return v.training_paused==true end
  assert(name=='IsSnapShotLoadNext'or name=='IsMenuPause'or name=='IsMenuOpend'or name=='IsMenuOpening');return false
 end}
 local funcs={get_address=function()return 9016 end,call=function(_,method,...)
  local a={...}
  if method=='SnapShotLoad'then eq(a[1],true);eq(a[2],true);eq(a[3],false);v.load_requested=true;v.loaded_pause=true
  elseif method=='SetPause'then eq(a[2],false);eq(a[3],0);eq(a[4],false);eq(a[5],false);v.training_paused=a[1]
  else error(method)end
 end}
 local other={get_field=function(_,name)eq(name,'FuncList');return funcs end,call=function(_,method,...)
  eq(select('#',...),0)
  if method=='SaveSnapShot'then
   eq(choices.SnapShot_Save_SlotID,3);v.saves=(v.saves or 0)+1
   object.fields.IsEnable=true;object.fields.saved_stage_timer=v.stored_frame or v.current.source_frame
   if v.change_capture then v.current.players[1].hp=9999 end
  elseif method=='LoadSnapShot'then
   eq(choices.SnapShot_Load_SlotID,3);v.loads=(v.loads or 0)+1;v.loaded_native_time=object.fields.Time;v.next_storage=object
   v.current=U.copy(v.target);v.load_requested=false
  else error('training must call complete native SaveSnapShot/LoadSnapShot wrappers')end
 end}
 local pool={other=other,data=data,object=object,index=3,native_owned=true,battle_instance=10,
  data_address=9011,array_address=9012,original_addresses={9013,9014,9015}}
 r.training_slot=function()return pool end
 r.training_slot_settings=function()return settings end
 return v,r,p
end
test('training snapshot readback can acquire pause before its second verification tick',function()
 local v,r,p=training_private_fixture();assert(r:capture(v.current));v.current=U.copy(v.target);v.current.source_frame=14600
 assert(r:request(v.target,v.current));eq(v.loads,1);eq(#v.calls,0)
 eq(v.invalidations[3],'before_native_training_restore');eq(v.invalidations[4],'after_native_training_restore')
 local restored=U.copy(v.target);restored.paused=false;eq(r:tick(restored),'verifying_snapshot')
 eq(r:tick(restored),'verifying_pause')
 restored.paused=true;eq(r:tick(restored),'verified');eq(r.result.source_frame,14556)
end)
test('Training preserves native zero Time and verifies the independent stored battle frame 14556',function()
 local v,r=training_private_fixture();local ok,why=r:capture(v.current);assert(ok,why)
 eq(v.private.fields.Time,0);eq(v.time_writes,nil);eq(r.native_anchor.native_time,0)
 eq(r:stored_training_frame(v.private),14556);eq(r.native_anchor.observed.source_frame,14556)
 local later=U.copy(v.current);later.source_frame=14600;v.current=later
 assert(r:request(v.target,later));eq(v.loaded_native_time,0);eq(v.loads,1)
 eq(r:tick(U.copy(v.target)),'verifying_snapshot');eq(r:tick(U.copy(v.target)),'verified');eq(r.result.source_frame,14556)
end)
test('Training capture rejects a wrong StorageWork frame even when native Time is unchanged',function()
 local v,r=training_private_fixture();v.stored_frame=14555
 local ok,why=r:capture(v.current);eq(ok,false);assert(why:find('native_snapshot_capture_changed',1,true))
 eq(v.time_writes,nil);eq(v.disposed,nil);eq(#r.anchors,0)
end)
test('Training restore rejects changed native Time or stored frame before calling the loader',function()
 for _,field in ipairs({'Time','saved_stage_timer'})do
  local v,r=training_private_fixture();assert(r:capture(v.current));v.private.fields[field]=999
  v.current=U.copy(v.target);v.current.source_frame=14600
  local ok,why=r:request(v.target,v.current);eq(ok,false);assert(why:find('native_training_snapshot_changed',1,true));eq(v.loads,nil)
 end
end)
test('six Training restores retain native Time without stamping or changing a user slot',function()
 local v,r=training_private_fixture();assert(r:capture(v.current));local original=v.slot
 for _=1,6 do
  v.current=U.copy(v.target);v.current.source_frame=14600
  assert(r:request(v.target,v.current));eq(r:tick(U.copy(v.target)),'verifying_snapshot');eq(r:tick(U.copy(v.target)),'verified')
  eq(v.private.fields.Time,0);eq(v.slot,original)
 end
 eq(v.loads,6);eq(v.time_writes,nil);eq(v.sets,nil);eq(v.saves,1)
end)
test('arbitrary takeover points capture private native data without changing the selected origin',function()
 local v,r=private_fixture();local ok,why=r:capture(v.current);assert(ok,why)
 eq(why,'native_takeover_private_point_captured');eq(r.native_anchor.kind,'native_hijack_private')
 eq(v.replay_init,true);eq(v.work_setup,true);eq(v.saves,1);eq(v.private.fields.Time,145)
 eq(v.slot,v.original);eq(v.sets,nil);eq(#v.calls,0)
end)
test('private-point replay restoration uses the full native restart then returns the original save reference',function()
 local v,r,p=private_fixture();assert(r:capture(v.current));v.current.source_frame=180
 assert(r:request(v.target,v.current));eq(v.slot,v.private);eq(v.restarts,1);eq(#v.calls,0)
 eq(r:tick(v.current),'waiting_native');eq(r.result,nil)
 v.countdown=60;eq(r:tick(v.current),'waiting_native');v.countdown=0;v.current=U.copy(v.target);v.current.paused=false
 eq(r:tick(v.current),'verifying_pause');v.current.paused=true;eq(r:tick(v.current),'verified')
 eq(v.slot,v.original);eq(v.sets[1],v.private:get_address());eq(v.sets[2],v.original:get_address());eq(v.disposed,nil)
 eq(r.cleanup_pending,nil);eq(r.slot_lease,nil);eq(r.result.source_frame,145)
end)
test('an observed mismatch after native restart is never accepted as the same private point',function()
 local v,r=private_fixture();assert(r:capture(v.current));v.current.source_frame=180;assert(r:request(v.target,v.current))
 v.countdown=60;r:tick(v.current);v.countdown=0;v.current=U.copy(v.target);v.current.players[1].hp=9999
 eq(r:tick(v.current),'waiting_native');eq(r.result,nil)
end)
test('cancelled asynchronous restore keeps its snapshot alive until native countdown cleanup',function()
 local v,r=private_fixture();assert(r:capture(v.current));v.current.source_frame=180;assert(r:request(v.target,v.current))
 r:cancel('human_override');eq(r.status,'human_override');eq(r.cleanup_pending,true);eq(v.slot,v.private)
 r:forget_anchor();eq(v.disposed,nil)
 local ok,why=r:capture(v.current);eq(ok,false);eq(why,'native_restore_cleanup_pending')
 v.countdown=60;assert(r:poll_cleanup());eq(v.slot,v.original);eq(v.disposed,1);eq(r.cleanup_pending,nil)
end)
test('cancelled restore cleanup also runs through tick while the normal restore is no longer active',function()
 local v,r=private_fixture();assert(r:capture(v.current));v.current.source_frame=180;assert(r:request(v.target,v.current))
 r:cancel('user_stop');v.countdown=60;eq(r:tick(v.current),'user_stop');eq(v.slot,v.original);eq(r.cleanup_pending,nil)
end)
test('controller replacement drops cleanup metadata without writing to a new scene object',function()
 local v,r=private_fixture();assert(r:capture(v.current));v.current.source_frame=180;assert(r:request(v.target,v.current))
 r:cancel('user_stop');v.controller=999;local calls=#v.sets;assert(r:poll_cleanup());eq(#v.sets,calls)
 eq(r.slot_lease,nil);eq(r.cleanup_pending,nil);eq(#r.anchors,0);eq(r.native_anchor,nil);eq(v.disposed,nil)
end)
test('game shutdown or SDK invalidation clears cleanup without additional active writes',function()
 for _,mutate in ipairs({function(v,r)v.network=true end,function(v,r)r.adapter.context=function()error('sdk unavailable')end end})do
  local v,r=private_fixture();assert(r:capture(v.current));v.current.source_frame=180;assert(r:request(v.target,v.current))
  r:cancel('user_stop');local calls=#v.sets;mutate(v,r);assert(r:poll_cleanup());eq(#v.sets,calls);eq(r.cleanup_pending,nil);eq(r.slot_lease,nil)
 end
end)
test('cleanup never overwrites a snapshot property another owner has replaced',function()
 local v,r=private_fixture();assert(r:capture(v.current));v.current.source_frame=180;assert(r:request(v.target,v.current))
 r:cancel('user_stop');v.slot={get_address=function()return 777 end};local calls=#v.sets
 assert(r:poll_cleanup());eq(#v.sets,calls);eq(v.slot:get_address(),777);eq(r.slot_lease,nil)
end)
test('private capture needs stable readback and disposes only its own failed allocation',function()
 local v,r=private_fixture();v.change_capture=true;local ok,why=r:capture(U.copy(v.current))
 eq(ok,false);assert(why:find('native_snapshot_capture_changed',1,true));eq(v.disposed,1);eq(v.slot,v.original);eq(v.sets,nil)
end)
test('private takeover snapshot capability failure never allocates or changes the native save slot',function()
 local v,r=private_fixture();r.sdk.find_type_definition=function()return nil end
 local ok,why=r:capture(v.current);eq(ok,false);assert(why:find('native_takeover_private_snapshot_api_unavailable',1,true))
 eq(v.allocations,nil);eq(v.sets,nil);eq(v.slot,v.original)
end)
test('repeated restoration reuses the private point while preserving the user origin between attempts',function()
 local v,r=private_fixture();assert(r:capture(v.current))
 for _=1,2 do
  v.current=U.copy(v.target);v.current.source_frame=180;assert(r:request(v.target,v.current));eq(v.slot,v.private)
  v.countdown=60;r:tick(v.current);v.countdown=0;v.current=U.copy(v.target)
  eq(r:tick(v.current),'verifying_pause');eq(r:tick(v.current),'verified');eq(v.slot,v.original)
 end
 eq(v.restarts,2);eq(v.saves,1);eq(#v.sets,4)
 r:forget_anchor();eq(v.disposed,1);eq(v.slot,v.original)
end)
print('restore: '..passed..' passed')
