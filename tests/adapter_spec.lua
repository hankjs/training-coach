package.path = './reframework/autorun/?.lua;' .. package.path
local Adapter = require('FootworkCoach/adapter')
local Config = require('FootworkCoach/config')
local passed = 0
local function eq(a,b) assert(a==b,tostring(a)..' ~= '..tostring(b)) end
local function test(name,fn) local ok,err=pcall(fn);if not ok then error(name..': '..tostring(err)) end;passed=passed+1;print('ok '..passed..' - '..name) end
local function obj(values, name, declared)
    local o={values=values}
    local td={}
    function td:get_full_name() return name end
    function td:get_field(key)
        if values[key]==nil and not (declared and declared[key]) then return nil end
        return {get_data=function() return values[key] end}
    end
    function o:get_type_definition() return td end
    return o
end
local function fixture(mode)
    local state={reads=0,types={}}
    state.rule=obj({GameMode=mode or 2},'rule')
    state.net_rule=obj({GameMode=0},'networkrule')
    state.net=obj({},'network',{['<Session>k__BackingField']=true})
    state.pause=obj({_CurrentPauseTypeBit=64},'pause')
    state.desc=obj({Rule=state.rule},'desc')
    function state.desc:call(method,index)
        assert(method=='getPlayerFighterDesc');return state.fighters and state.fighters[index]
    end
    local battle=obj({['<BattleDesc>k__BackingField']=state.desc},'app.BattleHudManager')
    state.gui=obj({['<Hud>k__BackingField']=obj({mHudManagerList={get_elements=function() return {battle} end}},'hud')},'gui')
    state.tm=obj({_tData={}},'tm')
    local recdata=obj({State=5},'recdata')
    local rec=obj({_gData=recdata},'rec')
    function state.tm:call(method) assert(method=='get_RecordFunc');return rec end
    local function p()
        local a={call=function(_,method) return ({get_ActionID=0,get_ActionFrame=0,get_ActionFrameNum=20})[method] end}
        return {pos={x={v=0},y={v=0}},mpActParam={ActionPart={_Engine=a}},vital_new=10000,
            focus_new=6000,damage_time=0,guard_time=0,hit_stop=0,act_st=0}
    end
    state.game={fight_st=4,stage_timer=100}
    state.player={mcPlayer={[0]=p(),[1]=p()},mPlayerType={[0]={mValue=1},[1]={mValue=2}}}
    local fields={Game=state.game,Round={RoundNo=1},Player=state.player};state.fields=fields
    local api={}
    function api.get_managed_singleton(name)
        return ({['app.network.NetworkManager']=state.net,['app.GuiManager']=state.gui,
            ['app.training.TrainingManager']=state.tm,['app.PauseManager']=state.pause})[name]
    end
    function api.find_type_definition(name)
        if name=='gBattle'then
            state.reads=state.reads+1
            return {get_field=function(_,key) return {get_data=function() return fields[key] end} end}
        end
        return state.types[name]
    end
    state.api=api
    return state,Adapter.new(api,Config.defaults())
end
test('unknown network manager blocks all player reads',function()
    local s,a=fixture();s.net=nil;local v=a:snapshot();eq(v.context.allowed,false);eq(s.reads,0)
end)
test('stale training singleton cannot enable versus or online modes',function()
    for mode=0,30 do
        local s,a=fixture(mode);local v=a:snapshot();eq(v.context.allowed,mode==2 or mode==24)
        if mode~=2 and mode~=24 then eq(s.reads,0) end
    end
end)
test('fresh network battle overrides local training HUD',function()
    local s,a=fixture();s.net.values['<Session>k__BackingField']=obj({['<FGBattle>k__BackingField']=obj({['<BattleRule>k__BackingField']=s.net_rule},'fg')},'session')
    s.net_rule.values.GameMode=18;local v=a:snapshot();eq(v.context.allowed,false);eq(s.reads,0)
end)
test('missing typed field disables instead of assuming offline',function()
    local s,a=fixture();s.net=obj({},'network');eq(a:context().allowed,false);eq(s.reads,0)
end)
test('training requires live training data',function()
    local s,a=fixture();s.tm=nil;eq(a:snapshot().context.allowed,false);eq(s.reads,0)
end)
test('allowed replay does not require a stale training singleton',function()
    local s,a=fixture(24);s.tm=nil;local v=a:snapshot();eq(v.context.allowed,true);assert(v.players)
end)
test('simulation clock deduplicates render frames',function()
    local s,a=fixture();local first=a:snapshot();local same=a:snapshot();eq(first.frame,same.frame)
    s.game.stage_timer=101;eq(a:snapshot().frame,first.frame+1)
end)
test('countdown clock is also supported',function()
    local s,a=fixture();local first=a:snapshot();s.game.stage_timer=99;local next=a:snapshot();eq(first.segment_key,next.segment_key);eq(next.frame,first.frame+1)
end)
test('clock gaps and reversed playback create new segments',function()
    local s,a=fixture();local first=a:snapshot();s.game.stage_timer=105;local skip=a:snapshot();assert(skip.segment_key~=first.segment_key)
    s.game.stage_timer=106;local forward=a:snapshot();s.game.stage_timer=105;assert(a:snapshot().segment_key~=forward.segment_key)
end)
test('pause is read from native state',function()
    local s,a=fixture();s.pause.values._CurrentPauseTypeBit=1;eq(a:snapshot().paused,true)
end)
test('both boolean facing directions survive optional field reads',function()
    local s,a=fixture();s.player.mcPlayer[0].rl_dir=true;s.player.mcPlayer[1].rl_dir=false
    local v=a:snapshot();eq(v.players[1].facing_right,true);eq(v.players[2].facing_right,false);eq(a.capabilities.facing,true)
end)
test('missing pause data yields no player snapshot to analysis',function()
    local s,a=fixture();s.pause=nil;local v=a:snapshot();eq(v.players,nil);eq(v.paused,true)
end)
test('re-reading context stops snapshots after a network transition',function()
    local s,a=fixture();assert(a:snapshot().players);local reads=s.reads
    s.rule.values.GameMode=14;eq(a:snapshot().players,nil);eq(s.reads,reads)
end)
local function live(s,a)
    a.config.live_lessons=true;a.config.p1_style='unknown';a.config.p2_style='unknown'
    -- Deliberately use nonstandard enum values: the adapter must resolve the
    -- installed metadata rather than embedding a guessed 0/1 convention.
    local enum={NORMAL=71,CASUAL=99}
    s.types['app.EConfigInputType']={get_field=function(_,key)
        if enum[key]then return{get_data=function()return enum[key]end}end
    end}
end
local function training_styles(s,one,two)
    s.tm.values._tData=obj({SelectMenu=obj({PlayerDatas={
        [0]=obj({InputType=one},'preference'),[1]=obj({InputType=two},'preference')}},'selection')},'training-data')
end
test('live fighter command type overrides stale training menu preferences',function()
    local s,a=fixture();live(s,a);training_styles(s,71,71)
    s.fighters={[0]=obj({CommandType=99},'fighter'),[1]=obj({CommandType=71},'fighter')}
    local v=a:snapshot();eq(v.players[1].style,'modern');eq(v.players[2].style,'classic');eq(a.capabilities.control_styles,true)
end)
test('training falls back to typed menu style only when the live style is unavailable',function()
    local s,a=fixture();live(s,a);training_styles(s,71,99)
    local v=a:snapshot();eq(v.players[1].style,'classic');eq(v.players[2].style,'modern')
end)
test('replay never inherits styles from an unrelated training menu singleton',function()
    local s,a=fixture(24);live(s,a);training_styles(s,71,99)
    local v=a:snapshot();eq(v.players[1].style,'unknown');eq(v.players[2].style,'unknown');eq(a.capabilities.control_styles,false)
end)
test('replay reads native control flags and rejects extra or unavailable styles',function()
    local s,a=fixture(24);live(s,a)
    a.config.p1_style='modern';a.config.p2_style='classic'
    local players=s.player.mcPlayer
    players[0].call=function()return false end
    players[1].call=function(_,name)return name=='IsInputEasy' end
    local v=a:snapshot();eq(v.players[1].style,'classic');eq(v.players[2].style,'modern')
    players[0].call=function()return true end
    players[1].call=nil
    v=a:snapshot();eq(v.players[1].style,'unknown');eq(v.players[2].style,'unknown')
end)
test('unknown numeric style cannot become classic without an installed enum match',function()
    local s,a=fixture();live(s,a);s.fighters={[0]=obj({CommandType=0},'fighter'),[1]=obj({CommandType=1},'fighter')}
    local v=a:snapshot();eq(v.players[1].style,'unknown');eq(v.players[2].style,'unknown')
    s.types['app.EConfigInputType']=nil;eq(a:decode_style(71),nil)
end)
test('managed enum names and known plain labels work without guessing other names',function()
    local s,a=fixture();local value={call=function(_,name)assert(name=='ToString');return'CASUAL'end}
    eq(a:decode_style(value),'modern');eq(a:decode_style('NORMAL'),'classic');eq(a:decode_style('Dynamic'),nil)
    eq(a:decode_style({}),nil)
end)
test('action state names come from installed static fields and missing names stay unknown',function()
    local s,a=fixture();live(s,a)
    s.types['nBattle.ACT_ST.ID']={get_fields=function()return{
        {is_static=function()return true end,get_name=function()return'WALK'end,get_data=function()return 315 end},
        {is_static=function()return false end,get_name=function()return'ignored'end,get_data=function()error('not static')end}}end}
    s.player.mcPlayer[0].act_st=315;s.player.mcPlayer[1].act_st=999
    local v=a:snapshot();eq(v.players[1].state_name,'WALK');eq(v.players[2].state_name,nil)
end)
test('unavailable or malformed typed stage never becomes the string nil',function()
    local s,a=fixture();eq(a:snapshot().stage,nil);eq(a.capabilities.stage,false)
    for _,value in ipairs({'unknown',-1,.5,math.huge})do
        s.desc.values.Stage=obj({StageId=value},'stage');eq(a:snapshot().stage,nil);eq(a.capabilities.stage,false)
    end
    s.desc.values.Stage=obj({},'stage',{StageId=true});eq(a:snapshot().stage,nil)
end)
test('valid stage zero and changed stage are explicit metadata and start a new segment',function()
    local s,a=fixture();s.desc.values.Stage=obj({StageId=0},'stage')
    local v=a:snapshot();eq(v.stage,'0');eq(a.capabilities.stage,true)
    s.desc.values.Stage.values.StageId=21;s.game.stage_timer=101
    local next=a:snapshot();eq(next.stage,'21');assert(next.segment_key~=v.segment_key)
end)
test('automatic Ingrid side builds matchup identity from the actual selected player',function()
    local s,a=fixture();a.config.side=0;a.config.build_label='test-build'
    s.player.mPlayerType[0].mValue=1;s.player.mPlayerType[1].mValue=32
    local v=a:snapshot();eq(v.matchup_key,'32:classic:1:modern:test-build');eq(v.build_label,'test-build')
    a.config.side=1;eq(a:snapshot().matchup_key,'1:modern:32:classic:test-build')
end)
test('verified native takeover side overrides an explicit reference side',function()
    local s,a=fixture(24);a.config.side=1;a.config.build_label='test-build'
    a.replay={evidence=function()return 2 end}
    local v=a:snapshot();eq(v.context.native_takeover_verified,true);eq(v.context.takeover_side,2)
    eq(v.matchup_key,'2:classic:1:modern:test-build')
end)
test('object occupancy is bounded and never inferred when the installed table is unavailable',function()
    local s,a=fixture();a.config.live_lessons=true
    eq(a:snapshot().objects.known,false)
    s.fields.Work={Global_work={{owner_add=0},{owner_add=123},{owner_add=nil},{owner_add=456}}}
    local v=a:snapshot();eq(v.objects.known,true);eq(v.objects.count,2)
    local rows={};for i=1,1025 do rows[i]={owner_add=0}end;s.fields.Work.Global_work=rows
    eq(a:snapshot().objects.known,false)
end)
test('raw resource reads do not silently certify maximum, burnout or OD availability',function()
    local s,a=fixture();local v=a:snapshot();eq(v.players[1].drive,6000)
    eq(v.players[1].drive_max,nil);eq(v.players[1].burnout,nil);eq(v.players[1].can_use_od,nil)
end)
local function measure_heavy(s,a,fn)
    a.config.live_lessons=true
    local geometry=require('FootworkCoach/geometry');local read=geometry.read;local objects=a.objects
    local counts={geometry=0,objects=0}
    geometry.read=function(p)counts.geometry=counts.geometry+1;return read(p)end
    a.objects=function(self,td)counts.objects=counts.objects+1;return objects(self,td)end
    local ok,why=pcall(fn,counts)
    geometry.read=read;a.objects=objects
    assert(ok,why)
end
test('light-first and full-first reads share one simulation clock and scan heavy data once per unchanged frame',function()
    local s,a=fixture();s.fields.Work={Global_work={{owner_add=0}}}
    measure_heavy(s,a,function(c)
        local first=a:input_snapshot();eq(c.geometry,0);eq(c.objects,0);eq(first.players[1].boxes,nil);eq(first.objects,nil)
        local full=a:snapshot();eq(full.frame,first.frame);eq(c.geometry,2);eq(c.objects,1)
        for _=1,30 do eq(a:input_snapshot().frame,first.frame);eq(a:snapshot().frame,first.frame)end
        eq(c.geometry,2);eq(c.objects,1)
        s.game.stage_timer=101;local light=a:input_snapshot();eq(light.frame,first.frame+1)
        full=a:snapshot();eq(full.frame,light.frame);eq(c.geometry,4);eq(c.objects,2)
        s.game.stage_timer=102;full=a:snapshot();eq(a:input_snapshot().frame,full.frame);eq(full.frame,light.frame+1)
        eq(c.geometry,6);eq(c.objects,3)
    end)
end)
test('native input writes are visible on every light and full read without another collision traversal',function()
    local s,a=fixture();local p=s.player.mcPlayer[0];p.pl_input_new=0;p.pl_sw_new=0
    measure_heavy(s,a,function(c)
        local before=a:snapshot();p.pl_input_new=32;p.pl_sw_new=64
        local light=a:input_snapshot();eq(light.players[1].input_absolute,32);eq(light.players[1].input_relative,64)
        local full=a:snapshot();eq(full.players[1].input_absolute,32);eq(full.players[1].input_relative,64)
        eq(full.frame,before.frame);eq(c.geometry,2);eq(c.objects,1)
    end)
end)
test('same-frame native actions positions pause and collision-source changes invalidate heavy data',function()
    local s,a=fixture();local p=s.player.mcPlayer[0];local id,frame=0,0
    p.mpActParam.ActionPart._Engine.call=function(_,method)
        return({get_ActionID=id,get_ActionFrame=frame,get_ActionFrameNum=20})[method]
    end
    measure_heavy(s,a,function(c)
        local first=a:snapshot();id=600;frame=2
        local action=a:snapshot();eq(action.players[1].action_id,600);eq(action.frame,first.frame);eq(c.geometry,4)
        p.pos.x.v=6553600;a:snapshot();eq(c.geometry,6)
        s.pause.values._CurrentPauseTypeBit=320;eq(a:input_snapshot().paused,true);a:snapshot();eq(c.geometry,8)
        p.mpActParam.Collision={Infos={_items={}}};a:snapshot();eq(c.geometry,10)
        eq(c.objects,5)
    end)
end)
test('explicit native restore invalidation refreshes same-clock object state and leaves prior snapshots unchanged',function()
    local s,a=fixture();s.fields.Work={Global_work={{owner_add=0}}}
    measure_heavy(s,a,function(c)
        local before=a:snapshot();eq(before.objects.count,0)
        s.fields.Work.Global_work[1].owner_add=123;a:invalidate('native_restore')
        local restored=a:snapshot();eq(restored.source_frame,before.source_frame);eq(restored.objects.count,1)
        eq(before.objects.count,0);eq(c.geometry,4);eq(c.objects,2);eq(a.diagnostics.cache_invalidated,'native_restore')
        s.fields.Work.Global_work={{owner_add=0}};eq(a:snapshot().objects.count,0);eq(c.objects,3)
    end)
end)
test('fresh network and mode gates discard cached heavy state without further player reads',function()
    local s,a=fixture();measure_heavy(s,a,function(c)
        assert(a:snapshot().players);local reads=s.reads
        s.rule.values.GameMode=14;eq(a:input_snapshot().players,nil);eq(a:snapshot().players,nil)
        eq(s.reads,reads);eq(c.geometry,2);eq(c.objects,1)
        s.rule.values.GameMode=2;assert(a:snapshot().players);eq(c.geometry,4);eq(c.objects,2)
    end)
end)
test('CPU profiling is opt-in and retains separate light full context and heavy counters',function()
    local s,a=fixture();local clock=os.clock;local calls=0
    os.clock=function()calls=calls+1;return calls/1000 end
    local ok,why=pcall(function()
        a:input_snapshot();a:snapshot();eq(calls,0)
        a:set_profile(true);a:input_snapshot();a:snapshot();s.game.stage_timer=101;a:snapshot()
        local p=a.diagnostics.profile
        eq(p.enabled,true);eq(p.light_reads,1);eq(p.full_reads,2);eq(p.context_reads,3)
        eq(p.heavy_reads,1);eq(p.heavy_cache_hits,1)
        assert(p.context_cpu_ms>0 and p.full_cpu_ms>0 and p.light_cpu_ms>0)
        assert(p.geometry_cpu_ms>0 and p.objects_cpu_ms>0)
        a:set_profile(false);local before=calls;a:input_snapshot();a:snapshot();eq(calls,before);eq(p.enabled,false)
    end)
    os.clock=clock;assert(ok,why)
end)
test('live snapshot reads native old position without a previous callback',function()
    local s,a=fixture(3)
    a.context=function()return {allowed=true,mode=3,match_verified=true} end
    a.config.build_label='steam-build:26450656'
    local p=s.player.mcPlayer[0]
    p.pos_old={x={v=-9830400},y={v=3276800}}
    s.player.mcPlayer[1].pos_old={y={v=6553600}}
    p.speed={x={v=0},y={v=0}}
    local data=a:snapshot()
    eq(data.players[1].previous_x,-1.5);eq(data.players[1].previous_y,0.5)
    eq(data.players[2].previous_x,nil);eq(data.players[2].previous_y,1)
    eq(a:input_snapshot().players[1].previous_x,nil)
    a.config.build_label='other';eq(a:snapshot().players[1].previous_x,-1.5)
end)
print('adapter: '..passed..' passed')
