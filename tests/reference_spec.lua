package.path='./reframework/autorun/?.lua;'..package.path
local Ref=require('FootworkCoach/reference')
local U=require('FootworkCoach/util')
local Catalog=require('FootworkCoach/catalog')
local passed=0
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function test(n,f)local ok,e=pcall(f);assert(ok,n..': '..tostring(e));passed=passed+1;print('ok '..passed..' - '..n)end
local function row(id,startup,style,group)
 return{id=id,name=id,group=group or'normal',notation='5LP',startup=startup,on_block=-4,
  raw_startup=startup,raw_on_block=-4,ground_normal=true,modern_status=style or'listed',modern_routes={'弱'},runtime_verified=false,executable=false}
end
local function data()
 return{schema='footwork-coach.curriculum.v1',runtime_verified=false,executable=false,order={'a','b','missing'},by_id={['1']='a',['2']='b'},characters={
  a={name='A',character_id='1',moves={row('jab',4),row('slow',8),row('missing',3,'unknown'),row('conflict',3,'conflict'),row('install',2,'listed','Install')},action_links={['600']={moves={'jab'},runtime_verified=false}}},
  b={name='B',character_id='2',moves={row('base',5),row('install',3,'listed','Install')},action_links={['600']={moves={'base','install'},runtime_verified=false}}},
  missing={name='Missing',moves={row('only',5)},action_links={}}}}
end
test('known IDs and explicitly selected missing-catalog characters both resolve',function()
 local r=assert(Ref.new(data()));eq(r:character(1).name,'A');eq(r:character('missing').name,'Missing');eq(r:character(34),nil)
end)
test('action links remain unverified and ambiguous variants are not auto-selected',function()
 local r=assert(Ref.new(data()));local rows,why=r:recognize(2,600,'modern');eq(#rows,2);eq(why,'ambiguous_variants');eq(rows[1].runtime_verified,false)
end)
test('unknown controls and action IDs do not fall back to another route',function()
 local r=assert(Ref.new(data()));eq(#r:recognize(1,600,'dynamic'),0);eq(#r:recognize(1,601,'classic'),0)
end)
test('exact startup equal to base disadvantage is only a conditional candidate',function()
 local r=assert(Ref.new(data()));local v=r:responses(1,{on_block=-4},'classic');eq(v.window,4);eq(#v.rows,3);eq(v.executable,false);eq(v.runtime_verified,false);assert(#v.conditions>=6)
end)
test('Modern shortcut candidates omit missing and conflicting routes and installs',function()
 local r=assert(Ref.new(data()));local v=r:responses(1,{on_block=-4},'modern');eq(#v.rows,1);eq(v.rows[1].id,'jab')
end)
test('conditional or nonnegative block data does not invent a punish window',function()
 local r=assert(Ref.new(data()));for _,v in ipairs({{}, {on_block=0},{on_block=2},{on_block='-4(-8)'},{on_block=-3.5}})do eq(#r:responses(1,v,'classic').rows,0)end
end)
test('source data cannot mark a move executable or runtime verified',function()
 for _,key in ipairs({'executable','runtime_verified'})do local d=data();d.characters.a.moves[1][key]=true;eq(Ref.new(d),nil)end
end)
test('cross-character dangling links and ID mismatches reject a replacement pack',function()
 local d=data();d.characters.a.action_links['600'].moves={'base'};eq(Ref.new(d),nil)
 d=data();d.by_id['1']='b';eq(Ref.new(d),nil)
end)
test('source motion routes work on Modern without falling back to Classic',function()
 local d={characters={['1']={name='A',actions={['1']={classic='LP',motion='弱',support='classic_modern'},['2']={classic='LK',support='classic_only'}}}}}
 eq(Catalog.lookup(d,1,1,'modern').command,'弱');assert(Catalog.lookup(d,1,2,'modern').command~='LK');eq(Catalog.lookup(d,1,1,'unknown'),nil)
end)
test('allocation-free unique lookup preserves ambiguity and unknown controls',function()
 local r=assert(Ref.new(data()));local row=r:unique(1,600,'classic')
 eq(row.id,'jab');eq(r:unique(1,600,'modern'),row)
 eq(r:unique(2,600,'classic'),nil);eq(r:unique(1,600,'unknown'),nil);eq(r:unique(1,999,'classic'),nil)
 local rows=r:recognize(1,600,'classic');rows[1]=nil;eq(r:unique(1,600,'classic'),row)
end)
print('reference: '..passed..' passed')
