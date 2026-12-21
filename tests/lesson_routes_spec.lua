package.path='./reframework/autorun/?.lua;'..package.path
local Routes=require('FootworkCoach/lesson_routes')
local U=require('FootworkCoach/util')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function route(id,input)
 return{id=id,character='Ingrid',input=input,category='Meterless (0 Crests)',notes='Standing only',
  source_revision='fixed-source-revision',status='source_candidate',runtime_verified=false,executable=false}
end
local function pack()
 return{runtime_verified=false,commands={characters={['32']={name='Ingrid',actions={
  ['600']={classic='LP',modern='AUTO + 弱'},['622']={classic='2+LP',motion='2 + 弱'},
  ['623']={classic='2+LP',support='classic_only'},['635']={classic='2+LK',motion='2 + 弱'},
  ['627']={classic='2+MP',modern='AUTO + 中'},['612']={classic='LK',motion='弱'},
  ['945']={classic='236+MK',motion='236 + 中'},['904']={classic='236+LP',modern='SP'},
  ['670']={classic='4+MK',motion='4 + 中'},['671']={classic='>HP',modern='> 中'},
  ['609']={classic='HP'},['855']={classic='DI',motion='DI'},['17']={classic='66',motion='66'},
  ['739']={classic='DRC'},['740']={classic='RAW DR'},['975']={classic='214+LP'},
 }} }},routes={route('one','cr. lp, cr. lk, cr. lp xx qcf+mk'),route('two','cr. mp, st. lk xx qcf+mk'),
  route('three','b+mk xx hp'),route('four','cr. lp xx qcf+lp'),route('stocks','cr. lp xx qcb+lp (2)')}}
end
test('parser translates explicit ground directions and exact special strength',function()
 local p=assert(Routes.parse('cr. mp, st. lk xx qcf+mk'));eq(p[1].notation,'2MP');eq(p[2].notation,'5LK')
 eq(p[3].notation,'236MK');eq(p[3].separator,'xx')
 p=assert(Routes.parse('f+hp xx qcbx2+hp'));eq(p[1].notation,'6HP');eq(p[2].notation,'214214HP')
end)
test('parser retains charge alternates annotations and unspecified rush as unsupported',function()
 for _,v in ipairs({'cr. lp xx qcb+lp (2)','st. lp (pc), cr. mp','cr. lp xx dr xx st. lk',
  '[4]6LP, cr. lp','cr. lp xx qcf+lp / qcf+hp','cr. lp > cr. mp','cr. lp'})do eq(Routes.parse(v),nil)end
end)
test('actual starter selects all remaining routes without repeating first action',function()
 local r=Routes.new(pack());local options=r:options(32,'classic',622);eq(#options,2)
 eq(#options[1].steps,1);eq(options[1].steps[1].actions['904'],true)
 eq(#options[2].steps,3);eq(options[2].steps[1].actions['635'],true)
 assert(options[2].command:find('236MK',1,true));eq(options[2].starter_action,622)
end)
test('same-notation engine variants remain an action set with conditional evidence',function()
 local r=Routes.new(pack());local o=r:options(32,'classic',635);eq(#o,0)
 o=r:options(32,'classic',623);eq(#o,2);local full=o[2];eq(full.steps[2].actions['622'],true);eq(full.steps[2].actions['623'],true)
 eq(full.certainty,'conditional_reference');eq(full.runtime_verified,false);eq(full.executable,false);eq(full.timing_known,false)
 eq(full.plan,nil);eq(full.followup,nil);assert(full.condition:find('Standing only',1,true))
end)
test('target-combo shorthand never matches a fabricated standing heavy punch',function()
 local r=Routes.new(pack());eq(#r:options(32,'classic',670),0);assert(r.rejected>=2)
end)
test('modern only uses listed compatible display routes and filters classic-only IDs',function()
 local r=Routes.new(pack());local o=r:options(32,'modern',622);eq(#o,2)
 eq(o[2].steps[2].actions['623'],nil);eq(o[2].steps[2].actions['622'],true)
 assert(o[2].command:find('236 + 中',1,true));eq(#r:options(32,'modern',623),0)
 eq(#r:options(32,'unknown',622),0)
end)
test('unsupported remaining modern input removes full route rather than truncating it',function()
 local p=pack();p.commands.characters['32'].actions['945'].motion=nil
 local r=Routes.new(p);eq(#r:options(32,'modern',627),0);eq(#r:options(32,'classic',627),1)
end)
test('unknown character starter or malformed source cannot create a route',function()
 local r=Routes.new(pack());eq(#r:options(1,'classic',622),0);eq(#r:options(32,'classic',999),0)
 local p=pack();p.routes[1].runtime_verified=true;r=Routes.new(p);eq(#r:options(32,'classic',622),1)
 p=pack();p.routes[1].executable=true;r=Routes.new(p);eq(#r:options(32,'classic',622),1)
end)
test('query outputs and input source pack are independent immutable copies',function()
 local p=pack();local r=Routes.new(p);p.routes[1].notes='changed'
 local first=r:options(32,'classic',622);assert(first[2].condition:find('Standing only',1,true))
 first[2].steps[1].actions['635']=nil;eq(r:options(32,'classic',622)[2].steps[1].actions['635'],true)
end)
test('route option limit retains complete short paths and remains deterministic',function()
 local p=pack();p.routes={};for i=1,50 do p.routes[i]=route('route'..i,'cr. lp xx qcf+lp')end
 local r=Routes.new(p);local o=r:options(32,'classic',622);eq(#o,32)
 eq(o[1].id,r:options(32,'classic',622)[1].id);for _,v in ipairs(o)do eq(#v.steps,1)end
end)
test('network unknown or versus context cannot offer even a source confirm',function()
 local r=Routes.new(pack());local s={context={mode=2,network_checked=true,network_battle=false,training_verified=true},
  players={{character=32,style='classic',action_id=622}}}
 eq(#r:confirm(s,1),2);s.context.network_battle=true;eq(#r:confirm(s,1),0)
 s.context={mode=1,network_checked=true,network_battle=false};eq(#r:confirm(s,1),0)
end)
test('ambiguous character identity cannot pick a catalogue by iteration order',function()
 local p=pack();p.commands.characters['33']=U.copy(p.commands.characters['32']);p.commands.characters['34']=U.copy(p.commands.characters['32'])
 local r=Routes.new(p);eq(#r:options(32,'classic',622),0);eq(#r:options(33,'classic',622),0)
end)
test('starter query work does not scale with unrelated source routes',function()
 local function measure(extra)
  local p=pack()
  for i=1,extra do p.routes[#p.routes+1]=route('unrelated'..i,'cr. mp, st. lk xx qcf+mk')end
  local r=Routes.new(p);eq(#r:options(32,'classic',622),2)
  local ticks=0;if jit then jit.off();jit.flush()end
  debug.sethook(function()ticks=ticks+1 end,'',100)
  for i=1,30 do r:options(32,'classic',622)end
  debug.sethook();if jit then jit.on()end;return ticks
 end
 local small,large=measure(0),measure(1500)
 assert(large<=small*1.25+10,'starter query rescanned unrelated routes: '..small..' / '..large)
end)
print('lesson routes: '..passed..' passed')
