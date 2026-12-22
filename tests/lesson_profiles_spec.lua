package.path='./reframework/autorun/?.lua;'..package.path
local Profiles=require('FootworkCoach/lesson_profiles')
local U=require('FootworkCoach/util')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function verified()
 return{level='game_verified',id='observation:7',recorded_at='2026-12-21T10:00:00Z',samples=3,
  source='local_game_test',passed=true,test_id='range-bracket-7'}
end
local function binding(kind,id)
 return{kind=kind,id=id or kind,build='test-build',own_character=32,opponent_character=1,
  style='classic',evidence=verified()}
end
local function range()
 local p=binding('range');p.own=2.4;p.own_action_id=600;p.opponent_action_id=609
 p.boundary_method='bracketed_contact_test';p.tested_miss_distance=2.41;return p
end
local function drive()
 local p=binding('drive_max');p.value=60000;p.unit='native_focus';p.full_meter_confirmed=true;return p
end
local function mechanic()
 local p=binding('mechanic');p.tag='raw_drive_rush';p.actor='opponent';p.actions={['740']=true};return p
end
local function lesson()
 local p=binding('lesson');p.topic='confirm';p.title='Light confirm';p.trigger_action_id=600
 p.options={{id='finish',title='Finish',command='2LP > 236MK',steps={{actions={['622']=true}},{actions={['945']=true}}}}};return p
end
local function pack(rows)return{schema=Profiles.schema,profiles=rows or{range(),drive(),mechanic(),lesson()}}end
local function snap()
 return{build_label='test-build',context={mode=2,network_checked=true,network_battle=false,training_verified=true},
  players={{character=32,style='classic',action_id=600},{character=1,style='classic',action_id=609}}}
end
local function load(data,config)local p=Profiles.new(function()return data end,config);assert(p:reload());return p end
test('matching machine evidence resolves usable typed profiles',function()
 local p=load(pack());local s=snap();eq(p:range(s,1).own,2.4);eq(p:drive_max(s,1),60000)
 eq(p:mechanic(s,1,'raw_drive_rush').actions['740'],true);eq(p:lesson(s,1,'confirm').trigger_action_id,600)
end)
test('every binding is exact and unverified build cannot resolve',function()
 local p=load(pack())
 for _,args in ipairs({{'other-build',32,1,'classic'},{'unverified',32,1,'classic'},
  {'test-build',1,32,'classic'},{'test-build',32,2,'classic'},{'test-build',32,1,'modern'},
  {'test-build',32,1,'unknown'}})do local r=p:resolve(unpack(args));eq(#r.ranges,0);eq(r.drive_max,nil)end
end)
test('context build can fall back to runtime configuration',function()
 local p=load(pack(),{build_label='test-build'});local s=snap();s.build_label=nil;eq(p:range(s,1).own,2.4)
 s.build_label='different';eq(p:range(s,1),nil)
end)
test('online unknown and versus contexts never expose local lessons',function()
 local p=load(pack());local s=snap()
 for _,c in ipairs({{mode=2,network_checked=true,network_battle=true,training_verified=true},
  {mode=2,training_verified=true},{mode=1,network_checked=true,network_battle=false}})do
  s.context=c;eq(p:range(s,1),nil);eq(p:drive_max(s,1),nil);eq(p:lesson(s,1,'confirm'),nil)
 end
end)
test('observed contact does not become maximum range or a verified lesson',function()
 local r=range();r.evidence={level='observed',source='local_game_observation',id='sample:1',recorded_at='now',samples=1}
 r.boundary_method=nil;r.tested_miss_distance=nil
 local p=load(pack({r}));eq(p:range(snap(),1),nil);eq(#p:resolve('test-build',32,1,'classic').ranges,0)
end)
test('observed mechanics remain visibly observed rather than verified',function()
 local m=mechanic();m.evidence={level='observed',source='local_game_observation',id='sample:2',recorded_at='now',samples=2}
 local p=load(pack({m}));local v=p:mechanic(snap(),1,'raw_drive_rush');eq(v.verified,false);eq(v.evidence_level,'observed')
end)
test('source references cannot masquerade as machine test evidence',function()
 local d=pack();d.profiles[1].evidence.source='FAT';eq(Profiles.validate(d),nil)
 d=pack();d.profiles[1].evidence.level='reference';eq(Profiles.validate(d),nil)
 d=pack();d.profiles[1].evidence.passed=false;eq(Profiles.validate(d),nil)
end)
test('malformed execution steps reject the update while preserving the loaded profiles',function()
 local data=pack();local p=Profiles.new(function()return data end);assert(p:reload())
 local bad=lesson();bad.options[1].plan={source='local_observed_recipe',build=bad.build,style=bad.style,
  character=bad.own_character,runtime_verified=true,steps={42}}
 data=pack({bad});local ok,why=p:reload();eq(ok,false);eq(why,'invalid_lesson_option')
 eq(p:range(snap(),1).own,2.4)
end)
test('range test requires a finite bracket and explicit own action',function()
 for _,change in ipairs({{own=0},{tested_miss_distance=2.3},{tested_miss_distance=0/0},
  {boundary_method='largest_seen_contact'},{own_action_id=-1}})do
  local r=range();for k,v in pairs(change)do r[k]=v end;eq(Profiles.validate(pack({r})),nil)
 end
end)
test('drive units require confirmed native maximum and reject conflict',function()
 local d=drive();d.unit='web_gauge_bars';eq(Profiles.validate(pack({d})),nil)
 d=drive();d.full_meter_confirmed=false;eq(Profiles.validate(pack({d})),nil)
 local a,b=drive(),drive();b.id='second';b.value=50000;local p=load(pack({a,b}));eq(p:drive_max(snap(),1),nil)
end)
test('duplicate matching profiles never resolve by file order',function()
 local a,b=range(),range();b.id='second';b.own=2.3
 local p=load(pack({a,b}));local r,why=p:range(snap(),1);eq(r,nil);eq(why,'ambiguous_profile')
end)
test('failed transactional refresh retains the last valid immutable pack',function()
 local d=pack();local p=Profiles.new(function()return d end,{build_label='test-build'});assert(p:reload())
 d.profiles[1].own=99;eq(p:range(snap(),1).own,2.4)
 local before=p.pack;d={schema='bad'};eq(p:reload(),false);eq(p.pack,before);eq(p:drive_max(snap(),1),60000)
end)
test('missing first-run profile file is a normal empty state',function()
 local p=Profiles.new(function()return nil end);eq(p:reload(),false);eq(#p:resolve('test-build',32,1,'classic').ranges,0)
end)
test('invalid sparse or excessive packs and duplicate identifiers are rejected',function()
 local d=pack({range()});d.profiles[3]=drive();eq(Profiles.validate(d),nil)
 d=pack({range(),range()});eq(Profiles.validate(d),nil)
 d=pack({});for i=1,4097 do local m=mechanic();m.id='m'..i;d.profiles[i]=m end;eq(Profiles.validate(d),nil)
end)
test('lesson steps reject malformed action and fabricated follow-up bounds',function()
 local l=lesson();l.options[1].steps[1].actions={['622']=1};eq(Profiles.validate(pack({l})),nil)
 l=lesson();l.followup={verified=true,latest=601,starters={['600']=true},targets={['622']=true}};eq(Profiles.validate(pack({l})),nil)
 l.followup.latest=12;assert(Profiles.validate(pack({l})))
end)
test('local recipe must bind character style build and evidence level',function()
 local l=lesson();l.options[1].plan={steps={{relative_mask=18,frames=2}},source='local_observed_recipe',
  build='test-build',style='classic',character=32,runtime_verified=true}
 assert(Profiles.validate(pack({l})))
 for _,change in ipairs({{build='other'},{style='modern'},{character=1},{runtime_verified=false},{source='notation_reference'}})do
  local copy=U.copy(l);for k,v in pairs(change)do copy.options[1].plan[k]=v end;eq(Profiles.validate(pack({copy})),nil)
 end
end)
test('corner evidence is stage-bound and cannot supply invented boundaries',function()
 local c=binding('corner');c.stage='stage-a';c.left=-20;c.right=20;c.threshold=3
 local p=load(pack({c}));local s=snap();s.stage='stage-a';eq(p:corner(s,1).threshold,3)
 s.stage='stage-b';eq(p:corner(s,1),nil);c.right=-21;eq(Profiles.validate(pack({c})),nil)
end)
test('unknown nested fields and mixed step kinds are rejected before copying',function()
 local d=pack();d.profiles[1].extra={unbounded='not part of the schema'};eq(Profiles.validate(d),nil)
 d=pack();d.profiles[4].options[1].steps[1].movement='stop';eq(Profiles.validate(d),nil)
 d=pack();d.profiles[4].options[1].steps[1].extra={};eq(Profiles.validate(d),nil)
end)
test('invalid control-side queries cannot raise or select a lesson',function()
 local p=load(pack());local s=snap();eq(p:range(s,nil),nil);eq(p:range(s,3),nil)
 eq(p:lesson(s,nil,'confirm'),nil);eq(p:mechanic(s,3,'raw_drive_rush'),nil)
end)
test('cancel requires a full trace, distinct evidence and matching damage',function()
 local d=pack()
 local e={build='steam-build:1',frame=29,sources={('a'):rep(64),('b'):rep(64),('c'):rep(64)},trace={},damage={400}}
 for i=1,24 do
  local stop=i==24 and 8 or 0
  e.trace[i]={i==1 and 11 or 618,i-1,stop,60000,10000,i==24 and 265 or 4,0,stop,stop,
    i==24 and 9600 or 10000,60000,1.9,2}
 end
 d.cancels={e}
 assert(Profiles.validate(d))
 e.damage[1]=800;eq(Profiles.validate(d),nil);e.damage[1]=400
 e.sources[3]=e.sources[1];eq(Profiles.validate(d),nil);e.sources[3]=('c'):rep(64)
 e.trace[24][9]=0;eq(Profiles.validate(d),nil);e.trace[24][9]=8
 table.remove(e.trace,2);eq(Profiles.validate(d),nil)
end)
print('lesson profiles: '..passed..' passed')
