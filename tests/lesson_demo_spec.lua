package.path='./reframework/autorun/?.lua;'..package.path
local Demo=require('FootworkCoach/lesson_demo')
local Executor=require('FootworkCoach/executor')
local U=require('FootworkCoach/util')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(name,fn)local ok,err=pcall(fn);assert(ok,name..': '..tostring(err));passed=passed+1;print('ok '..passed..' - '..name)end
local function fixture(options)
 options=options or{}
 local f={captures=0,requests=0,arms=0,cancels=0,restore_count=0,write_frames=0}
 local function player(character,x)return{character=character,style='classic',x=x,y=0,hp=10000,drive=60000,
  super=0,action_id=0,action_frame=0,state_name='STAND',hitstun=0,blockstun=0,hitstop=0,facing_right=x<0}end
 f.s={context={mode=2,network_checked=true,network_battle=false,training_verified=true},
  frame=100,source_frame=100,round=1,battle_instance=9,segment_key='first',paused=true,
  players={player(32,-1),player(1,1)},objects={known=true,count=0}}
 f.pause={owners={lesson=true}}
 function f.pause:acquire(owner)
  if f.pause_fail then return false,'fixture_pause_failed'end
  if options.delayed_pause and next(self.owners)and not f.s.paused then return false,'pause_lease_lost'end
  self.owners[owner]=true
  if options.delayed_pause and owner=='demo_transition'then f.pending_pause=true else f.s.paused=true end
  return true
 end
 function f.pause:confirmed()return f.s.paused==true and not f.pause_unconfirmed end
 function f.pause:release(owner)self.owners[owner]=nil;f.s.paused=next(self.owners)~=nil;return true end
 f.input={executor=Executor.new()}
 function f.input:arm(plan,s,side)f.arms=f.arms+1;local ok,why=self.executor:arm(plan,side,s,true);self.demo=ok;return ok,why end
 function f.input:cancel(reason)f.cancels=f.cancels+1;self.executor:cancel(reason);self.demo=false end
 f.restore={status='idle'}
 function f.restore:forget_anchor()self.anchor=nil end
 function f.restore:capture(s)f.captures=f.captures+1;if f.capture_fail then return false,'fixture_capture_failed'end;self.anchor=U.copy(s);return true end
 function f.restore:cancel(reason)self.status=reason;self.result=nil end
 function f.restore:request(target,current)
  if options.delayed_pause then
   eq(current.paused,true);assert(f.pause:confirmed());local held,why=f.pause:acquire('restored_anchor');assert(held,why)
  end
  f.requests=f.requests+1;if f.request_fail then return false,'fixture_request_failed'end
  self.target=U.copy(target);self.status='waiting_native';return true
 end
 function f.restore:tick(s)
  if f.restore_fail then self.status='fixture_restore_failed';return self.status end
  if f.restore_wait then return self.status end
  f.restore_count=f.restore_count+1;f.s=U.copy(self.target);f.s.segment_key='restored:'..f.restore_count
  if f.bad_restore then f.s.players[1].hp=9000 end
  f.s.paused=true;self.result=U.copy(f.s);self.status='verified';return self.status
 end
 f.d=Demo.new{input=f.input,pause=f.pause,restore=f.restore,build_label='test-build'}
 local function option(id,mask)
  return{id=id,title=id,command='LP',certainty='conditional_reference',steps={{actions={['600']=true}}},
   plan={source='notation_reference',runtime_verified=false,steps={{relative_mask=mask or 16,frames=2},{relative_mask=0,frames=1}}}}
 end
 f.point={id='point',own_character=32,side=1,topic='punish',options={option('a'),option('b',32)}}
 function f:begin()return self.d:begin(self.point,self.s,1)end
 function f:step(observation,control)
  if self.pending_pause then self.pending_pause=nil;self.s.paused=true end
  if self.d.status~='restoring'and not self.s.paused then
   self.s.frame=self.s.frame+1;self.s.source_frame=self.s.source_frame+1
   self.s.players[1].action_frame=self.s.players[1].action_frame+1
   if self.input.demo then
    local a=self.input.executor:input(self.s,1,false)
    if a~=nil then self.write_frames=self.write_frames+1 end
    if not self.input.executor.plan then self.input.demo=false end
   end
  end
  return self.d:tick(self.s,observation,control)
 end
 function f:finish_attempt()
  for _=1,20 do self:step({neutral=true,sequence_open=false});if self.d.status=='restoring'or self.d.status=='failed'then return end end
  error('attempt did not finish')
 end
 return f
end
test('unverified source recipes can be demonstrated as attempts',function()
 local f=fixture();assert(f:begin());eq(f.captures,1);eq(f.arms,1);eq(f.d.status,'waiting_resume');eq(f.s.paused,false)
 eq(f.d.option.plan.runtime_verified,false);assert(f.d.notice:find('来源配方试演',1,true))
end)
test('explicit knowledge and unknown or unavailable feasibility cannot execute retained recipes',function()
 for _,kind in ipairs({'knowledge_only','unknown','unavailable'})do
  local f=fixture();f.point.options[2]=nil
  if kind=='knowledge_only'then f.point.options[1].knowledge_only=true
  else f.point.options[1].feasibility={status=kind}end
  f.point.options[1].plan.runtime_verified=true
  eq(f:begin(),false);eq(f.d.reason,'no_compilable_options');eq(f.arms,0);eq(f.captures,0)
  eq(f.d.skipped[1].reason,kind=='knowledge_only'and'knowledge_only_option'or'feasibility_'..kind)
 end
 local f=fixture();f.point.options[1].feasibility={status='unknown'}
 assert(f:begin());eq(f.d.option.id,'b');eq(f.arms,1);eq(#f.d.skipped,1)
end)
test('conditional feasibility can attempt an already compiled recipe without upgrading its evidence',function()
 local f=fixture();f.point.options[2]=nil;f.point.options[1].feasibility={status='conditional'}
 assert(f:begin());eq(f.d.option.plan.runtime_verified,false);f:finish_attempt()
 eq(f.d.records[1].counter_verified,false);eq(f.d.records[1].grade,'observation_only')
end)
test('malformed options and missing fighter snapshots never arm a demonstration',function()
 local f=fixture();f.point.options[1]=42;local ok,why=f:begin();eq(ok,false);eq(why,'invalid_lesson_option');eq(f.arms,0);eq(f.captures,0)
 f=fixture();f.s.players[2]=nil;ok,why=f:begin();eq(ok,false);eq(why,'pause_local_training_first');eq(f.arms,0);eq(f.captures,0)
end)
test('malformed sparse and non-table recipe steps cannot be armed',function()
 eq(Executor.validate({steps={42}}),false)
 eq(Executor.validate({steps={[1]={frames=1,relative_mask=16},[3]={frames=1,relative_mask=0}}}),false)
 local f=fixture();f.point.options[1].plan.steps={42};f.point.options[2]=nil
 eq(f:begin(),false);eq(f.arms,0);eq(f.captures,0)
end)
test('all options run in source order from native restored anchors including a final restore',function()
 local f=fixture();assert(f:begin());f:finish_attempt();eq(f.requests,1);eq(#f.d.records,1);eq(f.arms,1)
 f:step();eq(f.arms,2);eq(f.d.option.id,'b');eq(f.s.segment_key,'restored:1');eq(f.s.paused,false)
 f:finish_attempt();eq(f.requests,2);f:step();eq(f.d.status,'completed');eq(f.arms,2);eq(#f.d.records,2)
 eq(f.d.records[1].option_id,'a');eq(f.d.records[2].option_id,'b');eq(f.s.source_frame,100);eq(f.s.paused,true)
 assert(f.pause.owners.demo_result);eq(f.pause.owners.lesson,nil);eq(f.d.records[1].counter_verified,false)
end)
test('records retain observed hits and changes without promoting a counter claim',function()
 local f=fixture();f.point.options[2]=nil;assert(f:begin())
 f.s.players[1].action_id=600;f.s.players[1].state_name='ATTACK';f.s.players[2].hp=9200;f.s.players[2].hitstun=12
 f:step({neutral=false,sequence_open=true,events={{kind='action',action=600}}});f.s.players[1].state_name='STAND';f.s.players[2].hitstun=0
 f:finish_attempt();local r=f.d.records[1]
 eq(r.contact,'hit');eq(r.opponent_hp_change,-800);eq(r.grade,'observation_only');eq(r.full_state_equality_proven,false)
 eq(r.source_certainty,'conditional_reference');eq(r.recipe_runtime_verified,false);eq(r.actions[1],600);eq(r.first_action_after_frames,1)
 eq(r.expected_route_observed,true);eq(r.expected_steps_observed,1);eq(r.expected_step_count,1)
end)
test('separate HP losses survive training regeneration without certifying ambiguous damage',function()
 local f=fixture();f.point.options[2]=nil;assert(f:begin())
 local other=f.s.players[2]
 for _,hp in ipairs({9600,9600,9200,10000})do
  f.s.players[1].hp=hp;other.hp=hp;f:step({neutral=false,sequence_open=true,events={}})
 end
 f:finish_attempt();local r=f.d.records[1]
 eq(r.own_hp_change,0);eq(#r.own_hp_losses,2);eq(r.own_hp_losses[2].amount,400)
 eq(r.opponent_hp_change,0);eq(#r.opponent_hp_losses,2)
 eq(r.opponent_hp_losses[1].amount,400);eq(r.opponent_hp_losses[2].elapsed,3)
 eq(r.opponent_hp_losses[1].contact,'damage_unknown');eq(r.counter_verified,false)
end)
test('zero stun needs exact measured local damage reaction and both hitstops',function()
 local function run(stop)
  local f=fixture();f.point.options[2]=nil
  f.point.options[1].steps={{actions={['663']=true}},{contact='hit'},{contact='hit'}}
  f.point.options[1].feasibility={reaction={252,14,14},applicable=true,runtime_verified=true,
   reaction_move=663,observed_hits={900},needed_frames=1}
  assert(f:begin())
  local me,b=f.s.players[1],f.s.players[2]
  me.action_id=663;me.hitstop=stop;b.hp=9100;b.state_name='DAMAGE';b.hitstop=14;b.action_id=252
  f:step({neutral=false,sequence_open=true,events={{kind='action',action=663}}})
  eq(f.d.attempt.expected_step,stop==14 and 3 or 2)
  return f.d.attempt.contact
 end
 eq(run(14),'hit');eq(run(0),'damage_unknown')
end)
test('a combo stays uninterrupted until its full episode and twelve neutral frames finish',function()
 local f=fixture();assert(f:begin());for _=1,140 do f:step({neutral=false,sequence_open=true})end
 eq(f.requests,0);eq(f.d.status,'running');eq(f.s.paused,false)
 for _=1,11 do f:step({neutral=true,sequence_open=false})end;eq(f.requests,0)
 f:step({neutral=false,sequence_open=true});for _=1,11 do f:step({neutral=true,sequence_open=false})end;eq(f.requests,0)
 f:step({neutral=true,sequence_open=false});eq(f.requests,0);eq(f.d.status,'waiting_restore_pause')
 f:step();eq(f.requests,1)
end)
test('native pause acknowledgement must arrive on a later tick before any same-point restore',function()
 local f=fixture{delayed_pause=true};assert(f:begin())
 for _=1,20 do
  f:step({neutral=true,sequence_open=false})
  if f.d.status=='waiting_restore_pause'then break end
 end
 eq(f.d.status,'waiting_restore_pause');eq(f.requests,0);eq(f.s.paused,false);assert(f.d:is_active())
 f:step();eq(f.d.status,'restoring');eq(f.requests,1);f:step();eq(f.arms,2)
 f:finish_attempt();f:step();eq(f.d.status,'completed');eq(f.requests,2);eq(#f.d.records,2)
end)
test('waiting for a native transition pause remains cancellable and cannot accept a guessed paused flag',function()
 local f=fixture();assert(f:begin());f.d:record('fixture',true);assert(f.d:request_restore(f.s,false))
 f.pause_unconfirmed=true;f:step();eq(f.d.status,'waiting_restore_pause');eq(f.requests,0)
 f.d:tick(f.s,nil,{human_override=true});eq(f.d.status,'cancelled');eq(f.requests,0);eq(f.pause.owners.demo_transition,nil)
end)
test('unknown scene objects never force a timeout or truncate a sequence',function()
 local f=fixture();assert(f:begin());f.s.objects={known=false}
 for _=1,800 do f:step()end
 eq(f.requests,0);eq(f.d.status,'running');eq(f.s.paused,false);assert(f.d.notice:find('物件状态未知',1,true))
end)
test('physical human input cancels ownership immediately and preserves unrelated panel leases',function()
 local f=fixture();f.pause.owners.panel=true;assert(f:begin());eq(f.s.paused,true)
 f.d:tick(f.s,nil,{human_override=true});eq(f.d.status,'cancelled');eq(f.input.demo,false);eq(f.pause.owners.panel,true)
 eq(f.s.paused,true);eq(#f.d.records,1);eq(f.d.records[1].complete,false);eq(f.requests,0)
end)
test('online transition cancels before restoration or additional inputs',function()
 local f=fixture();assert(f:begin());f.s.context.network_battle=true
 f.d:tick(f.s);eq(f.d.status,'cancelled');eq(f.input.demo,false);eq(f.requests,0);eq(f.arms,1)
end)
test('a simulation gap cannot be silently graded as a demonstration',function()
 local f=fixture();assert(f:begin());f.s.frame=f.s.frame+2;f.d:tick(f.s)
 eq(f.d.status,'cancelled');eq(f.d.reason,'simulation_gap');eq(f.d.records[1].complete,false)
end)
test('new battle identity or a swapped opponent cancels old anchors',function()
 for _,mutate in ipairs({function(s)s.battle_instance=10 end,function(s)s.players[2].character=5 end})do
  local f=fixture();assert(f:begin());mutate(f.s);f.d:tick(f.s);eq(f.d.status,'cancelled');eq(f.requests,0)
 end
end)
test('a fake verified restore with wrong health never launches the next option',function()
 local f=fixture();assert(f:begin());f:finish_attempt();f.bad_restore=true;f:step()
 eq(f.d.status,'failed');eq(f.arms,1);eq(f.input.demo,false);eq(f.pause.owners.demo_transition,nil)
end)
test('capture failure never arms input or unlocks unrelated game pauses',function()
 local f=fixture();f.capture_fail=true;f.pause.owners.panel=true;eq(f:begin(),false)
 eq(f.d.status,'failed');eq(f.arms,0);eq(f.pause.owners.panel,true);eq(f.pause.owners.lesson,true)
end)
test('restore API failure stops with a visible reason and no fabricated next route',function()
 local f=fixture();assert(f:begin());f.request_fail=true;f:finish_attempt()
 eq(f.d.status,'failed');eq(f.arms,1);eq(f.input.demo,false);assert(f.d.notice:find('fixture_request_failed',1,true))
end)
test('restoration pending time cannot trigger a route before native readback',function()
 local f=fixture();assert(f:begin());f:finish_attempt();f.restore_wait=true
 for _=1,30 do f:step()end;eq(f.d.status,'restoring');eq(f.arms,1)
 f.restore_wait=false;f:step();eq(f.arms,2)
end)
test('source data cannot arm mismatched character, build or modern classic-input recipes',function()
 for _,mutate in ipairs({function(f)f.point.own_character=1 end,
  function(f)for _,o in ipairs(f.point.options)do o.plan.build='other'end end,
  function(f)f.s.players[1].style='modern'end})do
  local f=fixture();mutate(f);eq(f:begin(),false);eq(f.d.reason,'no_compilable_options');eq(f.arms,0);eq(f.captures,0)
 end
end)
test('unsupported options remain visible as skipped knowledge while executable ones run',function()
 local f=fixture();f.point.options[1].plan=nil;assert(f:begin());eq(#f.d.routes,1);eq(#f.d.skipped,1);eq(f.d.skipped[1].id,'a');eq(f.d.option.id,'b')
end)
test('native replay watch requires takeover and never arms input',function()
 local f=fixture();f.s.context.mode=24;f.s.context.training_verified=false;f.s.context.replay_verified=true
 eq(f:begin(),false);eq(f.d.reason,'takeover_required');eq(f.arms,0)
end)
test('native takeover cannot arm the player other than the verified takeover side',function()
 local f=fixture();f.s.context.mode=24;f.s.context.replay_verified=true;f.s.context.native_takeover_verified=true;f.s.context.takeover_side=2
 eq(f:begin(),false);eq(f.d.reason,'native_takeover_side_mismatch');eq(f.arms,0)
end)
test('the final result pause can be explicitly released into ordinary gameplay',function()
 local f=fixture();f.point.options[2]=nil;assert(f:begin());f:finish_attempt();f:step()
 eq(f.d.status,'completed');assert(f.d:release_result());eq(f.s.paused,false);eq(f.d.status,'idle');eq(f.d:release_result(),false)
end)
test('sending a recipe without the expected move does not certify that route was demonstrated',function()
 local f=fixture();f.point.options[2]=nil;assert(f:begin());f:finish_attempt()
 local r=f.d.records[1];eq(r.complete,true);eq(r.expected_route_observed,false);eq(r.expected_steps_observed,0)
 eq(r.counter_verified,false)
end)
test('native restoration reporting the wrong takeover side is rejected before another input',function()
 local f=fixture();f.s.context.mode=24;f.s.context.replay_verified=true;f.s.context.native_takeover_verified=true;f.s.context.takeover_side=1
 assert(f:begin());f:finish_attempt();local native_tick=f.restore.tick
 f.restore.tick=function(self,s)local status=native_tick(self,s);self.result.context.takeover_side=2;return status end
 f:step();eq(f.d.status,'failed');eq(f.d.reason,'control_side_changed');eq(f.arms,1)
end)
print('lesson demo: '..passed..' passed')
