package.path='./reframework/autorun/?.lua;'..package.path
local O=require('FootworkCoach/universal')
local Contact=require('FootworkCoach/contact')
local S=require('FootworkCoach/session')
local U=require('FootworkCoach/util')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function sample(frame,side)
 local function p(ch,x)return{character=ch,style='modern',x=x,y=0,hp=10000,action_id=5000,hitstun=0,blockstun=0,hitstop=0,input_absolute=0}end
 return{frame=frame,source_frame=frame,segment_key='a',paused=false,players={p(34,-1),p(900,1)},
  context={mode=2,network_checked=true,network_battle=false,training_verified=true}}
end
test('chip and recoverable damage during guard never count as a landed strike',function()
 local a=sample(1).players[1];local b=U.copy(a);b.hp=9900;b.blockstun=12;eq(Contact.classify(b,a),'block')
 b.blockstun=10;a.blockstun=11;eq(Contact.classify(b,a),'block')
end)
test('health-only loss and simultaneous stun evidence remain ambiguous',function()
 local a=sample(1).players[1];local b=U.copy(a);b.hp=9900;eq(Contact.classify(b,a),'damage_unknown')
 b.hitstun=10;b.blockstun=10;eq(Contact.classify(b,a),'damage_unknown')
end)
test('both hit and block are preserved across a multi-step attempt',function()
 eq(Contact.merge('hit','block'),'hit_and_block');eq(Contact.merge('damage_unknown','block'),'block');eq(Contact.merge('hit','damage_unknown'),'hit')
end)
test('unknown characters and unknown actions still produce displacement observations',function()
 local o=O.new({side=1,build_label='unverified'});o:update(sample(1));local s=sample(2);s.players[1].x=-0.9;o:update(s)
 eq(o.stats.frames,1);assert(math.abs(o.stats.toward-.1)<.00001);eq(#o.records,0)
end)
test('1P and 2P use symmetric opponent-relative displacement',function()
 for side=1,2 do local o=O.new({side=side});o:update(sample(1));local s=sample(2);s.players[side].x=s.players[side].x+(side==1 and .1 or-.1);o:update(s);assert(math.abs(o.stats.toward-.1)<.00001)end
end)
test('hit pushback, air movement and crossing do not count as grounded space concession',function()
 for _,kind in ipairs({'hit','air','cross'})do local o=O.new({side=1});o:update(sample(1));local s=sample(2);s.players[1].x=-1.1
  if kind=='hit'then s.players[1].hitstun=10 elseif kind=='air'then s.players[1].y=1 else s.players[2].x=-2 end
  o:update(s);eq(o.stats.away,0)
 end
end)
test('duplicates, paused samples and frame gaps cannot extend a post-guard measurement',function()
 local o=O.new({side=1});o:update(sample(1));local s=sample(2);s.players[1].blockstun=10;o:update(s);o:update(s);eq(o.stats.guard_contacts,1)
 s=sample(4);o:update(s);eq(o.guard,nil);eq(#o.records,0)
 s=sample(5);s.paused=true;o:update(s);eq(o.previous,nil)
end)
test('post-guard reports observed input and action intervals without requiring idle mappings',function()
 local o=O.new({side=1});o:update(sample(1));local s=sample(2);s.players[1].blockstun=10;o:update(s)
 o:update(sample(3));s=sample(4);s.players[1].input_absolute=16;s.players[1].action_id=9000;o:update(s)
 eq(#o.records,1);eq(o.records[1].kind,'post_guard');eq(o.records[1].details.release_to_input_change,1);eq(o.records[1].pure_reaction_time,false)
end)
test('versus and unknown network states clear pending telemetry',function()
 local o=O.new({side=1});o:update(sample(1));local s=sample(2);s.context.network_checked=false;o:update(s);eq(o.previous,nil)
 s=sample(3);s.context.mode=14;o:update(s);eq(o.previous,nil)
end)
test('practice result distinguishes blocked chip from hit and poison-only health loss',function()
 for _,kind in ipairs({'block','hit','unknown'})do
  local x=S.new();local s=sample(1);s.round=1;s.battle_instance=1;s.paused=true
  x:prepare('human',s,1);assert(x:confirm_control(1,s));assert(x:start(s))
  s=U.copy(s);s.frame=2;s.source_frame=2;s.paused=false;s.players[2].hp=9900
  if kind=='block'then s.players[2].blockstun=10 elseif kind=='hit'then s.players[2].hitstun=10 end
  x:sample(s);x:finish('test');eq(x.result.contact,kind=='unknown'and'damage_unknown'or kind)
 end
end)
test('review history stays bounded across many observations',function()
 local o=O.new({side=1});for i=1,150 do o:record('post_guard',sample(i),{})end;eq(#o.records,128);eq(o.records[1].id,23)
end)
print('universal: '..passed..' passed')
