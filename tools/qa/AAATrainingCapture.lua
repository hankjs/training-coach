-- Development QA only. Temporarily install before FootworkCoach autorun.
-- Only bounded ordinary attacks and single-attack training probes in a verified offline training pair.
local Runtime=require('FootworkCoach/lesson_runtime')
local Core=require('FootworkCoach/core')
local native=require('FootworkCoach/qa_native_frames').new(sdk)
local new=Runtime.new
local r
Runtime.new=function(...)
    r=new(...)
    return r
end

local protocol='footwork.training-capture.v1'
local base='FootworkCoach/native_moves/'
local buttons={classic={[16]=true,[32]=true,[64]=true,[128]=true,[256]=true,[512]=true,
    [18]=true,[34]=true,[66]=true,[130]=true,[258]=true,[514]=true},
    modern={[16]=true,[128]=true,[256]=true,[18]=true,[130]=true,[258]=true}}
local state='idle'
local q={protocol=protocol,id=0}
local c,anchor,deadline,owned,started,original_save
local native_fields={'IsPause','IsMenuPause','IsSnapShotLoad','IsSnapShotLoadNext','IsSnapShotLoadedPause','IsMenuOpend'}

local function save()
    q.state=state;q.time=os.time()
    assert(json.dump_file(base..'status.json',q))
end
local function finish(err)
    native:cancel()
    if owned then
        r.save_calibration=original_save;original_save=nil
        local function cleanup(fn)
            local ok,why=pcall(fn)
            if not ok then err=(err and err..'; 'or'')..tostring(why)end
        end
        cleanup(function()r.input:cancel('measurement_finished');r.input:set_trace(false)end)
        if err then cleanup(function()r.restore:cancel('qa_error')end)end
        cleanup(function()r.pause:release('measure')end)
        cleanup(function()r.restore:forget_anchor()end)
    end
    c=nil;anchor=nil;owned=nil;state='idle';q.error=err;save()
end
local function integer(value,low,high)
    return type(value)=='number' and value%1==0 and value>=low and value<=high
end
local function pair(s)
    local a,b=s.players[1],s.players[2]
    return {a.character,a.style,b.character,b.style}
end
local function same_pair(a,b)
    if type(a)~='table' or #a~=4 then return false end
    for i=1,4 do if a[i]~=b[i]then return false end end
    return true
end
local function decorate(s)
    local players=sdk.find_type_definition('gBattle'):get_field('Player'):get_data(nil).mcPlayer
    local function vector(v)return {x=v.x.v,y=v.y.v,z=v.z.v}end
    for i,p in ipairs(s.players)do
        local unit=players[i-1]
        p.qa_motion={pos=vector(unit.pos),pos_old=vector(unit.pos_old),speed=vector(unit.speed)}
        p.qa_flags={}
        for _,name in ipairs({'counter_dm_flag','counter_fw_flag','counter_trg','trade_dm_flag','sp_armor','sp_armor_timer','damage_type'})do
            local ok,v=pcall(function()return unit:get_field(name)end)
            if ok and (type(v)=='number' or type(v)=='boolean')then p.qa_flags[name]=v end
        end
    end
end
local function physical_released(s)
    if not r.input.reader:buttons_released() then return false end
    for side=1,2 do
        local mapped=r.input:read_native_mapped(side,s)
        if mapped then
            if mapped.mask~=0 then return false end
        else
            -- A training dummy can have no native assignment. Only accept
            -- explicit -1, with no valid device resolved by the input bridge.
            local api=r.input.mapped_api
            if side~=2 or not api or r.input:native_device(2)~=nil
                or tonumber(tostring(api.device:call(api.manager,1)))~=-1 then return false end
        end
    end
    return true
end
local function restore_busy()
    return r.restore.slot_lease~=nil or r.restore.training_lease~=nil or r.restore.training_pause_lease~=nil
        or r.restore.native_anchor~=nil or #r.restore.anchors~=0
end
local function probe(s)
    q.pair=pair(s);q.build=s.build_label;q.battle=s.battle_instance;q.source=s.source_frame
    q.context=s.context;q.players=s.players;q.x={s.players[1].x,s.players[2].x};q.paused=s.paused
    q.recording_playing=s.recording_playing;q.coach_enabled=r.config.enabled;q.coach_panel=r.lesson.panel==true
    q.input={ready=r.input.ready==true,demo=r.input.demo==true,pending=r.input.pending~=nil,
        executor_active=r.input.executor.plan~=nil,executor=r.input.executor.status}
    q.restore_busy=restore_busy() or r.pause.held==true
    local data=r.restore:training_snapshot_api(s):call('get_GameData')
    q.native={}
    for _,field in ipairs(native_fields)do
        q.native[field]=data:get_field(field)
    end
    local _,bits=r.pause:manager();q.bits=bits
    q.buttons_released=physical_released(s)
end
local function neutral(s)
    assert(not s.paused and not s.recording_playing and r.input.ready and r.input.mapped_ready
        and not r.input.demo and not r.input.pending and not r.input.executor.plan,'input busy')
    assert(physical_released(s),'physical/mapped input held')
    for i,p in ipairs(s.players)do
        assert(p.x==(i==1 and -1.5 or 1.5) and p.y==0 and p.facing_right==(i==1)
            and (p.state_name=='FOOTWORK' or p.state_name=='STAND') and p.hitstop==0 and p.hitstun==0 and p.blockstun==0
            and p.input_absolute==0 and p.input_relative==0,'centered neutral required')
    end
end
-- Restrict optional probes to a directional prefix followed by one brief
-- button chord, then release. This never enables arbitrary combos or playback.
local directions={[0]=true,[1]=true,[2]=true,[4]=true,[5]=true,[6]=true,[8]=true,[9]=true,[10]=true}
local function route(t,p)
    assert(t.slot==1 and type(t.route)=='string' and #t.route<=40
        and t.route:match('^[%w%+%[%]%-]+$') and t.name=='route-'..p.character..'-'..p.style..'-p1-'..t.route,
        'invalid route identity')
    local n=#t.command
    assert(n>=2 and n<=12,'invalid route length')
    local total=0
    for i,step in ipairs(t.command)do
        local k,f=step[1],step[2]
        assert(#step==2 and integer(k,0,1023) and directions[k%16] and integer(f,1,60),'invalid route step')
        total=total+f
        if i==n then
            assert(k==0 and f==1,'missing release')
        elseif i==n-1 then
            assert(k>=16 and f<=2,'missing attack')
            local chord=math.floor(k/16)
            local count=0
            for b=0,5 do
                if chord%2==1 then
                    assert(p.style=='classic' or (b~=2 and b~=5),'unverified modern button')
                    count=count+1
                end
                chord=math.floor(chord/2)
            end
            assert(count<=3,'invalid chord')
        else
            assert(k<16,'expected direction only')
        end
    end
    assert(total<=80,'route too long')
end
local function validate(c,s)
    assert(type(c.build)=='string' and c.build:match('^steam%-build:[1-9]%d*$') and c.build==s.build_label,'expected build differs')
    assert(same_pair(c.pair,pair(s)) and c.battle==s.battle_instance,'wrong player/battle identity')
    assert(type(c.trials)=='table' and #c.trials>=1 and #c.trials<=6,'bounded trials required')
    local slot=c.trials[1].slot
    assert(slot==1 or slot==2,'invalid slot')
    local allowed=assert(buttons[s.players[slot].style],'unknown style')
    local seen={}
    for _,t in ipairs(c.trials)do
        assert(t.kind=='special' and t.slot==slot and t.wait==16 and integer(t.tail,60,600)
            and type(t.command)=='table','invalid probe')
        if t.route~=nil then
            route(t,s.players[slot])
            assert(not seen[t.route],'duplicate route')
            seen[t.route]=true
        else
            assert(#t.command==2,'ordinary attack only')
            local mask=t.command[1][1]
            assert(allowed[mask] and not seen[mask] and #t.command[1]==2 and t.command[1][2]==2
                and #t.command[2]==2 and t.command[2][1]==0 and t.command[2][2]==1,'ordinary attack only')
            assert(t.name=='normal-'..s.players[slot].character..'-'..s.players[slot].style..'-p'..slot..'-'..mask..'-2f','trial identity differs')
            seen[mask]=true
        end
    end
end
local function load(s)
    assert(not s.paused and not s.recording_playing,'restore blocked')
    local pool=r.restore:training_slot(s,false)
    assert(r.restore:stored_training_frame(pool.object)==anchor.source_frame)
    local f=r.restore:training_snapshot_api(s):get_field('FuncList')
    local lease=r.restore:borrow_training_slot(pool,'SnapShot_Load_SlotID')
    local ok,why=pcall(function()
        f:call('SnapShotLoad',true,false,false,nil)
        r.restore:call_training_flow(pool,'LoadSnapShot',lease)
    end)
    lease.cleanup_requested=true;assert(r.restore:poll_cleanup(true));assert(ok,why)
end

local function tick()
    if not r then return end
    if not started then
        started=true
        -- Never replay a command left behind by a previous script instance.
        local previous=json.load_file(base..'run.json')
        local status=json.load_file(base..'status.json')
        if type(status)=='table' and status.protocol==protocol and integer(status.id,0,9999999999999)then
            q=status
            if status.state~='idle'then q.error='interrupted during capture; completed paths retained'end
        end
        if type(previous)=='table' and next(previous)then
            q={protocol=protocol,id=previous.id or 0,error='preexisting request discarded on QA startup'}
            assert(json.dump_file(base..'run.json',{}))
        end
        save();return
    end
    if not c then
        local cmd=json.load_file(base..'run.json')
        if not cmd or not cmd.id then return end
        c=cmd;q={protocol=protocol,id=cmd.id,paths={},trial=1};state='begin';save()
        assert(json.dump_file(base..'run.json',{}))
        assert(cmd.protocol==protocol and integer(cmd.id,1,9999999999999),'unsupported QA request')
        deadline=os.time()+180
    end
    local s=r.adapter:snapshot()
    assert(s.context and s.context.mode==2 and Core.allowed(s.context) and s.players and s.battle_instance,'offline training required')
    for i,p in ipairs(s.players)do
        local live=r.adapter:control_style(i-1,'unknown')
        assert((live=='classic' or live=='modern') and live==p.style,'unverified native control type')
    end
    assert(os.time()<deadline,'capture timeout')
    if state=='begin' and c.probe==true then probe(s);finish();return end
    assert(not r.config.enabled and not r.lesson.panel and not s.recording_playing,'coach/input context changed')
    assert(s.build_label==c.build and same_pair(c.pair,pair(s)) and s.battle_instance==c.battle,'player/battle identity changed')
    if state=='begin' then
        validate(c,s);neutral(s);probe(s)
        assert(not q.restore_busy and q.bits and (q.bits==64 or q.bits==2112),'restore busy')
        for _,field in ipairs(native_fields)do assert(q.native[field]==false,'native training menu busy')end
        owned=true
        original_save=r.save_calibration;r.save_calibration=function()return false,'qa_does_not_persist'end
        assert(r.pause:acquire('measure'));state='capture';save();return
    end
    assert(physical_released(s),'physical/mapped takeover')
    if state=='capture' then
        if not s.paused or not r.pause:confirmed()then return end
        assert(r.restore:capture(s));anchor=s
        assert(r.pause:release('measure'));state='settle';return
    elseif state=='settle' then
        if s.source_frame<anchor.source_frame+5 then return end
        load(s);state='load';return
    elseif state=='load' then
        if s.source_frame<anchor.source_frame+4 or s.source_frame>anchor.source_frame+12 then return end
        neutral(s);assert(r.pause:acquire('measure'));state='arm';return
    elseif state=='arm' then
        if not s.paused or not r.pause:confirmed()then return end
        local t=c.trials[q.trial]
        t.steps={{relative_mask=0,frames=t.wait}}
        t.total=t.wait+t.tail
        for _,step in ipairs(t.command)do
            t.steps[#t.steps+1]={relative_mask=step[1],frames=step[2]}
            t.total=t.total+step[2]
        end
        t.steps[#t.steps+1]={relative_mask=0,frames=t.tail}
        local expected={0}
        for _,step in ipairs(t.steps)do for _=1,step.frames do expected[#expected+1]=step.relative_mask end end
        for _=1,3 do expected[#expected+1]=0 end
        decorate(s)
        assert(r.input:arm({steps=t.steps},s,t.slot))
        native:begin(r,s,t.total+4,3-t.slot,decorate,c.build,expected)
        assert(r.pause:release('measure'));state='run';return
    elseif state=='run' then
        local status,err,diag=native:status()
        assert(status~='error',err)
        if status~='complete'then return end
        assert(not s.paused and r.input.executor.status=='completed','capture interrupted')
        local frames=native:take()
        assert(frames[#frames].segment_key==s.segment_key,'segment changed at completion')
        local t=c.trials[q.trial]
        local path=base..'special-'..c.id..'-'..q.trial..'.json'
        assert(not json.load_file(path),'capture path already exists')
        q.last={native=diag,trial=q.trial,total=t.total,status='completed'}
        assert(json.dump_file(path,{trial=t,frames=frames,summary=q.last}))
        q.paths[#q.paths+1]=path;q.trial=q.trial+1
        if not c.trials[q.trial]then state='returning';load(s)else state='settle'end
        save()
    elseif state=='returning' and s.source_frame>=anchor.source_frame+3 and s.source_frame<anchor.source_frame+20 and not s.paused then
        finish()
    end
end

re.on_pre_application_entry('LateUpdateBehavior',function()
    local ok,err=pcall(tick)
    if not ok then finish(tostring(err))end
end)
re.on_script_reset(function()if c then finish('reset')end end)
