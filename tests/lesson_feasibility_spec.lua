package.path='./reframework/autorun/?.lua;'..package.path
local F=require('FootworkCoach/lesson_feasibility')
local Profiles=require('FootworkCoach/lesson_profiles')
local Adviser=require('FootworkCoach/lesson_adviser')
local U=require('FootworkCoach/util')
local n=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(name,fn)local ok,e=pcall(fn);assert(ok,name..': '..tostring(e));n=n+1;print('ok '..n..' - '..name)end
local function profile()
 local p={kind='response',id='test-response',build='TEST_FIXTURE_ONLY',own_character=32,opponent_character=1,style='classic',
  evidence={level='game_verified',id='test-evidence',recorded_at='2026-12-21',samples=3,source='local_game_test',passed=true,test_id='test'},
  topic='whiff',option_id='LP',own_action_id=600,own_start_action_id=0,opponent_action_id=600,
  own_state='STAND',opponent_state='ATCK',opponent_phase='recovery',distance_unit='native_x',range_method='bounded_context_test',
  facing='toward',opponent_facing='toward',own_ready='free',input_frames=0,travel_frames=0,startup_frames=4,
  window_kind='action_frame',opponent_ready_frame=14,timing_method='measured_input_to_contact',resources={},objects_count=0,expected_contact='hit',
  plan_scope='first_response_only',command='LP',
  plan={source='local_observed_recipe',build='TEST_FIXTURE_ONLY',style='classic',character=32,runtime_verified=true,
   steps={{relative_mask=16,frames=2},{relative_mask=0,frames=1}}}}
 for key,bounds in pairs({own_frame={0,999},opponent_frame={7,13},own_y={0,0},opponent_y={0,0},own_dx={0,0},
  opponent_dx={0,0},opponent_dy={0,0},distance={1,2}})do p[key..'_min']=bounds[1];p[key..'_max']=bounds[2]end
 return p
end
local function snapshot(frame)
 local function player(i)return{character=i==1 and 32 or 1,style='classic',x=i==1 and -1 or 1,y=0,
  facing_right=i==1,action_id=i==1 and 0 or 600,action_frame=i==1 and 0 or 7,action_total=20,
  state_name=i==1 and'STAND'or'ATCK',hp=10000,hitstun=0,blockstun=0,hitstop=0,drive=60000}end
 return{build_label='TEST_FIXTURE_ONLY',frame=frame or 2,source_frame=frame or 2,round=1,segment_key='one',battle_instance=10,
  context={mode=2,network_checked=true,network_battle=false,training_verified=true},players={player(1),player(2)},
  paused=false,objects={known=true,count=0}}
end
local option={id='LP',title='LP',command='LP',startup=4,steps={{actions={['600']=true}}}}
local other_row={name='Poke',startup=4,active=3}
local function loaded(rows)
 local p=Profiles.new(function()return{schema=Profiles.schema,profiles=rows or{profile()}}end)
 assert(p:reload());return p
end
local function assess(p,s,previous,o)
 s=s or snapshot();previous=previous or snapshot(s.frame-1);o=o or option
 local situation=F.situation(s,1,nil,other_row,previous)
 local profiles=loaded({p or profile()})
 return F.assess(s,1,(p or{}).topic or'whiff',o,situation,profiles:responses(s,1,{o})),situation
end
test('modern impact is restricted to the measured opener, gauges and position',function()
 local p=profile()
 p.topic='impact';p.style='modern';p.plan.style='modern';p.opponent_character=10;p.opponent_style='classic'
 p.option_id='counter_di';p.own_action_id=855;p.opponent_action_id=855;p.opponent_state='SPECIAL'
 p.opponent_frame_min=0;p.opponent_frame_max=0;p.opponent_phase='impact_start';p.distance_min=2
 p.window_kind='none';p.opponent_ready_frame=nil;p.resources={drive_min=60000,drive_max=60000}
 p.plan.steps={{relative_mask=4096,frames=1}}
 p.impact_loss=400;p.observed_hits={960};p.startup_frames=112;p.observed_frames={112}
 local s=snapshot();local a,b=s.players[1],s.players[2]
 a.style='modern';a.input_relative=0;b.character=10;b.action_id=855;b.action_frame=0;b.input_relative=576;b.state_name='SPECIAL'
 local o={id='counter_di',steps={{actions={['855']=true}}}}
 local function check()return assess(p,s,snapshot(1),o).applicable end
 assert(check());b.drive=50000;assert(not check());b.drive=60000
 b.x=1.01;assert(not check());b.x=1
 b.input_relative=0;assert(not check());b.input_relative=576
 s.context.mode=24;assert(not check())
 p.distance_min=1;assert(not pcall(loaded,{p}))
end)
test('post-block requires exact guard provenance and allows fractional own animation frames',function()
 local s=snapshot();local p=profile()
 s.players[1].state_name='SIT';s.players[1].action_frame=15.000244140625
 p.own_state='SIT';p.own_frame_min=s.players[1].action_frame;p.own_frame_max=p.own_frame_min
 p.topic='punish';p.opponent_phase='post_block';p.blocked_action=637;p.guard_elapsed=31
 p.observed_hits={840};p.observed_frames={4}
 p.delayed_guard=0;assert(not pcall(loaded,{p}));p.delayed_guard=5
 local db=loaded({p});local situation=F.situation(s,1,nil,nil,snapshot(1))
 local function check()return F.assess(s,1,p.topic,option,situation,db:responses(s,1,{option}))end
 assert(not check().applicable)
 situation.blocked_action=637;situation.guard_elapsed=31
 local f=check();assert(f.applicable);eq(f.counter_verified,false);eq(f.window_basis,'passive_guard_control');eq(f.delayed_guard,5)
 situation.guard_elapsed=30;assert(not check().applicable)
 situation.guard_elapsed=31;situation.blocked_action=638;assert(not check().applicable)
 p.delay_test={5,'miss','guard'};assert(not pcall(loaded,{p}))
 p.delayed_guard=nil;assert(loaded({p}))
 p.delay_test[2]='hit';assert(not pcall(loaded,{p}));p.delay_test=nil
 p.blocked_action=nil;assert(not pcall(loaded,{p}))
end)
test('source-only options without a response contract cannot become usable by startup arithmetic',function()
 local s=snapshot();local situation=F.situation(s,1,nil,other_row,snapshot(1))
 local f=F.assess(s,1,'whiff',option,situation,{})
 eq(f.status,'unknown');eq(f.applicable,nil);eq(situation.distance_native,2);eq(situation.remaining_animation,13)
 eq(situation.opponent_phase,'recovery');eq(situation.timing_basis,'source_frames')
end)
test('a matching locally tested distance state input and deadline contract is usable',function()
 local f=assess();eq(f.status,'verified');eq(f.applicable,true);eq(f.range_min,1);eq(f.range_max,2)
 eq(f.needed_frames,4);eq(f.window_frames,7);eq(f.slack_frames,3);eq(f.counter_verified,false)
end)
test('the same light normal outside its own tested distance is unavailable',function()
 local s=snapshot();s.players[1].x=-2;local before=U.copy(s);before.frame=1
 local f=assess(profile(),s,before);eq(f.status,'unavailable');eq(f.applicable,nil);eq(f.distance_native,3)
end)
test('walking and input preparation consume the response window instead of borrowing raw startup',function()
 local p=profile();p.travel_frames=3;local f=assess(p);eq(f.needed_frames,7);eq(f.slack_frames,0);eq(f.applicable,true)
 p.travel_frames=4;f=assess(p);eq(f.status,'unavailable');eq(f.summary,'窗口不足');eq(f.needed_frames,8)
 p.travel_frames=0;p.input_frames=4;f=assess(p);eq(f.status,'unavailable');eq(f.applicable,nil)
end)
test('actual first actionable state overrides a still-long idle animation',function()
 local p=profile();p.opponent_state='STAND';p.opponent_phase='neutral'
 local s=snapshot();s.players[2].state_name='STAND';s.players[2].action_total=999
 local f=assess(p,s);eq(f.status,'unavailable');eq(f.summary,'对方已能行动')
end)
test('neutral choices remain conditional rather than forced punish windows',function()
 local p=profile();p.window_kind='none';p.opponent_ready_frame=nil;p.opponent_state='STAND';p.opponent_phase='neutral'
 local s=snapshot();s.players[2].state_name='STAND'
 local f=assess(p,s);eq(f.status,'conditional');eq(f.applicable,true);eq(f.window_frames,nil);eq(f.counter_verified,false)
end)
test('unmeasured own recovery cannot be bypassed but a bound tested cancel may apply',function()
 local p=profile();p.own_start_action_id=700;p.own_state='ATCK';p.own_frame_min=2;p.own_frame_max=4
 local s=snapshot();s.players[1].state_name='ATCK';s.players[1].action_id=700;s.players[1].action_frame=3
 local f=assess(p,s);eq(f.status,'unavailable')
 p.own_ready='tested_cancel';f=assess(p,s);eq(f.applicable,true)
 s.players[1].hitstun=1;f=assess(p,s);eq(f.status,'unavailable');eq(f.applicable,nil)
end)
test('height facing velocity hitstop and known object conditions each constrain the tested option',function()
 for _,mutate in ipairs({function(s)s.players[2].y=.5 end,function(s)s.players[1].facing_right=false end,
  function(s)s.players[2].facing_right=true end,function(s)s.players[2].x=1.1 end,
  function(s)s.players[1].hitstop=1 end,function(s)s.objects.count=1 end})do
  local s=snapshot();local before=U.copy(s);before.frame=1;mutate(s)
  local f=assess(profile(),s,before);assert(not f.applicable)
 end
 local s=snapshot();s.players[2].facing_right=nil;eq(assess(profile(),s).status,'unknown')
end)
test('native resource conditions must be known and in the measured band',function()
 local p=profile();p.resources={drive_min=20000,drive_max=60000,stocks_min=1}
 local s=snapshot();s.players[1].stocks=1;eq(assess(p,s).applicable,true)
 s.players[1].drive=10000;eq(assess(p,s).status,'unavailable')
 s.players[1].drive=nil;eq(assess(p,s).status,'unknown')
 s.players[1].drive=60000;s.players[1].stocks=nil;eq(assess(p,s).status,'unknown')
end)
test('unknown or NaN native stun windows never fall through to applicable',function()
 local p=profile();p.opponent_phase='hitstun';p.window_kind='hitstun';p.opponent_ready_frame=nil
 local s=snapshot();local situation=F.situation(s,1,nil,other_row,snapshot(1));situation.opponent_phase='hitstun'
 for _,value in ipairs({false,0/0})do
  s.players[2].hitstun=value==false and nil or value
  local f=F.assess(s,1,'whiff',option,situation,loaded({p}):responses(s,1,{option}))
  eq(f.status,'unknown');eq(f.applicable,nil)
 end
end)
test('legacy maximum range can exclude reach but cannot establish a valid interval',function()
 local s=snapshot();local situation=F.situation(s,1,nil,other_row,snapshot(1))
 local r={verified=true,own=1.5,own_action_id=600,opponent_action_id=600}
 eq(F.assess(s,1,'whiff',option,situation,{},r).status,'unavailable')
 r.own=2.5;eq(F.assess(s,1,'whiff',option,situation,{},r).status,'unknown')
end)
test('overlapping valid response records are ambiguous rather than selected by file order',function()
 local a,b=profile(),profile();b.id='other'
 local s=snapshot();local f=F.assess(s,1,'whiff',option,F.situation(s,1,nil,other_row,snapshot(1)),loaded({a,b}):responses(s,1,{option}))
 eq(f.status,'unknown');eq(f.applicable,nil)
end)
test('response schema rejects source evidence invented units missing bounds and untested input plans',function()
 for _,mutate in ipairs({function(p)p.evidence.source='FAT'end,function(p)p.distance_unit='web_range'end,
  function(p)p.opponent_dx_min=nil end,function(p)p.startup_frames=nil end,function(p)p.opponent_facing=nil end,
  function(p)p.plan.source='notation_reference'end,function(p)p.window_kind='animation_total'end})do
  local p=profile();mutate(p);eq(Profiles.validate({schema=Profiles.schema,profiles={p}}),nil)
 end
end)
test('response lookup is bound by build side style option and opponent action',function()
 local p=loaded();local s=snapshot();eq(#p:responses(s,1,{option}).by_option.LP,1)
 s.players[2].action_id=601;eq(#p:responses(s,1,{option}).by_option.LP,0)
 s.build_label='another';eq(p:responses(s,1,{option}).by_option.LP,nil)
end)
local function curriculum()
 local lp={id='LP',name='LP',notation='5LP',notation_key='5LP',group='normal',ground_normal=true,startup=4,active=3,runtime_verified=false,executable=false}
 local hp={id='HP',name='HP',notation='5HP',notation_key='5HP',group='normal',ground_normal=true,startup=12,active=3,runtime_verified=false,executable=false}
 return{curriculum={schema='footwork-coach.curriculum.v1',runtime_verified=false,executable=false,order={'Ingrid','Ryu'},
  by_id={['32']='Ingrid',['1']='Ryu'},characters={Ingrid={character_id=32,name='Ingrid',moves={lp,hp},
   action_links={['600']={moves={'LP'},runtime_verified=false},['609']={moves={'HP'},runtime_verified=false}}},Ryu={character_id=1,name='Ryu',moves={U.copy(lp)},action_links={['600']={moves={'LP'},runtime_verified=false}}}}}}
end
local function live(rows)
 local a=Adviser.new({},curriculum(),{characters={}}):set_profiles(loaded(rows));local cue
 for frame=1,7 do local s=snapshot(frame);s.players[2].action_frame=frame;cue=a:update(s,1,{whiff=true},true)or cue end
 return a,cue
end
test('live candidates split by their own measured distance and require contact after the chosen action',function()
 local lp,hp=profile(),profile();lp.distance_max=1.5
 hp.id='heavy';hp.option_id='HP';hp.own_action_id=609;hp.startup_frames=12;hp.opponent_ready_frame=30
 hp.plan.steps[1].relative_mask=64
 local _,point=live({lp,hp});eq(point.options[1].id,'HP');eq(point.options[1].plan.source,'local_observed_recipe')
 eq(point.options[1].steps[2].contact,'hit');eq(point.options[2].id,'stop')
 eq(point.knowledge_options[1].id,'LP');eq(point.knowledge_options[1].plan,nil)
end)
test('a tested response never matches untested action aliases or claims a complete source chain',function()
 local a=Adviser.new({},curriculum(),{characters={}}):set_profiles(loaded())
 local s=snapshot();local o=U.copy(option);o.steps[1].actions['601']=true
 local p=a:make(s,1,'whiff','Test',{o},'Test',snapshot(1))
 eq(p.options[1].steps[1].actions['600'],true);eq(p.options[1].steps[1].actions['601'],nil)
 o.steps[2]={actions={['901']=true}};p=a:make(s,1,'whiff','Test',{o},'Test',snapshot(1))
 eq(#p.options[1].steps,2);eq(p.options[1].steps[2].contact,'hit')
 eq(#p.knowledge_options,1);eq(p.knowledge_options[1].steps[2].actions['901'],true)
 eq(p.knowledge_options[1].plan,nil);eq(p.knowledge_options[1].feasibility.status,'unknown')
end)
test('pause revalidation uses actual distance and preserves prior simulated-frame velocity only for an exact observation',function()
 local a,p=live({profile()});local paused=snapshot(7);paused.paused=true
 local refreshed=assert(a:revalidate(p,paused));eq(refreshed.id,p.id);eq(refreshed.options[1].id,'LP')
 eq(refreshed.situation.opponent_dx,0)
 paused.players[1].x=-2;refreshed=assert(a:revalidate(p,paused));eq(refreshed.options[1].id,'stop')
 eq(refreshed.knowledge_options[1].id,'LP');eq(refreshed.knowledge_options[1].plan,nil)
end)
test('a delayed pause reevaluates deadlines and discards expired phase action and segment occurrences',function()
 local a,p=live({profile()});local next=snapshot(8);next.players[2].action_frame=12
 a:update(next,1,{whiff=true},false);next.paused=true
 local q=assert(a:revalidate(p,next));eq(q.options[1].id,'stop');eq(q.knowledge_options[1].feasibility.summary,'窗口不足')
 for _,mutate in ipairs({function(s)s.players[2].state_name='STAND'end,function(s)s.players[2].action_id=609 end,
  function(s)s.segment_key='changed'end,function(s)s.players[2].action_frame=1 end,function(s)s.build_label='changed'end})do
  local s=U.copy(next);mutate(s);eq(a:revalidate(p,s),nil)
 end
 local gap=snapshot(20);gap.paused=true;eq(a:revalidate(p,gap),nil)
end)
test('knowledge-only choices cannot complete action matching or supply a demonstration recipe',function()
 local a=Adviser.new({},curriculum(),{characters={}});local s=snapshot(2)
 local point=a:make(s,1,'whiff','Test',a:normal_options(s.players[1]),'Test',snapshot(1))
 eq(#point.options,0);eq(#point.knowledge_options,2);eq(point.knowledge_options[1].plan,nil)
 local lesson=require('FootworkCoach/lesson').new();assert(lesson:configure('practice',{whiff=true}));assert(lesson:offer(point,s))
 lesson:pause_confirmed(0);assert(lesson:physical(16,false,true));assert(lesson:resumed())
 lesson:event({kind='action',action=600});lesson:event({kind='contact',contact='hit'})
 eq(#lesson.matches,0);assert(lesson:finish());eq(#lesson.result.complete,0)
end)
test('indexed profile queries do not scan thousands of unrelated option records',function()
 local function measure(extra)
  local rows={profile()}
  for i=1,extra do local p=profile();p.id='other'..i;p.option_id='unrelated'..i;rows[#rows+1]=p end
  local profiles=loaded(rows);local s=snapshot();local ticks=0
  if jit then jit.off();jit.flush()end
  debug.sethook(function()ticks=ticks+1 end,'',100)
  for i=1,30 do
   local response=profiles:responses(s,1,{option});eq(#response.by_option.LP,1)
   response.by_option.LP[1].distance_max=99
  end
  debug.sethook();if jit then jit.on()end
  eq(profiles:responses(s,1,{option}).by_option.LP[1].distance_max,2)
  return ticks
 end
 local small,large=measure(0),measure(4000)
 assert(large<=small*1.25+10,'response query scanned unrelated records: '..small..' / '..large)
end)
test('measured neutral cells trigger on entry once then rearm after leaving or a new opponent occurrence',function()
 local p=profile();p.topic='spacing';p.opponent_action_id=0;p.opponent_state='STAND';p.opponent_phase='neutral'
 p.opponent_frame_min=0;p.opponent_frame_max=99;p.window_kind='none';p.opponent_ready_frame=nil
 p.observed_hits={400,400};p.observed_frames={4,22}
 for _,frames in ipairs({{4},{4,4},{4,3},{3,22},{4,601}})do
  local invalid=U.copy(p);invalid.observed_frames=frames
  assert(not Profiles.validate{schema=Profiles.schema,profiles={invalid}})
 end
 local bad=U.copy(p);bad.observed_hits={-1}
 assert(not Profiles.validate{schema=Profiles.schema,profiles={bad}})
 local a=Adviser.new({},curriculum(),{characters={}}):set_profiles(loaded({p}))
 local function neutral(frame,x,action_frame)
  local s=snapshot(frame);s.players[1].x=x or-1;s.players[2].state_name='STAND';s.players[2].action_id=0
  s.players[2].action_frame=action_frame or 0;return s
 end
 eq(a:update(neutral(1),1,{spacing=true},true),nil)
 local first=assert(a:update(neutral(2),1,{spacing=true},true));eq(first.topic,'spacing');eq(first.options[1].feasibility.observed_hits[2],400);eq(first.options[1].feasibility.observed_frames[2],22)
 eq(first.options[1].id,'LP');eq(first.options[1].feasibility.status,'conditional');eq(first.options[1].feasibility.window_frames,nil)
 eq(a:update(neutral(3),1,{spacing=true},true),nil)
 eq(a:update(neutral(4,-2),1,{spacing=true},true),nil)
 eq(a:update(neutral(5,-1),1,{spacing=true},true),nil)
 local again=assert(a:update(neutral(6),1,{spacing=true},true));assert(again.id~=first.id)
 eq(a:update(neutral(7,nil,1),1,{spacing=true},true),nil)
 local occurrence=assert(a:update(neutral(8),1,{spacing=true},true));assert(occurrence.id~=again.id)
end)
test('measured opponent controls and screen direction stay bound',function()
 local p=profile();p.opponent_style='classic';p.own_facing_right=true
 local s=snapshot();assert(assess(p,s).applicable)
 s.players[2].style='modern';assert(not assess(p,s).applicable)
 s.players[2].style='classic'
 for _,v in ipairs(s.players)do v.x=-v.x;v.facing_right=not v.facing_right end
 assert(not assess(p,s,s).applicable)
 p.opponent_style='other';assert(not Profiles.validate{schema=Profiles.schema,profiles={p}})
end)
local function reach_fixture()
 local model={build='steam-build:123',action=612,mask=16,command='弱',samples=3,sweep={{5,{{0,1,0,1}}}},
  evidence_level='reference',runtime_verified=false,counter_verified=false}
 local pack={schema=Profiles.schema,profiles={},reach={model}}
 local p=Profiles.new(function()return pack end);assert(p:reload())
 local s=snapshot();s.build_label=model.build
 local a,b=s.players[1],s.players[2]
 a.style='modern';a.action_id=11;a.input_absolute=0;a.state_name='FOOTWORK'
 b.boxes={complete=true,errors=0,hurt={{left=-.05,right=.2,top=1,bottom=.5}}}
 return p,s,pack
end
test('current opponent hurt rectangles change conditional reach without adding a response',function()
 local p,s=reach_fixture()
 local function show()return p:projection(s,1,{dx=0})end
 assert(show().detail:find('弱 5F'))
 eq(show().intersections[1].action,612);eq(show().intersections[1].frame,5)
 local b=s.players[2].boxes
 b.hurt[1].left=.1;assert(show().detail:find('未相交'));eq(#show().intersections,0)
 b.hurt[1].left=-.1;b.hurt[1].bottom=2;b.hurt[1].top=3;assert(show().detail:find('未相交'))
 eq(#p:responses(s,1),0);b.errors=1;eq(show(),nil)
end)
test('disputed intersections stay in the audit but disappear from live timing for the measured pose',function()
 local p,s,pack=reach_fixture()
 pack.reach[1].uncertain={{1,600,1.9}}
 assert(p:reload())
 local q=p:projection(s,1,{dx=0})
 eq(#q.intersections,1);eq(#q.displayed,0);assert(q.detail:find('实测有偏差'))
 s.players[2].action_id=601
 eq(#p:projection(s,1,{dx=0}).displayed,1)
 pack.reach[1].uncertain={{1,600,-1}};assert(not Profiles.validate(pack))
end)
test('old packs retain raw 618 geometry but suppress disputed crouching Ken timing',function()
 local p,s,pack=reach_fixture()
 local m=pack.reach[1];m.build='steam-build:26450656';s.build_label=m.build
 m.action=618;m.command='强';m.mask=256;m.sweep[1][1]=15;m.uncertain={{10,4,2.15450012}}
 assert(p:reload())
 local b=s.players[2];b.character=10;b.action_id=4;b.state_name='SIT';b.x=1.1423005676
 local function show()return p:projection(s,1,{dx=0})end
 eq(show().intersections[1].frame,15);eq(#show().displayed,0);assert(show().detail:find('实测有偏差'))
 b.x=1.13;eq(#show().displayed,1)
 b.x=1.1423005676;b.character=1;eq(#show().displayed,1)
 b.character=10;b.action_id=5;eq(#show().displayed,1)
 b.action_id=4;b.style='modern';eq(#show().displayed,1)
 b.style='classic';m.build='steam-build:123';s.build_label=m.build;assert(p:reload())
 eq(#show().displayed,1)
 b.x=1.16;eq(#show().displayed,0)
end)
test('unconditional crouch exclusions keep the original intersection for audit',function()
 local traits=require('FootworkCoach/lesson_move_traits')
 assert(traits.analyze({notes={'Cannot hit crouching opponents'}}).misses_crouch)
 assert(not traits.analyze({notes={'Cannot hit crouching opponents at maximum distance'}}).misses_crouch)
 local p,s=reach_fixture();local rules={['612']=true}
 s.players[2].state_name='SIT'
 local q=p:projection(s,1,{dx=0},rules)
 eq(#q.intersections,1);eq(#q.displayed,0);assert(q.detail:find('蹲姿'))
 s.players[2].state_name='STAND';eq(#p:projection(s,1,{dx=0},rules).displayed,1)
end)
test('projection respects player slot and reflects asymmetric rectangles around world origin',function()
 local p,s=reach_fixture()
 local before=p:projection(s,1,{dx=0})
 local a,b=s.players[1],s.players[2]
 s.players={b,a}
 eq(p:projection(s,2,{dx=0}).detail,before.detail)
 a.x,b.x=-a.x,-b.x;a.facing_right,b.facing_right=false,true
 local h=b.boxes.hurt[1];h.left,h.right=-h.right,-h.left
 local q=p:projection(s,2,{dx=0})
 eq(q.detail,before.detail);eq(q.label,before.label);eq(h.left,-.2)
 s.players={a,b};eq(p:projection(s,1,{dx=0}).detail,q.detail)
 b.facing_right=false;eq(p:projection(s,1,{dx=0}),nil)
end)
test('only horizontal velocity changes sign across facing directions',function()
 local p,s=profile(),snapshot()
 p.own_facing_right=true;p.opponent_dx_min=-.2;p.opponent_dx_max=-.2
 p.opponent_dy_min=.1;p.opponent_dy_max=.1
 local me,other=s.players[1],s.players[2]
 s.players={other,me};me.x,other.x=1,-1;me.facing_right,other.facing_right=false,true
 local situation={own_dx=0,opponent_dx=.2,opponent_dy=.1,opponent_phase='recovery',own_can_act=true}
 assert(F.context(p,s,2,situation));eq(situation.opponent_dx,.2)
 situation.opponent_dx=-.2;eq(F.context(p,s,2,situation),false)
 situation.opponent_dx=.2;situation.opponent_dy=-.1;eq(F.context(p,s,2,situation),false)
end)
test('projection respects mode build motion object and side boundaries',function()
 local p,s=reach_fixture()
 eq(p:projection(s,1,{dx=.01}),nil);eq(p:projection(s,2,{dx=0}),nil)
 for _,change in ipairs({{paused=true},{objects={known=false}},{build_label='other'},{context={mode=2}}})do
  local v=U.copy(s);for k,x in pairs(change)do v[k]=x end;eq(p:projection(v,1,{dx=0}),nil)
 end
end)
test('invalid trajectories cannot add commands or claim verification',function()
 local _,_,pack=reach_fixture()
 for _,change in ipairs({{samples=2},{command='other'},{mask=128},{plan={}},{counter_verified=true},
  {runtime_verified=true},{sweep={{5,{{1,0,0,1}}}}},{sweep={{5,{{0,1,0,1}}},{5,{{0,1,0,1}}}}}})do
  local v=U.copy(pack);for k,x in pairs(change)do v.reach[1][k]=x end;assert(not Profiles.validate(v))
 end
 pack.reach[2]=pack.reach[1];assert(not Profiles.validate(pack))
end)
test('measured whiff effects require recovery and a measured window',function()
 local p=profile();p.observed_frames={4,14};p.observed_hits={480,480}
 p.observed_active={1,2,5};p.opponent_frame_max=7;p.opponent_style='classic'
 local s=snapshot();local other=s.players[2];other.boxes={complete=true,errors=0,strike={}}
 local db=loaded({p});local a=Adviser.new({},{}):set_profiles(db)
 local function run(skip)
  a:reset()
  for frame=0,7 do
   other.action_frame=frame;s.frame=frame+1
   other.boxes.strike=(frame==1 or frame==2 or frame==5)and{{}}or{}
   if frame~=skip then a:update(s,1,{whiff=true},false)end
  end
  local sit=a:situation(s,1,a.previous)
  return F.assess(s,1,'whiff',option,sit,db:responses(s,1,{option}))
 end
 local f=run();eq(f.observed_hits[2],480);eq(f.observed_frames[1],4);eq(f.counter_verified,false)
 eq(run(3).runtime_verified,false)
 p.observed_active={1,5,5};assert(not Profiles.validate({schema=Profiles.schema,profiles={p}}));p.observed_active={1,2,5}
 p.opponent_phase='active';assert(not Profiles.validate({schema=Profiles.schema,profiles={p}}))
 p.opponent_phase='recovery';p.window_kind='none';p.opponent_ready_frame=nil
 assert(not Profiles.validate({schema=Profiles.schema,profiles={p}}))
end)
print('lesson feasibility: '..n..' passed')
