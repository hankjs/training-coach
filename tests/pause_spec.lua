package.path='./reframework/autorun/?.lua;'..package.path
local Pause=require('FootworkCoach/pause')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function fixture()
 local v={mode=2,network=false,bits=64,address=1,calls={}}
 local pm={get_address=function()return v.address end,get_field=function()return v.bits end,
  call=function(_,name,on,kind)
   eq(name,'requestPause');eq(kind,8);v.calls[#v.calls+1]={on,kind}
   if v.fail then error('native refused')end
   if v.fail_reacquire and on then error('native reacquire refused')end
   if not v.delayed then v.bits=on and 320 or 64 end
   if not on and v.replace_on_release then v.address=2 end
  end}
 local sdk={get_managed_singleton=function()if not v.missing then return pm end end}
 local adapter={context=function()return{mode=v.mode,network_checked=true,network_battle=v.network,training_verified=true,replay_verified=true}end}
 return v,Pause.new(sdk,adapter)
end
test('one native acquire for multiple owners; last owner releases once',function()
 local v,p=fixture();assert(p:acquire('point'));assert(p:acquire('menu'));assert(p:acquire('point'));eq(#v.calls,1)
 assert(p:confirmed());p:release('menu');eq(#v.calls,1);p:release('point');eq(#v.calls,2);eq(v.calls[2][1],false)
end)
test('pre-existing native menu pause is never acquired or released',function()
 local v,p=fixture();v.bits=320;eq(p:acquire('menu'),false);p:release_all();eq(#v.calls,0);eq(v.bits,320)
end)
test('a native request is not reported as confirmed before readback',function()
 local v,p=fixture();v.delayed=true;assert(p:acquire('point'));eq(p:confirmed(),false);v.bits=320;eq(p:confirmed(),true)
end)
test('versus and network contexts cannot request a pause',function()
 local v,p=fixture();v.mode=14;eq(p:acquire('menu'),false);v.mode=2;v.network=true;eq(p:acquire('menu'),false);eq(#v.calls,0)
end)
test('replay mode can hold a presentation pause without input execution',function()
 local v,p=fixture();v.mode=24;local paused=false;local calls={}
 p.replay_api=function()return{get_address=function()return 7 end,call=function(_,method,arg)
  if method=='get_IsPaused'then return paused end
  calls[#calls+1]=method;paused=method=='pauseOnly'
 end},8192,1 end
 assert(p:acquire('point'));eq(p:poll(),true);eq(paused,true);v.bits=64;eq(p:confirmed(),true)
 p:release_all();eq(#v.calls,2);eq(paused,false);eq(calls[1],'pauseOnly');eq(calls[2],'resume')
end)
test('transition cleanup releases only the existing lease',function()
 local v,p=fixture();assert(p:acquire('point'));v.network=true;eq(p:poll(),false);eq(#v.calls,2);eq(p.held,false)
end)
test('replacement singleton is not given an unrelated release',function()
 local v,p=fixture();assert(p:acquire('point'));v.address=2;p:release_all();eq(#v.calls,1)
end)
test('missing or unreadable manager does not become an owned pause',function()
 local v,p=fixture();v.missing=true;eq(p:acquire('point'),false);eq(p.held,nil);v.missing=false;v.bits=nil;eq(p:acquire('point'),false)
end)
test('failed native acquire does not schedule a later release',function()
 local v,p=fixture();v.fail=true;eq(p:acquire('point'),false);p:release_all();eq(#v.calls,1)
end)
test('failed native pause rolls back only the replay pause it just acquired',function()
 local v,p=fixture();v.mode=24;v.fail=true;local paused=false
 p.replay_api=function()return{get_address=function()return 7 end,call=function(_,method)
  if method=='get_IsPaused'then return paused end
  if method=='pauseOnly'then paused=true elseif method=='resume'then paused=false end
 end},8192,1 end
 eq(p:acquire('lesson'),false);eq(paused,false);eq(p.replay_address,nil);eq(#v.calls,1)
end)
test('release is idempotent across stop and script reset',function()
 local v,p=fixture();assert(p:acquire('point'));p:release_all();p:release_all();p:release('point');eq(#v.calls,2)
end)
test('external menu detection distinguishes this lease from native ownership',function()
 local v,p=fixture();eq(p:external(),false);assert(p:acquire('menu'));eq(p:external(),false);p:release_all();v.bits=320;eq(p:external(),true)
end)
test('lost pause ownership cannot be silently shared with a new owner',function()
 local v,p=fixture();assert(p:acquire('point'));v.bits=64;eq(p:acquire('launch'),false);eq(p.owners.launch,nil)
end)
test('an explicit practice launch may resume a previously paused replay',function()
 local v,p=fixture();v.mode=24;local paused=true
 p.replay_api=function()return{get_address=function()return 7 end,call=function(_,method)
  if method=='get_IsPaused'then return paused end
  if method=='resume'then paused=false end
 end},8192,1 end
 assert(p:acquire('menu'));p:release_all();eq(paused,true)
 assert(p:acquire('menu'));assert(p:acquire('practice_launch'));p:release_all();eq(paused,false)
end)
test('a failed practice launch cannot resume a later external replay pause',function()
 local v,p=fixture();v.missing=true;eq(p:acquire('practice_launch'),false)
 eq(p.resume_replay,nil);p:release_all();v.missing=false;v.mode=24;local paused=true
 p.replay_api=function()return{get_address=function()return 7 end,call=function(_,method)
  if method=='get_IsPaused'then return paused end
  if method=='resume'then paused=false end
 end},8192,1 end
 assert(p:acquire('menu'));p:release_all();eq(paused,true)
end)
test('a replay UI transition cannot silently resume an owned coach menu',function()
 local v,p=fixture();v.mode=24;local paused=false;local address=7;local calls=0
 p.replay_api=function()return{get_address=function()return address end,call=function(_,method)
  if method=='get_IsPaused'then return paused end
  if method=='pauseOnly'then paused=true;calls=calls+1 end
 end},8192,1 end
 assert(p:acquire('menu'));eq(calls,1);paused=false;v.bits=64
 eq(p:poll(),true);eq(paused,true);eq(calls,2)
 address=8;paused=false;eq(p:poll(),false);eq(calls,2)
 v.network=true;eq(p:poll(),false);eq(calls,2)
end)
test('native restart transition uses only a replay lease and preserves the native pause bit',function()
 local v,p=fixture();v.mode=24;v.bits=320;local paused=false;local menu=false
 p.adapter.context=function()return{mode=24,network_checked=true,network_battle=v.network,replay_verified=true,native_takeover_verified=true}end
 p.replay_api=function()return{get_address=function()return 7 end,call=function(_,method)
  if method=='get_IsPaused'then return paused end
  if method=='get_IsPauseMenuOpened'or method=='get_IsDialogOpend'then return menu end
  if method=='pauseOnly'then paused=true elseif method=='resume'then paused=false else error(method)end
 end},8192,1 end
 menu=true;eq(p:acquire_replay('restored_anchor'),false);eq(paused,false)
 menu=false;assert(p:acquire_replay('restored_anchor'));assert(p:confirmed());eq(#v.calls,0)
 assert(p:acquire('practice_launch'));p:release_all();eq(paused,false);eq(v.bits,320);eq(#v.calls,0)
 v.network=true;eq(p:acquire_replay('restored_anchor'),false)
end)
test('native load rearm toggles only the existing kind-eight lease and retains all owners',function()
 local v,p=fixture();assert(p:acquire('restored_anchor'));assert(p:acquire('demo_transition'))
 assert(p:rearm('restored_anchor'));eq(#v.calls,3);eq(v.calls[2][1],false);eq(v.calls[3][1],true)
 eq(v.calls[2][2],8);eq(v.calls[3][2],8);assert(p.owners.restored_anchor);assert(p.owners.demo_transition)
 eq(p.held,true);eq(p.pm_owned,true);assert(p:confirmed())
end)
test('rearm refuses unowned external replaced lost-bit and online pauses before native writes',function()
 for _,mutate in ipairs({function(v,p)p.owners.restored_anchor=nil end,function(v,p)p.pm_owned=false end,
  function(v,p)v.address=2 end,function(v,p)v.bits=64 end,function(v,p)v.network=true end,function(v,p)v.mode=14 end})do
  local v,p=fixture();assert(p:acquire('restored_anchor'));mutate(v,p);local calls=#v.calls
  eq(p:rearm('restored_anchor'),false);eq(#v.calls,calls)
 end
 local v,p=fixture();v.bits=320;eq(p:rearm('restored_anchor'),false);eq(#v.calls,0)
end)
test('a manager replaced between rearm requests never receives a new pause or later release',function()
 local v,p=fixture();assert(p:acquire('restored_anchor'));v.replace_on_release=true
 eq(p:rearm('restored_anchor'),false);eq(#v.calls,2);eq(v.calls[2][1],false);eq(p.held,false)
 p:release_all();eq(#v.calls,2)
end)
test('a failed rearm reacquire retains same-manager ownership for bounded stop cleanup',function()
 local v,p=fixture();assert(p:acquire('restored_anchor'));v.fail_reacquire=true
 eq(p:rearm('restored_anchor'),false);eq(#v.calls,3);eq(v.calls[2][1],false);eq(v.calls[3][1],true)
 p:release_all();eq(#v.calls,4);eq(v.calls[4][1],false);eq(p.held,false)
end)
print('pause: '..passed..' passed')
