package.path='./reframework/autorun/?.lua;'..package.path
local Replay=require('FootworkCoach/replay')
local Executor=require('FootworkCoach/executor')
local U=require('FootworkCoach/util')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function fixture(names)
 local v={mode=24,network=false,calls={},address=5,is_battle=false,player=0}
 local function context()return{mode=v.mode,network_checked=true,network_battle=v.network,training_verified=true,replay_verified=true}end
 local td={get_method=function(_,k)if not v.missing_getter or k=='OnDecideItem'then return k end end}
 local object={get_address=function()return v.address end,get_type_definition=function()return td end,get_field=function()return v.state or 4 end,
  call=function(_,k,...)
   if k=='openHijack'then if v.rejected then error('native_ui_rejected')end;v.calls[#v.calls+1]={...};return end
   if k=='OnDecideItem'then v.calls[#v.calls+1]={...};return end
   if k=='get_IsBattle'then return v.is_battle end
   if k=='get_HijackPlayerId'then return v.player end
   error(k)
  end}
 local hijack={get_address=function()return v.hijack_address or 9 end,get_type_definition=function()return td end,call=function(_,k,...)
  if k=='Hijack'then v.calls[#v.calls+1]={...};return not v.rejected end
  if k=='get_IsEnded'then return v.ended==true end
  if k=='get__TimeLimitFrame'then return v.time_limit or 1800 end
  if k=='get__CountDownFrame'then return v.countdown or 0 end
  if k=='get_TargetPlayerId'then return v.player end
  error(k)
 end}
 local base_call=object.call
 object.call=function(self,k,...)if k=='get_HijackController'then return hijack end;if k=='get_IsHijackNow'then return v.is_battle end;return base_call(self,k,...)end
 local gui={call=function(_,k)eq(k,'get_Esports');return{call=function(_,method)eq(method,'GetReplayUICtrl');if v.deny_during_lookup then v.network=true end;return object end}end}
 local sdk={get_managed_singleton=function()return gui end,to_int64=function(x)return x end,
  find_type_definition=function(name)
   if name=='app.esports.UIReplayPauseMenu.EReplayFuncType'then return{get_fields=function()
    local fields={};for k,x in pairs(names or{HIJACK_1P=71,HIJACK_2P=72})do local key,value=k,x;fields[#fields+1]={is_static=function()return true end,get_name=function()return key end,get_data=function()return value end}end
    return fields
   end}end
   return{get_method=function()return'menu_method'end}
  end,
  hook=function(_,pre,post)v.pre,v.post=pre,post end}
 local r=Replay.new(sdk,{context=context},{})
 r:install()
 function v:menu(slot)self.pre({[3]=slot})end
 return v,r,context
end

test('side-specific native enum values are read rather than hard-coded',function()
 local v,r=fixture({HIJACK_1P=901,HIJACK_2P=902});assert(r:takeover(2));eq(v.calls[1][1],902);eq(v.calls[1][2],0);eq(v.calls[1][3],false)
end)
test('unknown generic takeover option never guesses a player-index argument',function()
 local v,r=fixture({HIJACK=5});eq(r:takeover(1),false);eq(#v.calls,0)
end)
test('ambiguous side enum mapping disables native dispatch',function()
 local v,r=fixture({HIJACK_1P=1,TAKEOVER_1P=2});eq(r.ready,false);eq(r:takeover(1),false);eq(#v.calls,0)
end)
test('network and versus modes never call replay menu actions',function()
 local v,r=fixture();v.network=true;eq(r:takeover(1),false);v.network=false;v.mode=14;eq(r:takeover(1),false);eq(#v.calls,0)
end)
test('last-moment context change blocks a native menu call',function()
 local v,r=fixture();v.deny_during_lookup=true;eq(r:takeover(1),false);eq(#v.calls,0)
end)
test('watch replay never becomes writable from menu presence alone',function()
 local v,r,c=fixture();v:menu(1);eq(r:evidence(c()),nil);eq(Executor.writable(c()),false)
end)
test('takeover evidence requires requested side plus menu slot and live getters',function()
 local v,r,c=fixture();assert(r:takeover(2));v:menu(1);v.is_battle=true;v.player=1;eq(r:evidence(c()),2);eq(r:tick(),'takeover_observed')
end)
test('missing live getter and wrong player both keep takeover unverified',function()
 local v,r,c=fixture();r:takeover(2);v:menu(1);v.is_battle=true;eq(r:evidence(c()),nil);v.player=1;v.missing_getter=true;eq(r:evidence(c()),nil)
end)
test('leaving native takeover or replacing controller revokes evidence',function()
 local v,r,c=fixture();r:takeover(1);v:menu(1);v.is_battle=true;eq(r:evidence(c()),1);v.is_battle=false;eq(r:evidence(c()),nil);v.is_battle=true;v.address=6;eq(r:evidence(c()),nil)
end)
test('script reset invalidates replay hooks and permissions',function()
 local v,r,c=fixture();r:takeover(1);r:shutdown();v:menu(1);eq(r:evidence(c()),nil);eq(r:takeover(1),false)
end)
test('native takeover permission is side-specific on every input frame',function()
 local c={mode=24,network_checked=true,network_battle=false,replay_verified=true,native_takeover_verified=true,takeover_side=2}
 local s={context=c,paused=true,frame=1,segment_key='s',players={{facing_right=true},{facing_right=false}}}
 local e=Executor.new();eq(e:arm({steps={{dir='back',frames=3}}},1,s,true),false)
 assert(e:arm({steps={{dir='back',frames=3}}},2,s,true));s.paused=false;s.frame=2;assert(e:input(s,2,false));s.context.takeover_side=1;s.frame=3;eq(e:input(s,2,false),nil);eq(e.status,'native_takeover_side_changed')
end)
test('unverified takeover times out instead of enabling execution',function()
 local v,r=fixture();r:takeover(1);for _=1,1201 do r:tick()end;eq(r.status,'native_takeover_not_verified')
end)

test('native replay UI opens player selection and waits for verified countdown',function()
 local v,r,c=fixture({HijackPlayer=13});r.hijack_actions={[1]=0,[2]=1};r.shortcut_action=1024;r.hijack_state=4
 assert(r:takeover(2));eq(v.calls[1][1],1024);eq(v.calls[1][2],nil)
 v.is_battle=true;v.player=1;v.countdown=30;eq(r:evidence(c()),nil)
 v.countdown=0;v.time_limit=0;eq(r:evidence(c()),nil);v.time_limit=1800;v.state=0;eq(r:evidence(c()),nil);v.state=4;eq(r:evidence(c()),2);eq(r:tick(),'takeover_observed')
 v.ended=true;eq(r:evidence(c()),nil)
end)
test('native hijack replacement and rejected request never grant input permission',function()
 local v,r,c=fixture({HijackPlayer=13});r.hijack_actions={[1]=0,[2]=1};r.shortcut_action=1024;r.hijack_state=4
 v.rejected=true;eq(r:takeover(1),false);eq(r:evidence(c()),nil)
 v.rejected=false;assert(r:takeover(1));v.is_battle=true;eq(r:evidence(c()),1)
 v.hijack_address=99;eq(r:evidence(c()),nil)
end)
test('player selection may wait without timing out and cancel returns read-only',function()
 local v,r,c=fixture({HijackPlayer=13});r.hijack_actions={[1]=0,[2]=1};r.shortcut_action=1024;r.hijack_state=4;r.dialog_state=2
 assert(r:takeover(1));v.state=2
 for _=1,1300 do eq(r:tick(),'waiting_native_takeover')end
 eq(r.ticks,0);eq(r:evidence(c()),nil)
 v.state=0;eq(r:tick(),'native_takeover_cancelled');eq(r.requested_side,nil)
end)
test('timer pause hook only skips the live verified local takeover controller',function()
 local v,r,c=fixture({HijackPlayer=13});local hook
 r.pause={held=true,confirmed=function()return true end}
 r.sdk.PreHookResult={SKIP_ORIGINAL=9}
 local original=r.sdk.hook
 r.sdk.hook=function(method,pre,post)if not hook then hook=pre end;original(method,pre,post)end
 r:install();assert(hook);r.hijack_actions={[1]=0,[2]=1};r.hijack_state=4
 v.is_battle=true;eq(hook({[2]=9}),9)
 eq(hook({[2]=99}),nil);v.network=true;eq(hook({[2]=9}),nil)
 v.network=false;r.pause.held=false;eq(hook({[2]=9}),nil)
 r.pause.held=true;v.countdown=2;eq(hook({[2]=9}),nil)
 v.countdown=0;r:shutdown();eq(hook({[2]=9}),nil)
end)
print('replay: '..passed..' passed')
