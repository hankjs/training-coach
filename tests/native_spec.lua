package.path='./reframework/autorun/?.lua;'..package.path
local Native=require('FootworkCoach/native')
local Executor=require('FootworkCoach/executor')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);if not ok then error(n..': '..tostring(e))end;passed=passed+1;print('ok '..passed..' - '..n)end
local function fixture()
 local v={writes={},pad=0,contexts=0,snapshots=0,mode=2,network=false}
 local function context()v.contexts=v.contexts+1;local c={mode=v.mode,network_checked=true,network_battle=v.network,training_verified=true,replay_verified=true};if v.deny_at and v.contexts>=v.deny_at then c.network_battle=true end;return c end
 local function player(i)return{facing_right=i==1,get_address=function()return i end,set_field=function(_,k,x)v.writes[#v.writes+1]={side=i,key=k,value=x}end}end
 local players={mcPlayer={[0]=player(1),[1]=player(2)}}
 v.s={context=context(),frame=10,source_frame=10,paused=true,segment_key='a',players={{facing_right=true},{facing_right=false}}}
 local storage={}
 local dev={call=function(_,k,i)if k=='get_Count' then return 1 elseif k=='get_Item' and i==0 then return {call=function()return v.pad end}end;error('device')end}
 local api={get_native_singleton=function()return{}end,call_native_func=function()return dev end,to_int64=function(x)return x end}
 function api.find_type_definition(name)
  if name=='nBattle.cPlayer' then return{get_method=function()return'method'end}end
  if name=='via.hid.GamePad' then return{}end
  if name=='gBattle' then return{get_field=function()return{get_data=function()return players end}end}end
 end
 function api.hook(_,pre,post)v.pre,v.post=pre,post end
 local adapter={context=context,snapshot=function()v.snapshots=v.snapshots+1;v.s.context=context();return v.s end}
 local executor=Executor.new()
 local bridge=Native.new(api,adapter,{},executor,{get_hook_storage=function()return storage end})
 assert(bridge:install())
 function v:arm(side)local good,reason=bridge:arm(side or 1,self.s,true,{steps={{dir='back',frames=2}}});assert(good,tostring(reason));self.s.paused=false;self.s.frame=11 end
 function v:tick(side)self.pre({[2]=side or 1});self.post(123)end
 return v,bridge,executor,api
end
test('installed hook stays read-only until explicitly armed',function()local v=fixture();v:tick();eq(#v.writes,0);eq(v.snapshots,0)end)
test('post hook writes absolute and relative fields for only selected player',function()local v=fixture();v:arm(2);v:tick(1);eq(#v.writes,0);v:tick(2);eq(#v.writes,2);eq(v.writes[1].side,2);eq(v.writes[1].value,8);eq(v.writes[2].value,8)end)
test('network transition between pre and post prevents every write',function()local v,b=fixture();v:arm();v.pre({[2]=1});v.network=true;v.post(123);eq(#v.writes,0);eq(b.armed,false)end)
test('last moment context check also prevents writing',function()local v,b=fixture();v:arm();v.pre({[2]=1});v.deny_at=v.contexts+4;v.post(123);eq(#v.writes,0);eq(b.armed,false)end)
test('mode changes to replay stop execution rather than carrying ownership',function()local v,b=fixture();v:arm();v.mode=24;v:tick();eq(#v.writes,0);eq(v.snapshots,0);eq(b.armed,false)end)
test('human face button aborts input automation',function()local v,b,e=fixture();v:arm();v.pad=32;v:tick();eq(#v.writes,0);eq(e.status,'human_override')end)
test('native Start may resume a prepared paused demonstration',function()local v=fixture();v:arm();v.pad=32768;v:tick();eq(#v.writes,2)end)
test('unplugged controller stops instead of continuing blind',function()local v,b=fixture();v:arm();b.device=3;v:tick();eq(#v.writes,0);eq(b.armed,false)end)
test('reset invalidates already registered hook closures',function()local v,b=fixture();v:arm();b:shutdown();v:tick();eq(#v.writes,0)end)
test('no thread-local storage means no input hook installation',function()local v,b,e,api=fixture();local n=Native.new(api,b.adapter,{},e,{});eq(n:install(),false);eq(n.hook_ready,false)end)
test('a held launch button cannot arm execution',function()local v,b=fixture();v.pad=32;eq(b:arm(1,v.s,true,{steps={{dir='back',frames=2}}}),false);eq(b.armed,false)end)
test('no cleanup write occurs on shutdown or cancel',function()local v,b=fixture();v:arm();v:tick();eq(#v.writes,2);b:disarm();b:shutdown();eq(#v.writes,2)end)
test('unreadable HID buttons are not treated as neutral input',function()local v,b=fixture();v:arm();v.pad=nil;v:tick();eq(#v.writes,0);eq(b.armed,false)end)
test('menu release requires readable neutral buttons in an allowed local mode',function()
 local v,b=fixture();eq(b:buttons_released(),true)
 v.pad=64;eq(b:buttons_released(),false);v.pad=nil;eq(b:buttons_released(),false)
 v.pad=0;v.network=true;eq(b:buttons_released(),false)
end)
test('View chord and its held tail consume only local training input',function()
 local v,b=fixture();v.pad=16385;v:tick();eq(#v.writes,2);eq(v.writes[1].value,0)
 v.pad=1;v:tick();eq(#v.writes,4);v.pad=0;v:tick();eq(#v.writes,4)
 v.network=true;v.pad=16385;v:tick();eq(#v.writes,4)
end)
test('native menu A and B remain readable despite UI state bits',function()
 local v,b=fixture();v.pad=131104;eq(b:pad().mask,32);v.pad=262272;eq(b:pad().mask,128);eq(b:buttons_released(),false)
end)
print('native: '..passed..' passed')
