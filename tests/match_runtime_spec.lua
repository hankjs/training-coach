package.path='./reframework/autorun/?.lua;'..package.path
local Context=require('FootworkCoach/match_context')
local Runtime=require('FootworkCoach/match_runtime')
local Core=require('FootworkCoach/core')
local Executor=require('FootworkCoach/executor')
local Pause=require('FootworkCoach/pause')
local build='steam-build:26450656'
local n=0
local function test(name,fn)
    fn();n=n+1;print('ok '..n..' - '..name)
end
local function obj(data)
    local td={}
    function td:get_field(key)
        assert(data[key]~=nil,key)
        return {get_data=function()return data[key]end}
    end
    function td:get_full_name()return 'app.BattleHudManager'end
    function data:get_type_definition()return td end
    return data
end
local function setup(mode,online)
    local f={}
    f.net=obj({GameMode=online and mode or 0})
    local fg=obj({['<BattleRule>k__BackingField']=f.net})
    local network=obj({['<Session>k__BackingField']=obj({['<FGBattle>k__BackingField']=fg})})
    f.rule=obj({GameMode=mode})
    f.desc=obj({Rule=f.rule,IsNetwork=online,SelfSessionMemberindex=online and 3 or -1})
    f.fighters={obj({CtrlType=0,PadId=0,FighterId=32,AILevel=0,SessionMemberIndex=3,CommandType=1}),
        obj({CtrlType=online and 1 or 2,PadId=1,FighterId=10,AILevel=8,SessionMemberIndex=2,CommandType=0})}
    function f.desc:getPlayerFighterDesc(i)return f.fighters[i+1]end
    function f.desc:get_address()return 501 end
    function f.desc:call(method,i)return self[method](self,i)end
    local hud=obj({['<BattleDesc>k__BackingField']=f.desc})
    local gui=obj({['<Hud>k__BackingField']=obj({mHudManagerList={get_elements=function()return{hud}end}})})
    f.pause_reads=0
    local pm={get_field=function(_,key)
        assert(key=='_CurrentPauseTypeBit');f.pause_reads=f.pause_reads+1
        return f.pause_error and 'unknown' or (f.paused and 256 or 64)
    end}
    f.adapter={context=Context.context,config={build_label=build,side=0},sdk={
        get_managed_singleton=function(name)
            if name=='app.network.NetworkManager'then return network end
            if name=='app.GuiManager'then return gui end
            if name=='app.PauseManager'then return pm end
        end},decode_style=function(_,v)return v==1 and 'modern' or 'classic'end}
    f.frame=1;f.instance=9
    function f.adapter:snapshot()
        local function player(i)
            return {character=i==1 and 32 or 10,style=i==1 and 'modern' or 'classic',x=i*3,y=0,
                action_id=1,action_frame=f.frame,state_name='FOOTWORK',hitstop=0,hitstun=0,blockstun=0,
                facing_right=i==1,hp=10000,drive=60000,super=0}
        end
        return {context=self:context(),players={player(1),player(2)},source_frame=f.frame,
            frame=f.frame,segment_key='a',battle_instance=f.instance,round=1,build_label=build,
            objects={known=true,count=0},paused=f.paused or false}
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    local input={ready=true,array_boundary=true,mapped_api={get_layer={call=function()
        return {get_address=function()return 88 end}end}},native_device=function()return 0 end}
    f.live=Runtime.new({input=input,knowledge={},config={topics={spacing=true}},pause=Pause.new(f.adapter.sdk,f.adapter)},f.adapter)
    return f
end
test('fresh match identity never grants training or replay writes',function()
    for mode=0,34 do
        local f=setup(mode,mode>=14 and mode<=18)
        local c=f.adapter:context()
        local blocked=({[0]=1,[2]=1,[13]=1,[14]=1,[15]=1,[23]=1,[24]=1,[25]=1,[33]=1,[34]=1})[mode]
        assert(Context.valid(c)==(not blocked),mode)
        assert(not Core.allowed(c) and not Executor.writable(c))
        assert(Core.can_advise(c)==(not blocked))
    end
end)
test('conflicting network and local owner evidence blocks access',function()
    for _,mode in ipairs({16,17,18}) do
        local f=setup(mode,true)
        f.desc.SelfSessionMemberindex=2;assert(not f.adapter:context().allowed)
        f.desc.SelfSessionMemberindex=3;f.net.GameMode=14;assert(not f.adapter:context().allowed)
        f.net.GameMode=15;assert(not f.adapter:context().allowed)
        f.net.GameMode=0;f.desc.IsNetwork=false;assert(not f.adapter:context().allowed)
    end
    local f=setup(4,false)
    f.fighters[2].CtrlType=0;assert(not f.adapter:context().allowed)
    f.fighters[2].CtrlType=2;f.adapter.config.side=2;assert(not f.adapter:context().allowed)
    f.adapter.config.side=1;f.adapter.config.build_label='unverified';assert(f.adapter:context().allowed)
    f.adapter.config.build_label='steam-build:99999999';assert(f.adapter:context().allowed)
    for _,mode in ipairs({14,15})do
        f.desc.Rule.GameMode=mode;assert(not f.adapter:context().allowed)
    end
end)
test('offline 1v1 CPU uses mode 3 and cannot carry control into local versus',function()
    local f=setup(3,false)
    f.fighters[2].AILevel=7
    local c=f.adapter:context()
    assert(c.mode==3 and c.cpu_level==7 and c.side==1 and c.device==0)
    assert(not Core.allowed(c) and not Executor.writable(c))
    assert(f.live:enable('auto'))
    local req=assert(f.live:request(88,0))
    assert(not f.live:deliver(req,0))
    assert(f.live:deliver(req,0)==8)
    f.fighters[2].CtrlType=0
    assert(not f.live:deliver(req,0) and not f.live.active)
    assert(f.live:enable('auto'))
    assert(f.live.binding.cpu_level==nil)
end)
test('same simulated frame, physical override and mode transition',function()
    local f=setup(4,false);local live=f.live
    assert(live:enable('auto'));assert(not live:request(88,1))
    local function send(raw)return live:deliver(assert(live:request(88,0)),raw)end
    local count=0
    live.on_sample=function()count=count+1 end
    assert(not send(0))
    assert(send(0)==8);assert(send(0)==8);assert(count==1)
    f.frame=2;assert(send(0)==8);assert(count==2)
    assert(not send(16));assert(not live.active)
    assert(live:enable('auto'));send(0)
    local request=live:request(88,0)
    f.net.GameMode=15
    assert(not live:deliver(request,0));assert(not live.active)
end)
test('stale callback, pause and new battle cannot reuse a command',function()
    local f=setup(17,true);local live=f.live
    assert(live:enable('auto'))
    local saved=live:request(88,0)
    live:stop();assert(live:enable('auto'))
    assert(not live:deliver(saved,0))
    local function send()return live:deliver(assert(live:request(88,0)),0)end
    send();assert(send()==8)
    f.paused=true;assert(not send());assert(not live.value)
    f.paused=false;f.instance=11;assert(not send());assert(not live.active)
end)
test('hint mode stays read only and unknown direction never generates input',function()
    local f=setup(16,true);local live=f.live
    assert(live:enable('hint'))
    for i=1,4 do assert(not live:deliver(live:request(88,0),0)) end
    assert(not Runtime.digital(2,nil,'modern'))
    assert(Runtime.digital(132,true,'modern')==72 and Runtime.digital(132,false,'modern')==68)
    assert(Runtime.digital(130,false,'classic')==66)
    assert(Runtime.digital(576,true,'classic')==2560)
    for mask,raw in pairs({[16]=16,[32]=32,[64]=512,[128]=64,[256]=128,[512]=2048}) do
        assert(Runtime.digital(mask,true,'classic')==raw)
    end
    assert(not Runtime.digital(12,true,'classic'))
end)
test('DI uses native modern digital, not player bits',function()
    assert(Runtime.digital(4096,true,'modern')==256)
    assert(not Runtime.digital(4096,true,'classic'))
    assert(not Runtime.digital(4098,false,'modern'))
    assert(Runtime.digital(288,false,'modern')==160)
end)
test('only management keys are consumed, with no held directions lost after stop',function()
    local f=setup(4,false);local live=f.live
    live.r.alive=true;local mask=0
    live.r.input.reader={pad=function(self)return {raw_mask=mask,mask=mask,device=self.device+1}end}
    local function tick(value)mask=value;live:tick()end
    tick(0);tick(0);tick(16388);assert(not live:owns_input(0))
    tick(4);assert(not live:owns_input(0))
    tick(0);mask=16385;assert(live:owns_input(0));tick(mask);assert(live.panel)
    tick(0);tick(8);tick(0);tick(32)
    assert(live.active=='auto' and not live.panel)
    assert(live:deliver(live:request(88,0),16)==0)
    tick(0);assert(live:deliver(live:request(88,0),0)==0)
    tick(16386);assert(not live.active)
    mask=6;assert(not live:owns_input(0));assert(not live.active)
end)
test('keyboard takeover need not wait for keyboard release after View down',function()
    local f=setup(4,false);local live=f.live
    live.r.alive=true;local mask=0
    live.r.input.reader={pad=function(self)return {raw_mask=mask,mask=mask,device=self.device+1}end}
    live:tick();live:tick();assert(live:enable('auto'))
    mask=16386;assert(live:owns_input(0));assert(live:deliver(live:request(88,0),2)==0)
    live:tick();mask=0;assert(live:owns_input(0))
    assert(live:deliver(live:request(88,0),6)==nil)
    assert(not live:owns_input(0))
end)
test('first live response can use contiguous activation snapshot without waiting',function()
    local f=setup(3,false)
    local live=f.live
    live.r.profiles={current=function()return {neutral={sample=true}}end}
    assert(live:enable('auto'))
    local function send()return live:deliver(assert(live:request(88,0)),0)end
    local seen=0
    function live.state:sample(s,side,topics,old)
        seen=seen+1
        if not old then return end
        assert(old.frame==s.frame-1)
        return {side=1,topic='spacing',frame=s.frame,
            _binding={frame=s.frame,battle_instance=s.battle_instance,segment_key=s.segment_key,
                round=s.round,mode=3,build=build,own_character=32,own_style='modern',
                opponent_character=10,opponent_style='classic',opponent_action=1,opponent_action_frame=s.frame},
            options={{command='弱',feasibility={applicable=true,runtime_verified=true,profile_id='spacing-01'},
                plan={runtime_verified=true,build=build,character=32,style='modern',
                    steps={{relative_mask=16,frames=2},{relative_mask=0,frames=1}}}}}}
    end
    assert(not send() and seen==0) -- arming handshake only
    f.frame=2;assert(send()==16 and send()==16 and seen==1 and live.decision.profile_id=='spacing-01')
    f.frame=3;assert(send()==16 and live.decision.profile_id=='spacing-01')
    f.frame=4;assert(not send())
    f.frame=7;assert(send()==8 and not live.decision.profile_id)
end)
test('live modes do not generate lessons or delay unmatched neutral actions',function()
    for _,kind in ipairs({'auto','hint'})do
        local f=setup(3,false)
        local live=f.live
        live.r.profiles={current=function()return {neutral={other=true},responses={}}end}
        assert(live:enable(kind))
        local tracker=live.state.tracker
        local function forbidden()error('lesson generation in live match')end
        tracker.update=forbidden;tracker.make=forbidden;tracker.normal_options=forbidden
        tracker.trait_options=forbidden;tracker.source_option=forbidden
        for i=1,5 do
            f.frame=i
            local snapshot=f.adapter:snapshot()
            if i==4 then snapshot.players[2].action_id=nil end
            assert(live:observe(snapshot)==8)
            assert(live.decision.relative_mask==4 and not live.decision.profile_id)
        end
    end
end)
test('a lesson command cannot substitute another action, style or hold time in a match',function()
    local State=require('FootworkCoach/match_state')
    local p={own_action_id=612,verified=true,own_character=32,style='modern',opponent_style='classic',
        expected_contact='hit',own_facing_right=true,observed_hits={300},observed_frames={5},startup_frames=5,
        own_ready='free',build=build,input_frames=0,travel_frames=0,command='弱',
        plan={runtime_verified=true,build=build,style='modern',character=32,source='local_observed_recipe',
            steps={{relative_mask=16,frames=2},{relative_mask=0,frames=1}}}}
    assert(State.bound(p))
    local function reject(t,k,v)
        local before=t[k];t[k]=v;assert(not State.bound(p));t[k]=before
    end
    reject(p,'observed_hits',nil);reject(p,'observed_frames',nil);reject(p,'startup_frames',4)
    reject(p,'command','强');reject(p,'own_ready','tested_cancel');reject(p,'opponent_style',nil)
    reject(p.plan.steps[1],'relative_mask',256);reject(p.plan.steps[1],'relative_mask',12)
    reject(p.plan.steps[1],'frames',1);reject(p.plan.steps[2],'relative_mask',16)
    reject(p.plan,'build','other');reject(p,'own_action_id',618)
end)
test('only actual automatic walk inputs qualify the measured heavy on the first free tick',function()
    for _,kind in ipairs({'auto','hint'})do
        local f=setup(3,false)
        f.fighters[2].AILevel=7
        local live=f.live
        local snapshot=f.adapter.snapshot
        function f.adapter:snapshot()
            local s=snapshot(self)
            local a,b=s.players[1],s.players[2]
            local t=f.frame-3
            a.x=.047*t;b.x=1.98960068
            a.action_id=t< -1 and 1 or 9;a.action_frame=t< -1 and 10 or t+1
            a.state_name=t< -1 and 'FOOTWORK' or 'WALK';a.input_relative=t< -1 and 0 or 4
            b.action_id=5;b.action_frame=t+4;b.input_relative=10;b.state_name=t<0 and 'SITD' or 'SIT'
            return s
        end
        f.adapter.input_snapshot=f.adapter.snapshot
        assert(live:enable(kind))
        local function send()return live:deliver(assert(live:request(88,0)),0)end
        if kind=='auto' then assert(not send())end
        for i=1,3 do
            f.frame=i
            if kind=='hint' then live:observe(f.adapter:snapshot())
            else assert(send()==(i==3 and 128 or 8))end
        end
        if kind=='auto' then
            assert(live.decision.motion_id=='ken-walk-heavy' and live.decision.relative_mask==256)
            f.frame=4;assert(send()==nil and live.decision.relative_mask==0 and live.active==kind)
        else
            assert(not live.decision.motion_id and live.decision.relative_mask==260)
        end
    end
end)

-- Exercise the gamepad panel and the actual layer callback together. Expected
-- button bits are independent of Runtime.digital and the policy's move table.
local function roster_case(id,style,side,right)
    local f=setup(3,false)
    local live=f.live
    local foe=3-side
    local device=side+2
    local owner,cpu=f.fighters[side],f.fighters[foe]
    owner.CtrlType,owner.FighterId,owner.CommandType,owner.PadId=0,id,style=='modern' and 1 or 0,device
    cpu.CtrlType,cpu.FighterId,cpu.CommandType,cpu.AILevel=2,10,0,7
    local snapshot=f.adapter.snapshot
    function f.adapter:snapshot()
        local s=snapshot(self)
        local me,other=s.players[side],s.players[foe]
        me.character,me.style,me.facing_right,me.x=id,style,right,0
        other.character,other.style,other.facing_right,other.x=10,'classic',not right,right and .65 or -.65
        me.input_relative,other.input_relative=0,0
        other.boxes={complete=true,errors=0,hurt={{left=other.x-.3,right=other.x+.3,bottom=0,top=1.6}}}
        return s
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    local pad={mask=0,raw_mask=0,device=device+1}
    live.r.alive=true
    live.r.input.native_device=function(_,slot)assert(slot==side);return device end
    live.r.input.reader={pad=function()return pad end}
    local function tick(value)pad.raw_mask=value;pad.mask=value;live:tick()end
    local function send(raw)return live:deliver(assert(live:request(88,device)),raw or 0)end
    tick(0);tick(0);tick(16385);tick(0);tick(8);tick(0);tick(32)
    assert(live.active=='auto' and live.binding.side==side and not live.panel)
    assert(not live:request(88,0))
    assert(send(16)==0)
    tick(0);assert(send()==0)
    local samples=0
    live.on_sample=function()samples=samples+1 end
    local value=send()
    local row=assert(live.decision)
    assert(send()==value and live.decision==row and samples==1)
    assert(live.display.row==row and live.display.right==right and live.display.frame==f.frame)
    assert(row.topic=='spacing' and not row.profile_id and not row.motion_id)
    local buttons=style=='classic' and {LP=16,MP=32,HP=512,LK=64,MK=128,HK=2048}
        or {['弱']=16,['中']=64,['强']=128}
    local command=row.command:gsub('[%s+]','')
    local down=command:sub(1,1)=='2'
    local button=buttons[down and command:sub(2) or command]
    assert(button and value==button+(down and 2 or 0),id..' '..style..' '..row.command)
    if id~=32 then
        f.frame=2
        assert(send()==value and samples==2)
    end
    f.frame=f.frame+1
    assert(not send() and live.decision.relative_mask==0 and samples==f.frame)
    assert(not send(16) and not live.active and not live.display)
end
test('both styles, slots and facings deliver one matching panel response for all 30 fighters',function()
    for id=1,32 do
        if id~=23 and id~=24 then
            for _,style in ipairs({'classic','modern'})do
                for side=1,2 do
                    roster_case(id,style,side,true)
                    roster_case(id,style,side,false)
                end
            end
        end
    end
end)

local function automatic(f)
    local live=f.live
    assert(live:enable('auto'))
    local req=assert(live:request(88,0))
    assert(live:deliver(req,0)==nil)
    assert(live:deliver(req,0)==8)
    return req
end
local function stopped(live)
    assert(not live.active and not live.management and not live.armed and not live.binding)
    assert(not live.value and not live.decision and not live.last and not live.seed and not live.display)
    assert(not live:request(88,0))
end
test('native read and callback failures invalidate a generated decision and allow explicit reenable',function()
    local faults={
        function(f) f.adapter.snapshot=function()error('snapshot read')end end,
        function(f) f.adapter.context=function()error('context read')end end,
        function(f) f.live.r.input.mapped_api.get_layer.call=function()error('layer read')end end,
        function(f) f.live.r.input.native_device=function()error('device read')end end,
        function(f) f.live.on_sample=function()error('sample callback')end end,
    }
    for _,fault in ipairs(faults)do
        local f=setup(3,false);local live=f.live
        local req=automatic(f)
        local snapshot,context=f.adapter.snapshot,f.adapter.context
        local input=live.r.input
        local layer,device=input.mapped_api.get_layer.call,input.native_device
        fault(f);f.frame=2
        assert(not live:deliver(req,0));stopped(live)
        assert(input.ready and input.array_boundary)
        f.adapter.snapshot,f.adapter.context=snapshot,context
        input.mapped_api.get_layer.call,input.native_device=layer,device
        live.on_sample=nil
        local fresh=automatic(f)
        assert(not live:deliver(req,0) and live:deliver(fresh,0)==8)
    end
end)
test('failed activation and loss of hook readiness cannot retain or restore ownership',function()
    local f=setup(3,false);local live=f.live
    local previous=f.adapter.input_snapshot
    f.adapter.input_snapshot=function()error('activation read')end
    assert(not live:enable('auto'));stopped(live)
    f.adapter.input_snapshot=previous
    local input=live.r.input
    for _,field in ipairs({'ready','mapped_ready','array_boundary','alive'})do
        local req=automatic(f)
        input[field]=false
        assert(not live:deliver(req,0));stopped(live)
        input[field]=true
        assert(not live:deliver(req,0))
    end
    local req=automatic(f);f.frame=f.frame+1
    live.on_sample=function()input.ready=false end
    assert(not live:deliver(req,0));stopped(live)
    assert(not live:enable('auto'))
    input.ready=true;live.on_sample=nil
    req=automatic(f)
    live.r.alive=false
    assert(not live:deliver(req,0));stopped(live)
end)
test('unknown native layer address is never treated as a matching binding',function()
    for _,layer in ipairs({{address=0},{}})do
        local f=setup(3,false);local live=f.live
        automatic(f)
        live.r.input.mapped_api.get_layer.call=function()return {get_address=function()return layer.address end}end
        assert(not live:request(layer.address,0));stopped(live)
    end
end)
test('known round end and real pause clear history while a failed snapshot disables auto',function()
    local f=setup(3,false);local live=f.live
    local req=automatic(f)
    f.paused=true
    assert(not live:deliver(req,0) and live.active=='auto' and not live.value and not live.display)
    f.paused=false
    assert(not live:deliver(req,0)) -- repeated simulation tick must stay cleared
    f.frame=2;assert(live:deliver(req,0)==8)
    local snapshot=f.adapter.snapshot
    f.adapter.snapshot=function(self)return {context=self:context(),paused=true},'adapter.lua:265: round_not_active'end
    assert(not live:deliver(req,0) and live.active=='auto' and not live.value and not live.display)
    f.frame=3;f.adapter.snapshot=snapshot
    assert(live:deliver(req,0)==8)
    f.adapter.snapshot=function(self)return {context=self:context(),paused=true},'pause_state_unknown'end
    assert(not live:deliver(req,0));stopped(live)
end)
test('application tick checks pauses without native callbacks and leaves decision timing intact',function()
    local f=setup(3,false);local live=f.live
    live.r.alive=true;live.r.input.reader={pad=function()return {mask=0,raw_mask=0,device=1}end}
    local reads,samples=0,0
    local snapshot=f.adapter.input_snapshot
    function f.adapter:input_snapshot()reads=reads+1;return snapshot(self)end
    live.on_sample=function()samples=samples+1 end
    local req=automatic(f)
    assert(reads==1 and samples==1)
    live:tick();assert(reads==1 and samples==1)
    f.paused=true
    live:tick();assert(reads==2 and samples==1 and not live.value and live.active=='auto')
    f.paused=false
    live:tick();assert(reads==3 and samples==1)
    assert(not live:deliver(req,0))
    f.frame=2;assert(live:deliver(req,0)==8 and samples==2)
    live:tick();assert(reads==3)
    f.instance=11;live:tick();stopped(live)
end)
test('same source tick cannot replay a cached direction after facing or topic changes',function()
    local f=setup(3,false);local live=f.live
    local snapshot=f.adapter.snapshot
    local right=true
    function f.adapter:snapshot()
        local s=snapshot(self)
        s.players[1].facing_right=right;s.players[1].x=right and 3 or 9
        return s
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    local req=automatic(f)
    right=false
    assert(not live:deliver(req,0) and not live.decision and not live.display)
    assert(not live:deliver(req,0))
    f.frame=2;assert(live:deliver(req,0)==4)
    live.r.config.topics.spacing=false
    assert(not live:deliver(req,0) and not live.value and not live.display)
    live.r.config.topics.spacing=true
    assert(not live:deliver(req,0))
    f.frame=3;assert(live:deliver(req,0)==4)
end)
test('manual input before first arm or prior to mapped read cancels auto and passes through',function()
    for _,raw in ipairs({16,-1,1/0,1.5})do
        local f=setup(3,false);local live=f.live
        assert(live:enable('auto'))
        assert(not live:deliver(assert(live:request(88,0)),raw));stopped(live)
    end
    local f=setup(3,false);local live=f.live
    local pad={mask=0,raw_mask=0,device=1}
    local reader={pad=function(self)assert(self.device==0);return pad end}
    live.r.input.reader=reader;live.r.alive=true
    live:tick();live:tick()
    local req=automatic(f)
    reader.device=7 -- another runtime path may have last polled a different slot
    pad.mask,pad.raw_mask=32,32
    assert(not live:owns_input(0));stopped(live)
    assert(not live:deliver(req,0)) -- even with neutral mapped readback
    pad.mask,pad.raw_mask=0,0
    req=automatic(f)
    pad.device=2
    assert(not live:owns_input(0));stopped(live)
    assert(not live:deliver(req,0))
    pad.device=1
    req=automatic(f)
    reader.pad=function()error('HID read')end
    assert(not live:owns_input(0));stopped(live)
    assert(not live:deliver(req,0))
end)
test('management cannot silently rearm the last automatic decision and nil mapped input passes through',function()
    local f=setup(3,false);local live=f.live
    local pad={mask=0,raw_mask=0,device=1}
    live.r.alive=true;live.r.input.reader={pad=function()return pad end}
    live:tick();live:tick()
    automatic(f)
    pad.mask,pad.raw_mask=16386,16386
    assert(live:owns_input(0) and not live.active and not live.value)
    local req=assert(live:request(88,0))
    assert(live:deliver(req,2)==0)
    pad.mask,pad.raw_mask=0,0
    assert(live:owns_input(0))
    assert(not live:deliver(req,nil));stopped(live)
    automatic(f)
    pad.mask,pad.raw_mask=16385+32,16385+32
    assert(not live:owns_input(0));stopped(live)
end)
test('Start alone passes through before either callback or application tick and clears the current decision',function()
    for _,first in ipairs({'hook','tick'})do
        for _,paused in ipairs({false,true})do
            local f=setup(3,false);local live=f.live
            local pad={mask=0,raw_mask=0,device=1}
            live.r.alive=true;live.r.input.reader={pad=function()return pad end}
            local req=automatic(f)
            f.paused=paused
            pad.mask,pad.raw_mask=32768,32768
            if first=='tick'then live:tick()end
            assert(not live:owns_input(0) and live.active=='auto' and not live.value and not live.display)
            assert(not live:deliver(req,0) and not live:request(88,0))
            f.paused=false;pad.mask,pad.raw_mask=0,0
            assert(live:owns_input(0))
            req=assert(live:request(88,0))
            assert(not live:deliver(req,0))
            f.frame=2;assert(live:deliver(req,0)==8)
            pad.mask,pad.raw_mask=32768+32,32768+32
            if first=='tick'then live:tick()end
            assert(not live:owns_input(0));stopped(live)
        end
    end
end)
test('pause begins after the last native callback and the next tick suppresses its source frame',function()
    local f=setup(3,false);local live=f.live
    live.r.alive=true;live.r.input.reader={pad=function()return {mask=0,raw_mask=0,device=1}end}
    local reads,samples=0,0
    local snapshot=f.adapter.input_snapshot
    function f.adapter:input_snapshot()reads=reads+1;return snapshot(self)end
    live.on_sample=function()samples=samples+1 end
    local req=automatic(f)
    live:tick();assert(reads==1 and f.pause_reads==1 and samples==1)
    assert(live:deliver(req,0)==8 and samples==1)
    f.paused=true;live:tick()
    assert(reads==2 and f.pause_reads==2 and live.active=='auto' and not live.value and not live.display)
    f.paused=false;assert(not live:deliver(req,0) and samples==1)
    f.frame=2;assert(live:deliver(req,0)==8 and samples==2)
    f.pause_error=true;live:tick();stopped(live)
end)
test('confirmation exception leaves native input untouched while normal refusal drains the confirm key',function()
    for _,exception in ipairs({false,true})do
        local f=setup(3,false);local live=f.live
        local pad={mask=0,raw_mask=0,device=1}
        live.r.alive=true;live.r.input.reader={pad=function()return pad end}
        local function tick(mask)pad.mask,pad.raw_mask=mask,mask;live:tick()end
        tick(0);tick(0);tick(16385);tick(0);tick(8);tick(0)
        assert(live.panel and live.selection=='auto')
        if exception then f.adapter.input_snapshot=function()error('activation snapshot')end
        else f.paused=true end
        tick(32)
        assert(not live.panel and not live.active)
        if exception then
            assert(not live:owns_input(0));stopped(live)
            assert(not live:deliver({serial=live.serial,layer=88,device=0},16))
        else
            assert(live:owns_input(0))
            assert(live:deliver(assert(live:request(88,0)),16)==0)
            tick(0);assert(live:deliver(assert(live:request(88,0)),0)==0)
            assert(not live:owns_input(0))
        end
    end
end)
test('object and collision evidence changes suppress an already chosen same-tick normal',function()
    local faults={
        function(s)s.objects.count=1 end,
        function(s)s.objects.known=false end,
        function(s)s.players[2].boxes.complete=false end,
        function(s)s.players[2].boxes.errors=1 end,
        function(s)s.players[2].boxes.hurt[1].left=.75 end,
        function(s)s.players[2].boxes.hurt={} end,
    }
    for _,fault in ipairs(faults)do
        local f=setup(3,false);local live=f.live
        f.fighters[1].FighterId=1
        local changed=false
        local snapshot=f.adapter.snapshot
        function f.adapter:snapshot()
            local s=snapshot(self)
            local me,other=s.players[1],s.players[2]
            me.character,me.x=1,0;other.x=.65
            other.boxes={complete=true,errors=0,hurt={{left=.35,right=.95,bottom=0,top=1.6}}}
            if changed then fault(s)end
            return s
        end
        f.adapter.input_snapshot=f.adapter.snapshot
        assert(live:enable('auto'))
        local req=assert(live:request(88,0))
        assert(not live:deliver(req,0));assert(live:deliver(req,0)==16)
        assert(live:deliver(req,0)==16) -- equal fresh tables preserve the decision
        assert(live.attack_history[1].command=='弱')
        changed=true
        assert(not live:deliver(req,0) and not live.decision and not live.display and live.active=='auto')
        assert(not live.attack_history and not live.current_attack)
        changed=false
        assert(not live:deliver(req,0))
        f.frame=2;assert(live:deliver(req,0)==16)
    end
end)

local function match_draw(live,icons)
    local UI=require('FootworkCoach/lesson_ui')
    local text,fonts={},{}
    local windows=0
    local function add(value)text[#text+1]=value end
    local g={load_font=function(name)return name:find('Inputs',1,true) and 'icons' or 'text'end,
        push_font=function(font)fonts[#fonts+1]=font end,pop_font=function()assert(#fonts>0);fonts[#fonts]=nil end,
        get_display_size=function()return{x=1280,y=720}end,
        set_next_window_pos=function()end,set_next_window_size=function(size)assert(size[2]<=720*.42)end,
        begin_window=function()windows=windows+1;return true end,end_window=function()windows=windows-1 end,text=add}
    if icons then
        g.same_line=function()end;g.get_cursor_pos=function()return{x=20,y=20}end;g.set_cursor_pos=function()end
        g.text_colored=function(value,color)
            if color==0xffffffff or fonts[#fonts]=='icons' and color==0xff17111a and value~='B' then add(value)end
        end
    end
    live.r.ui=UI.new(g);live:draw()
    assert(#fonts==0 and windows==0)
    return table.concat(text,'|')
end
local function shows(text,value)assert(text:find(value,1,true),value..' missing in '..text)end
local function omits(text,value)assert(not text:find(value,1,true),value..' unexpectedly in '..text)end

test('draw keeps one recommendation per full motion, including preparation and release, and mirrors history separately',function()
    local f=setup(3,false);local live=f.live
    local Commands=require('FootworkCoach/lesson_commands')
    f.fighters[1].CommandType=0
    local right=true
    local snapshot=f.adapter.snapshot
    function f.adapter:snapshot()
        local s=snapshot(self);s.players[1].style='classic';s.players[1].facing_right=right
        s.players[2].facing_right=not right;return s
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    assert(live:enable('hint'))
    function live.policy:choose(s,side,topics,point,me)
        local existing=self:next_step(me,topics)
        if existing then return existing end
        local cmd=({[1]='236LP',[6]='236LP',[11]='HK',[14]='HP',[17]='66'})[s.frame]
        if cmd then return self:start(Commands.classic(cmd),'spacing',cmd,'普通技候选',me,topics)end
    end
    local function tick(frame)
        f.frame=frame;local s=f.adapter:snapshot();local mask=live:observe(s)
        assert(live:observe(s)==mask)
        return mask
    end
    assert(tick(1)==2 and #live.attack_history==1)
    local first=live.attack_history[1]
    shows(match_draw(live,false),'1. 236LP  当前|2. -|3. -|普通技候选')
    for i=2,5 do tick(i);assert(#live.attack_history==1 and live.attack_history[1]==first)end
    assert(live.decision.relative_mask==0)
    right=false;tick(6)
    assert(#live.attack_history==2 and live.attack_history[1]~=first and live.attack_history[2]==first)
    shows(match_draw(live,true),'1. |2|1|4|P|  当前|2. |2|3|6|P|3. -')
    for i=7,12 do tick(i)end
    assert(#live.attack_history==3 and live.attack_history[1].command=='HK')
    tick(13)
    -- The release tick still belongs to HK, the next sequence replaces it once.
    tick(14);assert(#live.attack_history==3 and live.attack_history[1].command=='HP')
    assert(live.attack_history[2].command=='HK' and live.attack_history[3].command=='236LP')
    tick(15);tick(16)
    for i=17,20 do
        tick(i);assert(#live.attack_history==3 and live.attack_history[1].command=='HP')
    end
    local moving=match_draw(live,false)
    shows(moving,'当前：66  / 最近提示|1. HP|2. HK|3. 236LP|普通技候选')
    tick(21)
    assert(live.display and not live.decision)
    local stale=match_draw(live,false)
    shows(stale,'当前：-  / 最近提示|1. HP|2. HK|3. 236LP')
    omits(stale,'普通技候选');omits(stale,'1. HP  当前')
    f.paused=true;live:observe(f.adapter:snapshot())
    assert(not live.attack_history and not live.current_attack)
    shows(match_draw(live,false),'1. -|2. -|3. -')
    live:stop();assert(match_draw(live,false)=='')
end)

test('real policy records Modern SP and DI and Classic DI, while guard and movement stay in the current line',function()
    for _,style in ipairs({'classic','modern'})do
        local f=setup(3,false);local live=f.live
        f.fighters[1].CommandType=style=='modern' and 1 or 0
        live.r.config.topics={spacing=true,projectile=true,impact=true}
        local incoming=false
        local snapshot=f.adapter.snapshot
        function f.adapter:snapshot()
            local s=snapshot(self);s.players[1].style=style
            local foe=s.players[2]
            if incoming then foe.x=4;foe.action_id=855;foe.action_frame=1;foe.state_name='SPECIAL'end
            return s
        end
        f.adapter.input_snapshot=f.adapter.snapshot
        assert(live:enable('auto'))
        local function send()return live:deliver(assert(live:request(88,0)),0)end
        assert(not send())
        send()
        if style=='modern'then
            assert(live.decision.relative_mask==32 and live.attack_history[1].command=='SP')
            shows(match_draw(live,true),'1. |S|  当前')
        end
        for i=2,7 do f.frame=i;send()end
        incoming=true;f.frame=8
        assert(send()==(style=='modern' and 256 or 2560))
        assert(live.attack_history[1].command=='DI' and live.current_attack==live.attack_history[1])
        shows(match_draw(live,true),'1. |D|  当前')
        f.frame=9;assert(not send())
        assert(live.attack_history[1].command=='DI')
        f.frame=10;send()
        local guard=match_draw(live,false)
        shows(guard,'当前：蹲防  / 最近提示|1. DI')
        omits(guard,'1. DI  当前')
        f.frame=11;incoming=false;send()
        local walk=match_draw(live,false)
        shows(walk,'当前：前走  / 最近提示|1. DI')
        local s=f.adapter:snapshot();s.frame=12;s.source_frame=12;s.round=2;s.segment_key='b'
        live:observe(s)
        assert(not live.attack_history or live.attack_history[1].command~='DI')
        live:stop();assert(not live.attack_history and match_draw(live,false)=='')
    end
end)

test('missing native callback expires the current label and a new round removes history without changing mapped decisions',function()
    local f=setup(3,false);local live=f.live
    live.r.alive=true;live.r.input.reader={pad=function()return {mask=0,raw_mask=0,device=1}end}
    live.r.config.topics={projectile=true}
    local round=1
    local snapshot=f.adapter.snapshot
    function f.adapter:snapshot()
        local s=snapshot(self);s.round=round;return s
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    assert(live:enable('auto'))
    local request=assert(live:request(88,0))
    assert(not live:deliver(request,0) and live:deliver(request,0)==32)
    local display,decision=live.display,live.decision
    shows(match_draw(live,false),'1. SP  当前')
    live:tick()
    f.frame=2;live:tick()
    assert(live.display==display and live.decision==decision and live.value==32)
    local expired=match_draw(live,false)
    shows(expired,'当前：-  / 最近提示|1. SP|2. -|3. -');omits(expired,'1. SP  当前')
    round=2;live:tick()
    assert(not live.attack_history and live.display==display and live.decision==decision)
    shows(match_draw(live,false),'1. -|2. -|3. -')
end)

test('measured throw tech stays in the current defense line with its input icons and never displaces an attack',function()
    local f=setup(3,false);local live=f.live
    f.fighters[2].AILevel=7
    live.r.config.topics={projectile=true,pressure=true}
    local snapshot=f.adapter.snapshot
    function f.adapter:snapshot()
        local s=snapshot(self)
        local me,other=s.players[1],s.players[2]
        if f.frame>=2 then other.x=4;me.input_relative=10 end
        if f.frame==2 then
            me.action_id,me.state_name=5,'SITD'
            other.action_id,other.action_frame,other.state_name=715,3,'ATCK'
        elseif f.frame>=3 then
            me.action_id,me.action_frame,me.state_name,me.hitstop=721,0,'HOLD',9-f.frame
            other.action_id,other.action_frame,other.state_name,other.hitstop=720,0,'CATCH',9-f.frame
        end
        return s
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    assert(live:enable('auto'))
    local request=assert(live:request(88,0))
    assert(not live:deliver(request,0) and live:deliver(request,0)==32)
    local history=live.attack_history
    assert(history[1].command=='SP')
    f.frame=2;assert(not live:deliver(request,0))
    for i=3,5 do
        f.frame=i;assert(live:deliver(request,0)==(i<5 and 80 or nil))
        assert(live.decision.command=='弱 + 中' and live.decision.profile_id:find('throw-tech-',1,true)==1)
        assert(live.attack_history==history and #history==1 and not live.current_attack)
        shows(match_draw(live,false),'当前：拆投 弱 + 中  / 最近提示|1. SP|2. -|3. -')
        shows(match_draw(live,true),'当前：拆投 |L| + |M|  / 最近提示')
    end
end)

local function history_clock_fixture()
    local f=setup(3,false);local live=f.live
    live.r.alive=true;live.r.input.reader={pad=function()return {mask=0,raw_mask=0,device=1}end}
    live.r.config.topics={projectile=true}
    local snapshot=f.adapter.snapshot
    f.frame=10;f.source=100;f.round=1;f.stage='0';f.epoch=4
    function f.adapter:snapshot()
        local s=snapshot(self)
        s.source_frame=f.source;s.round=f.round;s.stage=f.stage
        s.segment_key=table.concat({3,f.round,32,10,f.stage,f.epoch},':')
        return s
    end
    f.adapter.input_snapshot=f.adapter.snapshot
    assert(live:enable('auto'))
    local request=assert(live:request(88,0))
    assert(not live:deliver(request,0) and live:deliver(request,0)==32)
    assert(live.attack_history[1].command=='SP' and live.policy.sequence)
    live:tick()
    f.request=request
    return f
end

test('forward source gaps keep only display history in the same scene, including a reset adapter epoch',function()
    for _,reset_epoch in ipairs({false,true})do
        for _,light_first in ipairs({false,true})do
            local f=history_clock_fixture();local live=f.live
            local history=live.attack_history
            f.source=105;f.frame=reset_epoch and 1 or 15;f.epoch=reset_epoch and 5 or 4
            live.r.config.topics={spacing=true}
            if light_first then
                live:tick()
                assert(live.attack_history==history and not live.display_fresh)
                shows(match_draw(live,false),'当前：-  / 最近提示|1. SP|2. -|3. -')
            end
            local sample=live.state.sample
            function live.state:sample(s,side,topics,old,sequence)
                assert(not old and not sequence and not live.policy.pending and not live.policy.last_attack)
                return sample(self,s,side,topics,old,sequence)
            end
            assert(live:deliver(f.request,0)==8)
            assert(live.attack_history==history and #history==1 and not live.current_attack)
            assert(not live.policy.sequence and not live.history_sequence)
            shows(match_draw(live,false),'当前：前走  / 最近提示|1. SP|2. -|3. -')
        end
    end
end)

test('rollback, changed round or stage, conflict, pause and identity changes discard display history',function()
    local faults={
        function(f)f.source=99;f.frame=1;f.epoch=5 end,
        function(f)f.source=105;f.frame=1;f.round=2;f.epoch=5 end,
        function(f)f.source=105;f.frame=1;f.stage='1';f.epoch=5 end,
        function(f)f.frame=11 end, -- same source with conflicting adapter frame
        function(f)f.paused=true end,
        function(f)f.instance=10 end,
        function(f)f.fighters[1].FighterId=31 end,
    }
    for _,fault in ipairs(faults)do
        for _,light_first in ipairs({false,true})do
            local f=history_clock_fixture();local live=f.live
            live.r.config.topics={spacing=true}
            fault(f)
            if light_first then
                live:tick();assert(not live.attack_history)
            end
            live:deliver(f.request,0)
            assert(not live.attack_history and not live.current_attack)
        end
    end
    -- A rollback relative to a light observation can still be forward of the
    -- last mapped input. The latest display clock must detect that rollback.
    local f=history_clock_fixture();local live=f.live
    f.source=105;f.frame=1;f.epoch=5;live:tick();assert(live.attack_history)
    f.source=104;f.frame=2;f.epoch=6;live:tick();assert(not live.attack_history)
    live.r.config.topics={spacing=true}
    live:deliver(f.request,0);assert(not live.attack_history)
end)
