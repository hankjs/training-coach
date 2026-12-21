package.path='./reframework/autorun/?.lua;'..package.path
local B=require('FootworkCoach/comparison')
local U=require('FootworkCoach/util')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function fixture()
 local a={context={mode=2,network_checked=true,network_battle=false,training_verified=true},paused=true,round=1,source_frame=100,battle_instance=9,
  players={{character=1,style='classic',x=-1,hp=10000,action_id=0},{character=2,style='modern',x=1,hp=10000,action_id=0}}}
 local candidates={{option=1,name='退步',plan={steps={{dir='back',frames=12}}}},
  {option=4,name='停步',plan={steps={{dir='neutral',frames=45}}}}}
 local result={reason='time_limit',frames=120,hp_change=0,opponent_hp_change=0,drive_change=0,distance_change=1,contact='none_observed'}
 return B.new(),a,candidates,result
end
test('comparison requires two executable plans and a confirmed paused local anchor',function()
 local b,a,c=fixture();eq(b:begin(a,1,{c[1]},1),false);eq(b:begin(a,1,c,nil),false)
 a.paused=false;eq(b:begin(a,1,c,1),false);a.paused=true;assert(b:begin(a,1,c,1))
end)
test('invalid player and missing battle identity cannot start a comparison',function()
 local b,a,c=fixture();eq(b:begin(a,3,c,3),false);a.battle_instance=nil;eq(b:begin(a,1,c,1),false)
end)
test('watch replay and network battle cannot run branch plans',function()
 local b,a,c=fixture();a.context.mode=24;a.context.replay_verified=true;eq(b:begin(a,1,c,1),false)
 a.context.native_takeover_verified=true;a.context.takeover_side=2;eq(b:begin(a,1,c,1),false)
 assert(b:begin(a,2,c,2));a.context.network_battle=true;eq(b:begin(a,2,c,2),false)
end)
test('unknown attack descriptions never turn into executable candidates',function()
 local b,a,c=fixture();c[2].plan={command='236HP'};eq(b:begin(a,1,c,1),false);eq(b.state,'idle')
end)
test('candidate and anchor ownership excludes subsequent caller mutation',function()
 local b,a,c=fixture();assert(b:begin(a,1,c,1));c[1].plan.steps[1].frames=0;a.players[1].hp=1
 eq(b:current().plan.steps[1].frames,12);eq(b.anchor.players[1].hp,10000)
end)
test('every next candidate waits for verified original observations',function()
 local b,a,c,r=fixture();b:begin(a,1,c,1);eq(b:complete(r),'restore');eq(b.state,'restoring');eq(b:current().option,4)
 eq(b:complete(r),false);assert(b:restored(U.copy(a)));eq(b:complete(r),'result');eq(#b.rows,2)
end)
test('same coordinates with changed HP cancel the remaining branches',function()
 local b,a,c,r=fixture();b:begin(a,1,c,1);b:complete(r);local bad=U.copy(a);bad.players[2].hp=9999
 eq(b:restored(bad),false);eq(b.state,'idle');eq(#b.rows,1)
end)
test('different source frame or battle cannot satisfy comparison restoration',function()
 for _,field in ipairs({'source_frame','battle_instance'})do local b,a,c,r=fixture();b:begin(a,1,c,1);b:complete(r)
  local bad=U.copy(a);bad[field]=bad[field]+1;eq(b:restored(bad),false)end
end)
test('interrupted or shortened branches never produce a comparison row',function()
 for _,reason in ipairs({'human_override','controller_unavailable','manual_finish','simulation_gap'})do
  local b,a,c,r=fixture();b:begin(a,1,c,1);r.reason=reason;eq(b:complete(r),false);eq(#b.rows,0);eq(b.state,'idle')
 end
 local b,a,c,r=fixture();b:begin(a,1,c,1);r.frames=40;eq(b:complete(r),false)
end)
test('results preserve observed outcomes without promising counters or win rates',function()
 local b,a,c,r=fixture();b:begin(a,1,c,1);r.hp_change=-500;b:complete(r);r.hp_change=0;assert(b:restored(a));b:complete(r)
 eq(b.rows[1].result.hp_change,-500);eq(b.rows[1].guaranteed_counter,false);eq(b.rows[1].one_trial_only,true)
 assert(b:summary():find('每项只有一次分支观测',1,true));assert(b:summary():find('距离',1,true))
end)
print('comparison: '..passed..' passed')
