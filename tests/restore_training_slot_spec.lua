package.path='./reframework/autorun/?.lua;'..package.path
local Restore=require('FootworkCoach/restore')
local U=require('FootworkCoach/util')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(name,fn)local ok,why=pcall(fn);assert(ok,name..': '..tostring(why));passed=passed+1;print('ok '..passed..' - '..name)end
local function fixture(count)
 local v={allocations=0,array_allocations=0,installs=0,disposed=0,mode=2,network=false,base={}}
 local function array(size,address)
  local a={get_size=function()return size end,get_address=function()return address end,add_ref=function(self)return self end}
  return a
 end
 local function slot(address,setup)
  local fields={IsSetup=setup,Time=0,IsEnable=false};local work={call=function(_,method)eq(method,'Setup()');v.work_setups=(v.work_setups or 0)+1 end,
   get_field=function(_,name)eq(name,'game');return{get_field=function(_,name)eq(name,'stage_timer');return fields.saved_stage_timer end}end}
  local object={fields=fields,get_address=function()return address end,add_ref=function(self)return self end,
   get_field=function(_,name)if name=='Work'then return work end;return fields[name]end,
   set_field=function(_,name,value)eq(name,'IsSetup');eq(value,true);fields[name]=value end,
   call=function(_,method)
    if method=='Dispose'then v.disposed=v.disposed+1;error('installed native slot must not be disposed by Lua')end
    assert(method=='.ctor(System.Boolean)'or method=='Init()',method)
   end}
  return object
 end
 v.array=array(count or 3,500)
 for index=0,2 do
  v.base[index]=slot(100+index,true);v.array[index]=v.base[index]
  v.base[index].set_field=function()error('user snapshot metadata must never be changed')end
  v.base[index].call=function()error('user snapshot must not receive native calls')end
 end
 if count==4 then v.array[3]=slot(200,true)end
 v.settings_fields={SnapShot_Save_SlotID=2,SnapShot_Load_SlotID=1,Menu_Save_SlotID=0,Menu_Load_SlotID=2}
 v.settings={get_address=function()return v.settings_address or 42 end,get_field=function(_,name)return v.settings_fields[name]end,
  set_field=function(_,name,value)
   assert(name=='SnapShot_Save_SlotID'or name=='SnapShot_Load_SlotID','only borrowed shortcut slot selection may change')
   if v.fail_return and value~=3 then error('temporary SDK setter failure')end
   v.selection_writes=v.selection_writes or{};v.selection_writes[#v.selection_writes+1]={field=name,value=value};v.settings_fields[name]=value
  end}
 local training={get_field=function(_,name)eq(name,'OtherSetting');return v.settings end}
 local funcs={get_address=function()return v.funcs_address or 43 end,get_field=function(_,name)eq(name,'_tData');return training end,
  call=function(_,method,...)
   local a={...};v.native_calls=v.native_calls or{};v.native_calls[#v.native_calls+1]={method=method,args=a}
   if method=='SnapShotLoad'then
    eq(select('#',...),4);eq(a[1],true);eq(a[2],not v.reset_load);eq(a[3],false);eq(a[4],nil)
    eq(v.settings_fields.SnapShot_Load_SlotID,3);v.requested=true;v.loaded_pause=a[2]
   elseif method=='SetPause'then
    eq(select('#',...),5);eq(a[2],false);eq(a[3],0);eq(a[4],false);eq(a[5],false)
    if v.bridge_error then error('native_pause_bridge_error')end
    v.native_pause=a[1]
   else error(method)end
  end}
 v.data={get_address=function()return 600 end,get_field=function(_,name)
   if name=='LocalStorages'then return v.array elseif name=='NextStorage'then return v.next_storage
   elseif name=='IsSnapShotLoad'then return v.requested==true elseif name=='IsSnapShotLoadNext'then return v.busy==true
   elseif name=='IsSnapShotLoadedPause'then return v.loaded_pause==true elseif name=='IsPause'then return v.native_pause==true
   elseif name=='IsMenuPause'or name=='IsMenuOpend'or name=='IsMenuOpening'then return v.native_menu==true end;error(name)
  end,
  set_field=function(_,name,value)eq(name,'LocalStorages');v.installs=v.installs+1;v.array=value;if v.swap_user then v.array[1]=v.array[0]end end}
 v.other={get_field=function(_,name)eq(name,'FuncList');return funcs end,call=function(_,method,...)
   eq(select('#',...),0)
   if method=='get_GameData'then return v.data end
   if method=='SaveSnapShot'then
    eq(v.settings_fields.SnapShot_Save_SlotID,3);v.saves=(v.saves or 0)+1
    local o=v.array[3];o.fields.IsEnable=true;o.fields.saved_stage_timer=v.stored_frame or v.current.source_frame;v.saved=U.copy(v.current)
    if v.save_error then error('native_save_error')end
    if v.change_capture then v.current.players[1].hp=9999 end
    return
   elseif method=='LoadSnapShot'then
    eq(v.settings_fields.SnapShot_Load_SlotID,3);v.loads=(v.loads or 0)+1
    eq(v.requested,true);eq(v.loaded_pause,not v.reset_load);v.requested=false
    if not v.refuse_load then v.next_storage=v.array[3]end
    if v.load_error then error('native_load_error')end
    v.current=U.copy(v.saved);if v.async_load then v.busy=true end
    return
   end
   error('direct snapshot subroutine is forbidden: '..tostring(method))
  end}
 local sdk={create_managed_array=function(name,size)
   eq(name,'app.training.tf_OtherSetting.LocalSnapShot');eq(size,4);v.array_allocations=v.array_allocations+1;return array(4,501)
  end,create_instance=function(name,simplify)
   eq(name,'app.training.tf_OtherSetting.LocalSnapShot');eq(simplify,true);v.allocations=v.allocations+1;v.created=slot(200,false);return v.created
  end}
 local adapter={context=function()if v.context_error then error('temporary context read failure')end
   return{mode=v.mode,network_checked=not v.unknown_network,network_battle=v.unknown_network or v.network,training_verified=true}end,
  snapshot=function()return v.current end}
 local pause={held=true,owners={},acquire=function(self,key)self.owners[key]=true;return true end,confirmed=function()return true end,
  rearm=function(_,owner)eq(owner,'restored_anchor');v.rearms=(v.rearms or 0)+1;return not v.rearm_fail,'native_rearm_failed'end}
 local r=Restore.new(sdk,adapter,pause)
 r.training_snapshot_api=function()return v.other end
 v.snapshot={context=adapter.context(),battle_instance=700,frame=10,source_frame=14556,paused=true,round=1,segment_key='native-slot',
  players={{character=32,style='modern',x=-1,y=0,hp=10000,drive=60000,action_id=0,action_frame=0},
   {character=10,style='classic',x=1,y=0,hp=10000,drive=60000,action_id=0,action_frame=0}}}
 v.current=U.copy(v.snapshot)
 function v:reset()
  local next_restore=Restore.new(sdk,adapter,pause)
  next_restore.training_snapshot_api=r.training_snapshot_api
  return next_restore
 end
 return v,r
end
test('native temporary slot appends index three while preserving every original user object',function()
 local v,r=fixture();local pool=r:training_slot(v.snapshot,true)
 eq(v.allocations,1);eq(v.array_allocations,1);eq(v.installs,1);eq(v.array:get_size(),4)
 eq(pool.index,3);eq(pool.native_owned,true);eq(pool.object,v.array[3]);eq(pool.object.fields.Time,0)
 eq(pool.data_address,600);eq(pool.array_address,501);eq(pool.battle_instance,700)
 for index=0,2 do eq(v.array[index],v.base[index]);eq(pool.original_addresses[index+1],100+index)end
 eq(v.work_setups,1);eq(v.disposed,0)
end)
test('a fresh Restore after Lua reset reuses the engine-held fourth slot without allocation',function()
 local v,r=fixture();local first=r:training_slot(v.snapshot,true)
 local next_restore=v:reset();local second=next_restore:training_slot(v.snapshot,true)
 eq(first.object:get_address(),second.object:get_address());eq(first.array_address,second.array_address)
 eq(v.allocations,1);eq(v.array_allocations,1);eq(v.installs,1);eq(v.disposed,0)
end)
test('an existing four-slot array is reused without requiring allocation APIs',function()
 local v,r=fixture(4);r.sdk.create_instance=nil;r.sdk.create_managed_array=nil
 local pool=r:training_slot(v.snapshot,true);eq(pool.object,v.array[3]);eq(pool.array_address,500)
 eq(v.allocations,0);eq(v.array_allocations,0);eq(v.installs,0);eq(v.disposed,0)
end)
test('stop and metadata eviction never Dispose a native-owned temporary slot',function()
 local v,r=fixture();local pool=r:training_slot(v.snapshot,true)
 for frame=1,12 do
  r:append_anchor({object=pool.object,native_owned=true,kind='native_training_slot',observed={source_frame=frame}})
  eq(#r.anchors,1);eq(r.native_anchor.observed.source_frame,frame)
 end
 r:forget_anchor();eq(#r.anchors,0);eq(r.native_anchor,nil);eq(v.disposed,0)
 eq(v.array[3],pool.object);eq(v:reset():training_slot(v.snapshot,false).object,pool.object)
end)
test('a missing temporary slot is not silently allocated by a read-only lookup',function()
 local v,r=fixture();local ok,why=pcall(r.training_slot,r,v.snapshot,false)
 eq(ok,false);assert(tostring(why):find('temporary_slot_unavailable',1,true))
 eq(v.allocations,0);eq(v.installs,0);eq(v.disposed,0)
end)
test('unexpected array layouts and aliased fourth slots fail without user-slot writes',function()
 local v,r=fixture(5);local ok,why=pcall(r.training_slot,r,v.snapshot,true)
 eq(ok,false);assert(tostring(why):find('storages_layout_changed',1,true));eq(v.installs,0);eq(v.allocations,0)
 v,r=fixture(4);v.array[3]=v.base[0];ok,why=pcall(r.training_slot,r,v.snapshot,true)
 eq(ok,false);assert(tostring(why):find('aliases_user',1,true));eq(v.installs,0);eq(v.disposed,0)
end)
test('installation readback detects changed user objects without disposing the installed snapshot',function()
 local v,r=fixture();v.swap_user=true;local ok,why=pcall(r.training_slot,r,v.snapshot,true)
 eq(ok,false);assert(tostring(why):find('user_slot_changed',1,true));eq(v.installs,1);eq(v.disposed,0)
 eq(v.array[3],v.created)
end)
test('mode changes reject ownership installation before the native array assignment',function()
 local v,r=fixture();v.network=true;local ok,why=pcall(r.training_slot,r,v.snapshot,true)
 eq(ok,false);assert(tostring(why):find('mode_changed',1,true));eq(v.installs,0);eq(v.disposed,0)
end)
test('capture uses no-argument native SaveSnapShot on the borrowed fourth slot and returns only its selection',function()
 local v,r=fixture();local ok,why=r:capture(v.current);assert(ok,why)
 eq(v.saves,1);eq(v.array[3].fields.Time,0);eq(r.native_anchor.native_time,0)
 eq(r.native_anchor.observed.source_frame,14556);eq(r:stored_training_frame(v.array[3]),14556)
 eq(r.native_anchor.kind,'native_training_slot');eq(r.native_anchor.native_owned,true)
 eq(v.settings_fields.SnapShot_Save_SlotID,2);eq(v.settings_fields.SnapShot_Load_SlotID,1)
 eq(v.settings_fields.Menu_Save_SlotID,0);eq(v.settings_fields.Menu_Load_SlotID,2);eq(r.training_lease,nil)
 eq(#v.selection_writes,2);eq(v.disposed,0)
end)
test('complete native LoadSnapShot hands ownership to NextStorage and returns selection before delayed readback',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.async_load=true
 assert(r:request(v.snapshot,v.current));eq(v.loads,1);eq(v.next_storage,v.array[3]);eq(v.settings_fields.SnapShot_Load_SlotID,1)
 eq(r.training_lease,nil);assert(r:poll_cleanup());eq(v.settings_fields.SnapShot_Load_SlotID,1)
 eq(v:reset():training_slot(v.snapshot,false).object,v.next_storage)
 eq(r:tick(U.copy(v.snapshot)),'verifying_snapshot');eq(r.result,nil)
 v.busy=false;v.current=U.copy(v.snapshot);eq(r:tick(v.current),'verifying_snapshot');eq(r:tick(v.current),'verified')
 eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.training_lease,nil);eq(v.disposed,0)
end)
test('cancel after wrapper return retains native storage and leaves the original selection restored',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.async_load=true
 assert(r:request(v.snapshot,v.current));r:cancel('human_override');r:forget_anchor()
 eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.cleanup_pending,true);eq(v.disposed,0)
 v.busy=false;assert(r:poll_cleanup());eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.cleanup_pending,nil);eq(r.training_lease,nil)
 eq(v.array:get_size(),4);eq(v.disposed,0)
end)
test('save validation failure returns the user selection and keeps the installed slot alive',function()
 for _,mutate in ipairs({function(v)v.stored_frame=14555 end,function(v)v.save_error=true end,function(v)v.change_capture=true end})do
  local v,r=fixture();mutate(v);local ok=r:capture(U.copy(v.current));eq(ok,false)
  eq(#r.anchors,0);eq(v.settings_fields.SnapShot_Save_SlotID,2);eq(r.training_lease,nil);eq(v.disposed,0)
  eq(v.array:get_size(),4)
 end
end)
test('one temporary slot invalidates prior anchor metadata on the next saved point',function()
 local v,r=fixture();assert(r:capture(v.current));local first=U.copy(v.snapshot)
 v.current.source_frame=15000;v.current.frame=100;local next_point=U.copy(v.current)
 assert(r:capture(v.current));eq(v.saves,2);eq(#r.anchors,1);eq(r.native_anchor.observed.source_frame,15000)
 eq(r:find_anchor(first),nil);assert(r:find_anchor(next_point));eq(v.allocations,1);eq(v.disposed,0)
end)
test('six complete loads then stop and Lua reset retain the engine-owned fourth slot',function()
 local v,r=fixture();assert(r:capture(v.current));local slot=v.array[3]
 for _=1,6 do
  v.current=U.copy(v.snapshot);v.current.source_frame=14600
  assert(r:request(v.snapshot,v.current));eq(r:tick(v.current),'verifying_snapshot');eq(r:tick(v.current),'verified')
  eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(slot.fields.Time,0)
 end
 r:cancel('stopped');r:forget_anchor();eq(v.disposed,0);eq(v.loads,6)
 local reset=v:reset();eq(reset:training_slot(v.snapshot,true).object,slot);eq(v.allocations,1)
 for index=0,2 do eq(v.array[index],v.base[index])end
end)
test('cancellation preserves a user-changed selection and drops leases in a new or online context without writes',function()
 for _,mutate in ipairs({function(v)v.settings_fields.SnapShot_Load_SlotID=0 end,function(v)v.current.battle_instance=999 end,
  function(v)v.network=true end,function(v)v.settings_address=43 end})do
  local v,r=fixture();assert(r:capture(v.current));local lease=r:borrow_training_slot(r:training_slot(v.current,false),'SnapShot_Load_SlotID')
  lease.started=true;lease.returned=true
  mutate(v);local writes=#v.selection_writes;r:cancel('stopped');r:forget_anchor();r:poll_cleanup()
  eq(#v.selection_writes,writes);eq(r.training_lease,nil);eq(r.cleanup_pending,nil);eq(v.disposed,0)
 end
end)
test('a wrapper that does not accept the temporary slot fails explicitly and returns the selection',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.refuse_load=true
 local ok,why=r:request(v.snapshot,v.current);eq(ok,false);assert(why:find('native_training_slot_not_accepted',1,true))
 eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.training_lease,nil);eq(v.disposed,0)
end)
test('a failed selector return retains the original choice and retries without disposing native storage',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.fail_return=true
 local ok=r:request(v.snapshot,v.current);eq(ok,false);eq(v.settings_fields.SnapShot_Load_SlotID,3)
 assert(r.training_lease);eq(r.training_lease.original,1);eq(r.cleanup_pending,true);eq(v.disposed,0)
 v.fail_return=false;assert(r:poll_cleanup());eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.training_lease,nil);eq(r.cleanup_pending,nil)
end)
test('unknown context retains selector cleanup metadata without native writes and can retry later',function()
 for _,mutate in ipairs({function(v)v.context_error=true end,function(v)v.unknown_network=true end})do
  local v,r=fixture();assert(r:capture(v.current));r:borrow_training_slot(r:training_slot(v.current,false),'SnapShot_Load_SlotID')
  mutate(v);local writes=#v.selection_writes;r:cancel('stopped');eq(#v.selection_writes,writes)
  assert(r.training_lease);eq(r.training_lease.original,1);eq(r.cleanup_pending,true)
  v.context_error=false;v.unknown_network=false;assert(r:poll_cleanup());eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.cleanup_pending,nil)
 end
end)
test('confirmed invalid SDK objects clear pending cleanup references without native writes',function()
 local v,r=fixture();assert(r:capture(v.current));r:borrow_training_slot(r:training_slot(v.current,false),'SnapShot_Load_SlotID')
 v.context_error=true;r.sdk.is_managed_object=function()return false end
 local writes=#v.selection_writes;r:cancel('stopped');eq(#v.selection_writes,writes);eq(r.training_lease,nil);eq(r.cleanup_pending,nil)
 eq(r.training_cleanup_status,'native_training_owner_invalid');eq(v.disposed,0)
end)
test('an unreadable battle identity retains its original selector until the same battle becomes readable',function()
 local v,r=fixture();assert(r:capture(v.current));r:borrow_training_slot(r:training_slot(v.current,false),'SnapShot_Load_SlotID')
 v.current.battle_instance=nil;local writes=#v.selection_writes;r:cancel('stopped')
 eq(#v.selection_writes,writes);assert(r.training_lease);eq(r.cleanup_pending,true)
 v.current.battle_instance=700;assert(r:poll_cleanup());eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(r.cleanup_pending,nil)
end)
test('each full native load rearms only after NextStorage acceptance and selector return',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600
 assert(r:request(v.snapshot,v.current));eq(v.rearms,nil);eq(v.settings_fields.SnapShot_Load_SlotID,1)
 eq(r.status,'verifying_snapshot');eq(r.result,nil);eq(r:tick(v.current),'verifying_snapshot');eq(v.rearms,1)
 eq(r:tick(v.current),'verified')
 v.current.source_frame=14600;v.refuse_load=true;v.next_storage=nil
 eq(r:request(v.snapshot,v.current),false);eq(v.rearms,1)
end)
test('stale paused bit cannot certify a restored source frame that advances after native rearm',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600
 assert(r:request(v.snapshot,v.current));eq(r.result,nil)
 v.current.source_frame=v.current.source_frame+1;v.current.players[1].action_frame=1
 assert(r:tick(v.current):find('native_training_pause_not_stable',1,true));eq(r.result,nil)
end)
test('native pause rearm failure stops restoration without overwriting flags or retaining a selector loan',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.rearm_fail=true
 assert(r:request(v.snapshot,v.current));assert(r:tick(v.current):find('native_rearm_failed',1,true))
 eq(r.result,nil);eq(r.training_lease,nil);eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(v.disposed,0)
end)
test('cancel after load rearms an existing panel only if still owned at cleanup',function()
 for _,case in ipairs({'held','closed','foreign'})do
  local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.async_load=true
  assert(r:request(v.snapshot,v.current));r.pause.owners.panel=true;r.pause.pm_owned=case~='foreign'
  local count=0
  r.pause.rearm=function(_,owner)eq(owner,'panel');count=count+1;return true end
  r:cancel('cancel');eq(count,0)
  if case=='closed'then r.pause.owners.panel=nil end
  v.busy=false;assert(r:poll_cleanup());assert(r:poll_cleanup());eq(count,case=='held'and 1 or 0)
 end
end)
test('cancel while LoadNext commits one owned pause before releasing',function()
 local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.async_load=true
 assert(r:request(v.snapshot,v.current));r:cancel();r.pause.held=false;r.pause.owners={}
 local confirmed=false
 r.pause.confirmed=function()return confirmed end
 r.pause.release=function(self,k)eq(k,'training_cancel');self.owners[k]=nil end
 v.busy=false;assert(not r:poll_cleanup());assert(r.pause.owners.training_cancel)
 assert(not r:poll_cleanup());confirmed=true;assert(r:poll_cleanup())
 eq(next(r.pause.owners),nil);eq(r.training_pause_lease,nil)
end)
test('script reset supersedes only the accepted private pending load',function()
 for _,case in ipairs({'pending','other','menu','network','changed','failure'})do
  local v,r=fixture();assert(r:capture(v.current));v.current.source_frame=14600;v.async_load=true
  assert(r:request(v.snapshot,v.current));v.reset_load=true
  if case=='other'then v.next_storage=v.array[0]elseif case=='menu'then v.native_menu=true
  elseif case=='network'then v.network=true elseif case=='changed'then v.current.battle_instance=123
  elseif case=='failure'then v.load_error=true end
  r:cancel_pending_reset()
  eq(v.settings_fields.SnapShot_Load_SlotID,1);eq(v.disposed,0)
  eq(v.loads,(case=='pending'or case=='failure')and 2 or 1)
  if case=='pending'then eq(v.loaded_pause,false);eq(r.training_pause_lease,nil)end
 end
end)
print('restore training slot: '..passed..' passed')
