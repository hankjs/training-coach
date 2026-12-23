package.path='./reframework/autorun/?.lua;'..package.path
local E=require('FootworkCoach/move_geometry_export')
local function object(t)
    function t:get_address() return self.addr or 11 end
    return t
end
local function list(values)
    local l={call=function()return #values end}
    for i,v in ipairs(values)do l[i-1]=v end
    return l
end
local function dict(values)
    local d=object(list(values))
    d._entries=list(values)
    d._count=#values
    function d._entries:get_size()return 50 end
    for _,e in ipairs(values)do d[e.key]=e.value end
    return d
end
local function entry(k,v)return {key=k,value=v,hashCode=1} end
local key={BodyList={get_size=function()return 1 end,[0]=-1},RootOffset={X=0,Y=0},
    get_type_definition=function()return {get_name=function()return 'DamageCollisionKey'end}end,
    call=function(_,name)return name=='get_StartFrame()' and 0 or 5 end}
local function act(i)
    return entry(i,{ActionID=i,Keys=list({list({key})}),ActionFrame={MainFrame=5}})
end
local function setup()
    local actions=dict({act(600),act(601)})
    local rects=object({get_size=function()return 1 end,[0]=dict({entry(2,{OffsetX=1,OffsetY=2,SizeX=3,SizeY=4})})})
    local d=object({FAB=object({StyleDict=dict({entry(0,{ActionList=actions})})}),Rect={RectList=rects}})
    local s={context={network_checked=true,network_battle=false,training_verified=true,mode=2},
        battle_instance=1,build_label='steam-build:123',players={{character=32,style='modern'},{character=10,style='classic'}}}
    local battle={Resource={Data={[0]=d}},Player={mcPlayer={[0]=object({}),object({})},
        mPlayerType={[0]={mValue=32},{mValue=10}}}}
    local sdk={find_type_definition=function()
        s.read=true
        return {get_field=function(_,name)return {get_data=function()return battle[name]end}end}
    end}
    local adapter={input_snapshot=function()return s end,control_style=function(_,i)return s.players[i+1].style end}
    return E.new{sdk=sdk,adapter=adapter,build_label=s.build_label,character_id=32,control_style='modern',side=1},s,d,actions,battle.Resource.Data
end
local function test(name,fn)fn(setup());print('ok - '..name)end
test('batches respect logical counts and signed lists',function(j)
    assert(not j:step(1) and #j:report().actions==1)
    assert(j:step(1))
    local k=j:report().actions[1].keys[1]
    assert(k.fields_raw.BodyList[1]==-1 and k.end_frame==5 and not j:report().counter_verified)
end)
test('unknown network before SDK read',function(j,s)
    s.context.network_checked=nil;assert(not j:step() and not s.read and j:report().errors[1])
end)
test('resource replacement',function(j,s,d)
    j:step(1);d.FAB.addr=22;assert(not j:step() and #j:report().actions==1)
end)
test('opponent switch',function(j,s)
    j:step(1);s.players[2].style='modern';assert(not j:step())
end)
test('build mismatch',function(j,s)s.build_label='unverified';assert(not j:step() and not s.read)end)
test('dictionary count mismatch',function(j,s,d,a)a._count=1;assert(not j:step())end)
test('missing field',function(j,s,d)d.Rect.RectList[0][2].SizeX=nil;assert(not j:step())end)
test('item budget',function(j)j.remaining=1;assert(not j:step())end)
test('online transition before write',function(j,s)
    assert(j:step());s.context.network_battle=true
    local path,e=E.write(j);assert(not path and e:match('training required'))
end)
test('byte budget',function(j)
    assert(j:step());json={dump_string=function()return string.rep('x',33554433) end}
    local path,e=E.write(j);assert(not path and e:match('byte budget'))
end)
test('Windows path collision and single write',function(j)
    assert(j:step())
    local path
    json={dump_string=function()return '{}'end,dump_file=function(p)path=p end,load_file=function()return j:report()end}
    fs={glob=function()return {}end}
    assert(E.write(j) and not E.write(j))
    j.written=false
    fs.glob=function()return {(path:gsub('/','\\'))}end
    local p,e=E.write(j);assert(not p and e:match('file exists'))
end)
test('multiple non-contiguous styles and unsigned native lists',function(j,s,d)
    local second=dict({act(1500)})
    d.FAB.StyleDict=dict({entry(7,{ActionList=second}),entry(0,d.FAB.StyleDict[0])})
    j.options.style_index=2
    local saved=key.BodyList[0]
    key.BodyList[0]={get_type_definition=function()return{get_name=function()return 'UInt32'end}end,
        call=function()return '4294967295'end}
    assert(j:step())
    local r=j:report()
    assert(r.fab_style_id==7 and r.style_ids[1]==0 and r.actions[1].action_id==1500)
    assert(r.actions[1].keys[1].fields_raw.BodyList[1]==4294967295)
    key.BodyList[0]=saved
end)

test('common records require a distinct seventh resource',function(j,s,d,actions,data)
    j.options.common=true
    data.get_size=function()return 7 end
    data[1]=object({addr=12})
    data[6]=object({addr=13,FAB=d.FAB,Rect=d.Rect})
    assert(j:step() and j:report().resource_index==6)
end)
test('common cannot alias a fighter',function(j,s,d,actions,data)
    j.options.common=true
    data.get_size=function()return 7 end
    data[6]=d
    assert(not j:step() and j:report().errors[1]:match('common alias'))
end)
