package.path='./reframework/autorun/?.lua;'..package.path
local Knowledge=require('FootworkCoach/knowledge')
local passed=0
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function pack()
 return{schema='footwork-coach.knowledge.v1',runtime_verified=false,coverage={moves=1,commands=1,routes=2},
  commands={characters={['32']={name='Ingrid'}}},routes={
   {id='a',character='Ingrid',input='2LP',notes='light confirm',category='Meterless',status='source_candidate',source_revision='abc',executable=false,runtime_verified=false},
   {id='b',character='Ingrid',input='5HP',notes='whiff punish at range',category='Punish',status='source_candidate',source_revision='abc',executable=false,runtime_verified=false}}}
end
test('local pack loads and unknown characters have no fabricated routes',function()
 local k=Knowledge.new(function()return pack()end);assert(k:ensure());assert(#k:candidates(32,'punish')==2);assert(#k:candidates(1000,'punish')==0)
end)
test('topic keywords prioritize references without making inputs executable',function()
 local k=Knowledge.new(function()return pack()end);local r=k:route(32,'whiff_punish');assert(r.input=='5HP');assert(r.executable==false)
end)
test('failed refresh preserves the loaded pack and selected route',function()
 local bad=false;local k=Knowledge.new(function()if bad then error('incomplete')end;return pack()end)
 k:ensure();local old=k.pack;k.index=2;bad=true;assert(k:reload()==false);assert(k.pack==old);assert(k.index==2)
end)
test('source data cannot grant runtime verification or execution',function()
 local p=pack();p.routes[1].executable=true;local k=Knowledge.new(function()return p end);assert(k:reload()==false);assert(k.pack==nil)
end)
test('route navigation is bounded and includes original conditions and source',function()
 local k=Knowledge.new(function()return pack()end);k:select(999,32,'confirm');local _,n,i=k:route(32,'confirm');assert(n==2 and i==2)
 assert(k:details(32,'confirm'):find('abc',1,true));k:select(-999,32,'confirm');assert(k.index==1)
end)
test('background success loads a new generation and network failure keeps it',function()
 local phase='success';local k=Knowledge.new(function(path)
  if path:find('update_status',1,true)then return{schema='footwork-coach.update.v1',phase=phase,generation=string.rep('a',64)}end
  return pack()
 end)
 assert(k:poll(10));local old=k.pack;assert(not k:poll(11));phase='error';assert(not k:poll(16));assert(k.pack==old)
 assert(k:update_text():find('失败',1,true))
end)
test('initialized offline update state reports cached knowledge without a false failure',function()
 local k=Knowledge.new(function(path)
  if path:find('update_status',1,true)then return{schema='footwork-coach.update.v1',phase='idle',cached_data_available=true}end
  return pack()
 end)
 assert(k:ensure());assert(not k:poll(10));assert(k:update_text():find('内置离线',1,true))
 assert(not k:update_text():find('失败',1,true))
end)
print('knowledge: '..passed..' passed')
