-- The array-input overload owns ingress; the public getter reads the user's
-- mapping. pl_input_sub isolates/verifies fields downstream of that pipeline.
local Native=require('FootworkCoach/native')
local Executor=require('FootworkCoach/executor')
local Core=require('FootworkCoach/core')
local U=require('FootworkCoach/util')
local M={};local I={};I.__index=I
local function merge(a,b)return a+U.without(b,a)end
local function increment(t,k)t[k]=math.min((t[k]or 0)+1,1000000000)end
local function local_build(v)return type(v)=='string'and #v>0 and #v<=128 and v~='unverified'end
local function mask(v)return U.finite(v)and v>=0 and v<=4294967295 and v%1==0 end
local function uint(v)
    local n=type(v)=='number'and v or tonumber(tostring(v))
    if U.finite(n)and n<0 and n>=-2147483648 then n=n+4294967296 end
    return mask(n)and n or nil
end
local function bit(v)
    if not mask(v)or v<1 then return false end
    while v%2==0 do v=v/2 end
    return v==1
end
function M.new(api,adapter,config,thread_api)
    return setmetatable({sdk=api,adapter=adapter,config=config,thread=thread_api or _G.thread,alive=true,
        reader=Native.new(api,adapter,config,Executor.new()),executor=Executor.new(),status='waiting_hid',
        modifier=16384,mapped_ready=false,detailed_trace=false,mapped_diagnostics={native_calls=0,self_calls=0,owned_calls=0,
            read_calls=0,indices={},probes={}},native_mappings={},
        player_diagnostics={native_calls=0,by_side={['1']=0,['2']=0},writes=0,recent={}},
        calibration={schema='footwork-coach.input-calibration.v1',build=config.build_label,samples={},rejected_combinations=0},
        calibration_generation=0,calibration_streaks={}},I)
end
function I:set_trace(enabled)self.detailed_trace=enabled==true end
function I:input_snapshot()
    if self.adapter.input_snapshot then return self.adapter:input_snapshot()end
    return self.adapter:snapshot() -- compatibility with older offline fixtures
end
function I:set_native_mapping(e)
    if type(e)~='table'or e.schema~='footwork-coach.input-mapping.v1'or type(e.build)~='string'or #e.build==0 or #e.build>128 or e.build~=self.config.build_label
        or e.build=='unverified'or e.verified~=true or e.source~='local_game_test'
        or type(e.test_id)~='string'or #e.test_id<1 or #e.test_id>128
        or not U.finite(e.character)or e.character%1~=0 or e.character<0 or e.character>255
        or(e.style~='classic'and e.style~='modern')or type(e.bits)~='table'or #e.bits<1 or #e.bits>32 then return false end
    local seen,supported,compiled={},0,{}
    local count=0;for k in pairs(e.bits)do count=count+1;if type(k)~='number'or k%1~=0 or k<1 or k>#e.bits then return false end end
    if count~=#e.bits then return false end
    for _,b in ipairs(e.bits)do
        if type(b)~='table'or not bit(b.native)or seen[b.native]or not mask(b.absolute)
            or not mask(b.relative_right)or not mask(b.relative_left)or b.absolute==0
            or b.relative_right==0 or b.relative_left==0 then return false end
        seen[b.native]=true;supported=merge(supported,b.native)
        compiled[#compiled+1]={native=b.native,absolute=b.absolute,relative_right=b.relative_right,relative_left=b.relative_left}
    end
    local value={build=e.build,character=e.character,style=e.style,bits=compiled,supported=supported,test_id=e.test_id}
    self.native_mappings[tostring(e.character)..':'..e.style]=value;return true
end
function I:export_calibration()return U.copy(self.calibration)end
function I:load_calibration(data)
    if type(data)~='table'or data.schema~='footwork-coach.input-calibration.v1'
        or not local_build(data.build)or data.build~=self.config.build_label or type(data.samples)~='table'then return false end
    local staged={schema=data.schema,build=data.build,samples={},rejected_combinations=0};local count=0
    for _,e in pairs(data.samples)do
        count=count+1
        if count>512 or type(e)~='table'or not U.finite(e.character)or e.character%1~=0 or e.character<0 or e.character>255
            or(e.style~='classic'and e.style~='modern')or not U.finite(e.device_index)or e.device_index%1~=0
            or e.device_index<0 or e.device_index>=16 or not bit(e.native)or not mask(e.absolute)or e.absolute==0
            or not mask(e.relative)or e.relative==0 or type(e.facing_right)~='boolean'
            or not U.finite(e.stable_frames)or e.stable_frames%1~=0 or e.stable_frames<8 or e.stable_frames>1000000000
            or not U.finite(e.frame)or e.frame<0 or e.frame%1~=0 or e.source~='stable_native_readback'or e.verified~=false
            or(e.conflict~=nil and type(e.conflict)~='boolean')then return false end
        local id=table.concat({e.character,e.style,e.device_index,e.native,tostring(e.facing_right)},':')
        if staged.samples[id]then return false end
        staged.samples[id]={character=e.character,style=e.style,device_index=e.device_index,native=e.native,
            absolute=e.absolute,relative=e.relative,facing_right=e.facing_right,stable_frames=e.stable_frames,
            frame=e.frame,source=e.source,verified=false,conflict=e.conflict==true}
    end
    self.calibration=staged;self.calibration_generation=0;self.calibration_streaks={};return true
end
function I:convert_native(value,s,side)
    if not mask(value)or not s or not s.players or not s.players[side]then return end
    local me=s.players[side];local e=self.native_mappings[tostring(me.character)..':'..tostring(me.style)]
    if not e or e.build~=self.config.build_label or type(me.facing_right)~='boolean'or U.without(value,e.supported)~=0 then return end
    local a,r=0,0
    for _,b in ipairs(e.bits)do if U.has(value,b.native)then
        a=merge(a,b.absolute);r=merge(r,me.facing_right and b.relative_right or b.relative_left)
    end end
    return a,r,e.test_id
end
function I:mapping_ready(s,side)
    local p=s and s.players and s.players[side]
    return self.mapped_ready==true and p~=nil and self.native_mappings[tostring(p.character)..':'..tostring(p.style)]~=nil
end
function I:physical_pad()
    self.reading=true;local ok,pad=pcall(self.reader.pad,self.reader);self.reading=false
    return ok and pad or nil
end
function I:hook_pad(s)
    -- Source hooks may precede the UI tick. Poll once for a new simulation
    -- frame so a fresh management chord is caught before entering the game.
    -- While paused/owned, runtime polls physical input; repeated native reads
    -- need no additional HID traversal to keep the source isolated.
    if self.last_pad and((s.paused and(self.panel or self.prompt or self.management_draining))
        or(not s.paused and self.hook_pad_frame==s.frame and self.hook_pad_instance==s.battle_instance))then return self.last_pad end
    local pad=self:physical_pad()
    self.last_pad=pad;self.hook_pad_frame=s.frame;self.hook_pad_instance=s.battle_instance
    return pad
end
function I:track_management(pad,mapped)
    if self.consume or self.panel or(pad and U.has(pad.mask,self.modifier))then
        self.management_draining=true
        self.management_drain=self.management_drain or{waiting='waiting_zero'}
        local d=self.management_drain
        if mapped and mapped.mask~=0 then d.had_mapped=true;d.waiting='waiting_nonzero'end
    end
end
function I:drain_management(pad,mapped,a,r)
    local d=self.management_drain;if not self.management_draining or not d then return end
    if a and r and(a~=0 or r~=0)then d.seen_nonzero=true;d.waiting='waiting_zero'end
    if not self.consume and not self.panel and pad and pad.raw_mask==0 and mapped and mapped.mask==0
        and a==0 and r==0 and(not d.had_mapped or d.seen_nonzero or d.native_ingress_blocked)then
        self.management_draining=false;self.management_drain=nil
    end
end
function I:suppressed(pad)
    return self.consume or self.panel or self.management_draining or(pad and U.has(pad.mask,self.modifier))or(self.prompt and not self.pending)
end
function I:player_write(object,a,r,why,diag)
    object:set_field('pl_input_new',a);object:set_field('pl_sw_new',r)
    increment(self.player_diagnostics,'writes')
    if diag then diag.wrote=true;diag.write_reason=why;diag.written_absolute=a;diag.written_relative=r end
end
function I:calibrate_sample(s,side,mapped,a,r)
    -- Only stable native single-bit samples are candidates. In particular,
    -- native 32+128 -> player 32+256 never proves what native bit 128 means.
    if not mapped or not bit(mapped.mask)then
        if mapped and mapped.mask~=0 then increment(self.calibration,'rejected_combinations')end
        self.calibration_streaks[side]=nil;return
    end
    local me=s and s.players and s.players[side]
    if not me or type(me.facing_right)~='boolean'or not mask(a)or a==0 or not mask(r)or r==0
        or not local_build(self.config.build_label)or(me.style~='classic'and me.style~='modern')
        or not U.finite(me.character)or me.character%1~=0 or me.character<0 or me.character>255
        or not U.finite(mapped.device_index)or mapped.device_index%1~=0 or mapped.device_index<0 or mapped.device_index>=16
        or not U.finite(s.frame)or s.frame<0 or s.frame%1~=0 or type(s.segment_key)~='string'or s.battle_instance==nil then return end
    local key=table.concat({self.config.build_label,me.character,me.style,mapped.device_index,mapped.mask,a,r,
        tostring(me.facing_right),s.segment_key,tostring(s.battle_instance)},':')
    local old=self.calibration_streaks[side]
    if old and old.key==key and s.frame==old.frame then return end
    if not old or old.key~=key or s.frame~=old.frame+1 then old={key=key,count=0}end
    old.frame=s.frame;old.count=old.count+1;self.calibration_streaks[side]=old
    if old.count>=8 then
        local id=table.concat({me.character,me.style,mapped.device_index,mapped.mask,tostring(me.facing_right)},':')
        local previous=self.calibration.samples[id]
        if previous and previous.conflict then return end
        if previous and(previous.absolute~=a or previous.relative~=r)then
            previous.conflict=true;self.calibration_generation=self.calibration_generation+1;return
        end
        if not previous then
            local count=0;for _ in pairs(self.calibration.samples)do count=count+1 end
            if count>=512 then return end
            self.calibration_generation=self.calibration_generation+1
        end
        self.calibration.samples[id]={character=me.character,style=me.style,device_index=mapped.device_index,
            native=mapped.mask,absolute=a,relative=r,facing_right=me.facing_right,stable_frames=old.count,
            frame=s.frame,source='stable_native_readback',verified=false}
    end
end
function I:observed_expected(value,s,side,device)
    local me=s.players[side]
    if not me or not U.finite(me.character)or(me.style~='classic'and me.style~='modern')or type(me.facing_right)~='boolean'then return end
    local id=table.concat({me.character,me.style,device,value,tostring(me.facing_right)},':')
    local e=self.calibration.samples[id]
    if self.calibration.build==self.config.build_label and e and not e.conflict and e.stable_frames>=8 then
        return e.absolute,e.relative,'stable_native_readback'
    end
end
function I:bind_side(side)if side==1 or side==2 then self.bound_side=side;return true end;return false end
function I:control_side(s)
    if s and s.context and s.context.native_takeover_verified then return s.context.takeover_side end
    if self.pending then return self.pending.side end
    if self.executor.plan then return self.executor.side end
    if self.bound_side then return self.bound_side end
    if self.config.side==1 or self.config.side==2 then return self.config.side end
    if s and s.players and s.players[1]and s.players[2]then
        local a,b=s.players[1].character==32,s.players[2].character==32
        if a and not b or a and b then return 1 end
        if b and not a then return 2 end
    end
end
function I:native_device(side)
    if not self.mapped_api or(side~=1 and side~=2)then return end
    local n=tonumber(tostring(self.mapped_api.device:call(self.mapped_api.manager,side-1)))
    if U.finite(n)and n%1==0 and n>=0 and n<16 then return n end
    -- Training's player-controlled dummy reports -1 on this build even when
    -- BattleInputLayer device 1 is driving P2. Never reuse the P1 device.
    if side==2 and n==-1 and self.config.build_label=='steam-build:26450656'then
        local c=self.adapter:context()
        if Core.allowed(c)and c.mode==2 and c.training_verified
            and tonumber(tostring(self.mapped_api.device:call(self.mapped_api.manager,0)))==0 then
            return 1
        end
    end
end
function I:read_native_mapped(side,s)
    if not self.alive or not self.mapped_ready or not Core.allowed(self.adapter:context())or(side~=1 and side~=2)then return end
    increment(self.mapped_diagnostics,'read_calls')
    self.reading_native=true
    local ok,value=pcall(function()
        local device=self:native_device(side);if device==nil then return end
        local layer=self.mapped_api.get_layer:call(self.mapped_api.manager)
        if not layer then return end
        local raw=self.mapped_api.digital:call(layer,device,false)
        local n=uint(raw);if n==nil then return end
        return{mask=n,player_index=side-1,device_index=device,layer_address=layer:get_address(),
            source='native_battle_input'}
    end)
    self.reading_native=false
    if ok and value then
        self.last_mapped_read=value;self.last_mapped_frame=s and s.frame;self.last_mapped_instance=s and s.battle_instance
        if self.detailed_trace then self.mapped_diagnostics.last_read=value end
        return value
    end
end
function I:mapped_for_frame(side,s)
    if side~=1 and side~=2 then return end
    local ingress=self.last_ingress
    if ingress and ingress.player_index==side-1 and ingress.frame==s.frame and ingress.instance==s.battle_instance then return ingress end
    local current=self.last_mapped_read
    if current and current.player_index==side-1 and self.last_mapped_frame==s.frame
        and self.last_mapped_instance==s.battle_instance then return current end
    return self:read_native_mapped(side,s)
end
function I:read()
    self.reading=true;self.reader.device=(self.config.device or 1)-1
    local ok,pad=pcall(self.reader.pad,self.reader);self.reading=false
    if not ok then return nil end
    if not pad then self:cancel('controller_unavailable');return nil end
    self.last_pad=pad
    if self.mapped_ready then
        local s=self:input_snapshot();local side=self:control_side(s)
        self.hook_pad_frame=s.frame;self.hook_pad_instance=s.battle_instance
        pad.native_mapped=self:read_native_mapped(side,s)
        self:track_management(pad,pad.native_mapped)
        local current=s.players and s.players[side]
        -- A panel opened at an already-paused lesson cannot wait for a new
        -- pl_input_sub call. Proven upstream blocking plus cached native zero
        -- is sufficient; unknown cache fields keep ownership until observed.
        if s.paused and current and self.management_drain and self.management_drain.native_ingress_blocked then
            self:drain_management(pad,pad.native_mapped,current.input_absolute,current.input_relative)
        end
        if self.pending and s and not s.paused and U.finite(s.frame)and s.frame>self.pending.deadline then
            local known=self.pending.expected_absolute~=nil
            self:cancel(known and'first_input_not_observed'or'first_input_mapping_unverified')
        end
    end
    return pad
end
function I:cancel(reason)self.pending=nil;self.demo=false;self.executor:cancel(reason or'cancelled');self.status=reason or'idle'end
function I:handoff(pad,s,side)
    if not self.ready or not pad or not mask(pad.raw_mask)or (pad.raw_mask==0 and not self.mapped_ready)or not Executor.writable(s and s.context)or not s.players
        or s.battle_instance==nil or not U.finite(s.frame)
        or(side~=1 and side~=2)or(s.context.mode==24 and s.context.takeover_side~=side)then return false end
    local ok,address=pcall(function()return self.reader.pad_object:get_address()end)
    if not ok or not address then return false end
    local mapped=pad.native_mapped
    if not mapped or mapped.player_index~=side-1 or mapped.device_index~=self:native_device(side)then
        mapped=self.mapped_ready and self:read_native_mapped(side,s)or nil
    end
    if self.mapped_ready and(not mapped or mapped.mask==0)then self.status='mapped_first_input_unavailable';return false end
    local expected_a,expected_r,test=self:convert_native(mapped and mapped.mask or 0,s,side)
    if mapped and not expected_a then expected_a,expected_r,test=self:observed_expected(mapped.mask,s,side,mapped.device_index)end
    self.bound_side=side
    self.pending={raw=pad.raw_mask,pad_address=address,side=side,segment=s.segment_key,instance=s.battle_instance,frame=s.frame,
        device=pad.device,delivered=false,native=mapped,native_mask=mapped and mapped.mask or nil,
        deadline=s.frame+(mapped and 3 or 1),boundary=self.array_boundary and'array_input'or(self.player_boundary and'player_input'or nil),
        expected_absolute=expected_a,expected_relative=expected_r,mapping_test_id=test}
    self.status='first_input_pending';return true
end
function I:arm(plan,s,side)
    if not self.alive or not self.ready or not s or s.battle_instance==nil then return false,'input_interface_unavailable'end
    local ok,why=self.executor:arm(plan,side,s,true);self.demo=ok;self.status=why or(ok and'demo_armed'or'demo_unavailable')
    return ok,why
end
function I:valid(s,side)
    return Executor.writable(s and s.context)and s.players and(s.context.mode~=24 or s.context.takeover_side==side)
end
function I:hook(pre,post)
    local owner=self
    return function(args)
        if not owner.alive or not owner.ready then return end
        local ok=pcall(pre,args)
        if not ok then
            owner.ready=false;owner.mapped_ready=false
            if owner.match then owner.match:stop() end
            owner:cancel('input_pre_hook_failed')
        end
    end,function(ret)
        if not owner.alive or not owner.ready then return ret end
        local ok,value=pcall(post,ret)
        if not ok then
            owner.ready=false;owner.mapped_ready=false
            if owner.match then owner.match:stop() end
            owner:cancel('input_post_hook_failed');return ret
        end
        return value
    end
end
function I:install_mapped(storage)
    local manager_td=self.sdk.find_type_definition('app.InputManager')
    local layer_td=self.sdk.find_type_definition('app.BattleInputLayer')
    if not manager_td or not layer_td then return false end
    local get_layer=manager_td:get_method('get_Battle')
    local device=manager_td:get_method('GetPlayerDeviceIndex(System.Int32)')or manager_td:get_method('GetPlayerDeviceIndex')
    -- This type has an overload accepting a parameter array. Never hook that
    -- overload by selecting the first method with a matching bare name.
    local digital=layer_td:get_method('GetDigitalInput(System.Int32,System.Boolean)')
        or layer_td:get_method('GetDigitalInput(System.Int32, System.Boolean)')
    if not get_layer or not device or not digital then return false end
    local manager=self.sdk.get_managed_singleton and self.sdk.get_managed_singleton('app.InputManager')or nil
    self.mapped_api={get_layer=get_layer,device=device,digital=digital,manager=manager}
    local layer=get_layer:call(manager);if not layer then return false end
    local owner=self
    local pre,post=self:hook(function(args)
        local h=storage();h.lesson_mapped=nil;h.lesson_mapped_observation=nil
        local source=h.lesson_mapped_source;h.lesson_mapped_source=nil
        local d=source=='digital_array'and owner.mapped_diagnostics.probes.digital_array or owner.mapped_diagnostics
        if owner.reading_native then increment(d,'self_calls');return end
        if not Core.allowed(owner.adapter:context())then owner:cancel('mode_disabled');return end
        increment(d,'native_calls')
        if source=='digital_array'then increment(d,'calls')end
        local index=owner.sdk.to_int64(args[3]);d.last_index=index
        if owner.detailed_trace and U.finite(index)and index%1==0 and index>=0 and index<16 then
            increment(d.indices,tostring(index))
        end
        if owner.detailed_trace then h.lesson_mapped_observation={index=index,layer=owner.sdk.to_int64(args[2]),source=source,diagnostic=d}end
        local side=owner:control_side();local s
        if not side then s=owner:input_snapshot();side=owner:control_side(s)end
        if side~=1 and side~=2 then return end
        local current=owner:native_device(side)
        local active=owner.mapped_api.get_layer:call(owner.mapped_api.manager)
        if current~=nil and index==current and active and owner.sdk.to_int64(args[2])==active:get_address()then
            s=s or owner:input_snapshot()
            h.lesson_mapped={side=side,device=index,layer=active:get_address(),diagnostic=d,source=source,snapshot=s}
        end
    end,function(ret)
        local h=storage();local target=h.lesson_mapped;h.lesson_mapped=nil
        local observation=h.lesson_mapped_observation;h.lesson_mapped_observation=nil
        if observation and Core.allowed(owner.adapter:context())then
            local d=observation.diagnostic;observation.diagnostic=nil
            observation.mask=uint(owner.sdk.to_int64(ret));d.last_native=observation;d.last_mask=observation.mask
        end
        if not target or owner.reading_native then return ret end
        local context=owner.adapter:context()
        if not Core.allowed(context)then owner:cancel('mode_disabled');return ret end
        local d=target.diagnostic;increment(d,'owned_calls')
        local raw=uint(owner.sdk.to_int64(ret));if raw==nil then return ret end
        d.last_mask=raw
        local s=target.snapshot;s.context=context
        if owner:native_device(target.side)~=target.device then owner:cancel('native_device_changed');return ret end
        local ingress=owner.last_ingress or{};owner.last_ingress=ingress
        ingress.mask=raw;ingress.player_index=target.side-1;ingress.device_index=target.device
        ingress.layer_address=target.layer;ingress.frame=s.frame;ingress.instance=s.battle_instance
        local pad=owner:hook_pad(s)
        owner:track_management(pad,ingress)
        if owner:suppressed(pad)then
            if target.source=='digital_array'and owner.management_drain then
                owner.management_drain.native_ingress_blocked=true
            end
            return owner.sdk.to_ptr(0)
        end
        local p=owner.pending
        if p and p.native and target.side==p.side then
            if not owner:valid(s,p.side)or s.segment_key~=p.segment or s.battle_instance~=p.instance
                or not U.finite(s.frame)or s.frame<p.frame or s.frame>p.deadline
                or target.device~=p.native.device_index or target.layer~=p.native.layer_address
                or not pad or pad.device~=p.device or p.device~=(owner.config.device or 1)
                or owner.reader.pad_object:get_address()~=p.pad_address then
                owner:cancel('first_input_context_changed');return ret
            end
            if s.paused then return owner.sdk.to_ptr(0)end
            if p.boundary=='player_input'then return ret end
            if not p.delivery_frame then
                p.delivery_frame=s.frame;p.delivered=true
                -- A paused snapshot may precede delivery by one tick. Allow
                -- four pipeline ticks from delivery, bounded at request + 5.
                -- Only the delivery frame below may merge the cached value.
                if p.boundary=='array_input'and p.expected_absolute then p.deadline=math.min(p.frame+5,s.frame+4)end
            end
            -- Multiple getter calls within the same native input frame see the
            -- same cached tap. Later frames never receive a second injection.
            if p.delivery_frame==s.frame then return owner.sdk.to_ptr(merge(raw,p.native_mask))end
        end
        return ret
    end)
    self.sdk.hook(digital,pre,post)
    -- Observe alternative native entry points without changing their return
    -- values. This reveals an inlined/public getter that the game never calls.
    local alternatives={{'digital_array','GetDigitalInput(app.BattleInputLayerParam[],System.Int32,System.Boolean)'},
        {'test_digital','TestDigitalInput(System.Int32)'}}
    for _,spec in ipairs(alternatives)do
        local method=layer_td:get_method(spec[2])or layer_td:get_method((spec[2]:gsub(',',', ')))
        if method then
            local key='lesson_mapped_probe_'..spec[1]
            local is_array=spec[1]=='digital_array'
            local diag={calls=0,native_calls=0,self_calls=0,owned_calls=0,indices={},last_mask=nil};owner.mapped_diagnostics.probes[spec[1]]=diag
            local a,b=self:hook(function(args)
                local h=storage();h[key]=nil
                if is_array then
                    h.match_request=nil
                    if owner.match and owner.match:owns_input(owner.sdk.to_int64(args[4])) then
                        h.match_request=owner.match:request(owner.sdk.to_int64(args[2]),owner.sdk.to_int64(args[4]))
                        h[key]='match'
                        return
                    end
                    h.lesson_mapped_source='digital_array'
                    pre({[2]=args[2],[3]=args[4],[4]=args[5]});return
                end
                if owner.reading_native or not Core.allowed(owner.adapter:context())then return end
                increment(diag,'calls');h[key]=true
            end,function(ret)
                if is_array then
                    local h=storage()
                    if h[key]=='match' then
                        local request=h.match_request
                        h[key]=nil;h.match_request=nil
                        if request and owner.match then
                            local value=owner.match:deliver(request,uint(owner.sdk.to_int64(ret)))
                            if value then return owner.sdk.to_ptr(value) end
                        end
                        return ret
                    end
                    return post(ret)
                end
                local h=storage();local observed=h[key];h[key]=nil
                if observed and Core.allowed(owner.adapter:context())then diag.last_mask=uint(owner.sdk.to_int64(ret))end
                return ret
            end)
            local ok,why=pcall(self.sdk.hook,method,a,b);diag.installed=ok
            if not ok then diag.error=tostring(why):sub(1,256)end
            if ok and spec[1]=='digital_array'then self.array_boundary=true end
        end
    end
    self.mapped_ready=true;self.player_boundary=true;self.mapped_diagnostics.installed=true;return true
end
function I:install(match_pad)
    if self.ready then return true end
    if self.attempted then return false end
    local pad=match_pad or self:read();local object=self.reader.pad_object
    local storage=self.thread and self.thread.get_hook_storage
    if not pad or not object or type(storage)~='function'then self.status='HID 或线程存储不可用';return false end
    self.attempted=true
    local good,why=pcall(function()
        local method=object:get_type_definition():get_method('get_Button')
        local input=self.sdk.find_type_definition('nBattle.cPlayer'):get_method('pl_input_sub')
        local player_field=self.sdk.find_type_definition('gBattle'):get_field('Player')
        assert(method and input,'输入交接接口不可用')
        local owner=self
        local hid_pre,hid_post=self:hook(function(args)
            local h=storage();h.lesson_hid=nil
            if owner.reading or owner.mapped_ready then return end
            if not Core.allowed(owner.adapter:context())then owner:cancel('mode_disabled');return end
            if owner.alive and not owner.reading and Core.allowed(owner.adapter:context())
                and owner.sdk.to_int64(args[2])==owner.reader.pad_object:get_address()then h.lesson_hid=true end
        end,function(ret)
            local h=storage();local target=h.lesson_hid;h.lesson_hid=nil
            if not target or not owner.alive or owner.reading or not Core.allowed(owner.adapter:context())then return ret end
            local raw=owner.sdk.to_int64(ret)
            if not mask(raw)then return ret end
            -- A management chord remains owned until fully released. Panel
            -- navigation is read by our reader, while ordinary game input sees 0.
            if owner.mapped_ready then return ret end -- physical getter is a reader only on the real input path
            if owner.consume or owner.panel or(owner.prompt and not owner.pending)then return owner.sdk.to_ptr(0)end
            local p=owner.pending
            if p then
                local s=owner:input_snapshot()
                if owner:valid(s,p.side)and s.segment_key==p.segment and s.battle_instance==p.instance
                    and s.frame<=p.deadline and p.device==(owner.config.device or 1)
                    and p.pad_address==owner.reader.pad_object:get_address()then
                    p.delivered=true;return owner.sdk.to_ptr(merge(raw,p.raw))
                end
                owner:cancel('first_input_context_changed')
            end
            return ret
        end)
        self.sdk.hook(method,hid_pre,hid_post)
        local input_pre,input_post=self:hook(function(args)
            local h=storage();h.lesson_player=nil
            if not owner.alive or not Core.allowed(owner.adapter:context())then return end
            if not owner.mapped_ready and not owner.pending and not owner.demo then return end
            if owner.config.enabled==false and not owner.pending and not owner.demo and not owner.panel
                and not owner.prompt and not owner.consume and not owner.management_draining then return end
            local sp=player_field:get_data(nil)
            for side=1,2 do local p=sp.mcPlayer[side-1]
                if p:get_address()==owner.sdk.to_int64(args[2])then
                    if owner.mapped_ready then
                        local d=owner.player_diagnostics;increment(d,'native_calls');increment(d.by_side,tostring(side))
                    end
                    local chosen=owner:control_side();local s
                    if not chosen then s=owner:input_snapshot();chosen=owner:control_side(s)end
                    if owner.mapped_ready and chosen~=side then return end
                    local target={side=side,object=p,snapshot=s or owner:input_snapshot()};h.lesson_player=target
                    if owner.detailed_trace then
                        target.before_absolute=uint(p:get_field('pl_input_new'));target.before_relative=uint(p:get_field('pl_sw_new'))
                    end
                    if owner.mapped_ready then
                        s=target.snapshot;target.mapped=owner:mapped_for_frame(side,s);target.pad=owner:hook_pad(s)
                        if owner:valid(s,side)then
                            owner:track_management(target.pad,target.mapped)
                            if owner:suppressed(target.pad)then
                                owner:player_write(p,0,0,'pre_isolation',target);target.pre_suppressed=true
                            end
                        end
                    end
                    break
                end
            end
        end,function(ret)
            local h=storage();local target=h.lesson_player;h.lesson_player=nil
            if not target or not owner.alive then return ret end
            local context=owner.adapter:context()
            if not Core.allowed(context)then owner:cancel('mode_disabled');return ret end
            local s=target.snapshot;s.context=context
            if not owner:valid(s,target.side)then owner:cancel('mode_or_control_changed');return ret end
            local a=uint(target.object:get_field('pl_input_new'));local b=uint(target.object:get_field('pl_sw_new'))
            local own=owner:control_side(s)==target.side
            local pad=target.pad
            if owner.mapped_ready and own then owner:drain_management(pad,target.mapped,a,b)end
            if owner.mapped_ready and own and(owner:suppressed(pad)or(s.paused and owner.prompt))then
                owner:player_write(target.object,0,0,'post_isolation',target)
            elseif owner.mapped_ready and own and not owner.pending and not owner.demo and not s.paused then
                owner:calibrate_sample(s,target.side,target.mapped,a,b)
            end
            local p=owner.pending
            if p and target.side==p.side and not s.paused then
                local native_context=s.segment_key==p.segment and s.battle_instance==p.instance and s.frame<=p.deadline
                if p.boundary=='player_input'or p.boundary=='array_input'then
                    local active=owner.mapped_api.get_layer:call(owner.mapped_api.manager)
                    native_context=native_context and owner:native_device(p.side)==p.native.device_index
                        and active and active:get_address()==p.native.layer_address
                        and pad and pad.device==p.device and p.device==(owner.config.device or 1)
                        and owner.reader.pad_object:get_address()==p.pad_address
                    -- The game naturally owns the pipeline. A cached Down must
                    -- not be inserted at f0 and arrive again naturally at f2.
                    local expected=p.expected_absolute
                    local observed=expected and a and b and U.has(a,expected)and U.has(b,p.expected_relative)
                    if native_context and not target.wrote and observed then
                        owner.last_handoff={side=p.side,frame=s.frame,absolute=a,relative=b,mapped=p.native_mask,
                            grade=p.delivery_frame and'native_pipeline_readback_observed'or'natural_readback_observed',
                            mapping_test_id=p.mapping_test_id,injected=p.delivery_frame~=nil,injected_frame=p.delivery_frame}
                        owner.pending=nil;owner.status='first_input_naturally_observed';owner.prompt=false
                    elseif not native_context then owner:cancel('first_input_context_changed')
                    elseif s.frame>=p.deadline then
                        owner.pending=nil;owner.status=expected and'first_input_not_observed'or'first_input_mapping_unverified'
                    end
                else
                local observed=not p.native or(a and U.has(a,p.native_mask))
                if p.delivered and observed and native_context then
                    owner.last_handoff={side=p.side,frame=s.frame,absolute=a,relative=b,mapped=p.native_mask,
                        injected_frame=p.delivery_frame,grade=p.native and'native_mapped_readback_observed'or'native_readback_not_certified'};owner.pending=nil;owner.status='first_input_delivered'
                    owner.prompt=false
                elseif s.frame>p.deadline then owner:cancel('first_input_handoff_not_observed')end
                end
            end
            if owner.demo then
                local a,b=owner.executor:input(s,target.side,false)
                if a~=nil and owner:valid({context=owner.adapter:context(),players=s.players},target.side)then
                    target.object:set_field('pl_input_new',a);target.object:set_field('pl_sw_new',b)
                end
                if not owner.executor.plan then owner.demo=false end
            end
            if owner.mapped_ready and owner.detailed_trace then
                local diag={side=target.side,frame=s.frame,mapped=target.mapped and target.mapped.mask,
                    before_absolute=target.before_absolute,before_relative=target.before_relative,
                    native_absolute=a,native_relative=b,pre_suppressed=target.pre_suppressed==true,
                    wrote=target.wrote==true,write_reason=target.write_reason,
                    written_absolute=target.written_absolute,written_relative=target.written_relative}
                owner.player_diagnostics.last=diag
                local d=owner.player_diagnostics;d.recent_cursor=(d.recent_cursor or 0)%60+1;d.recent[d.recent_cursor]=diag
            end
            return ret
        end)
        self.sdk.hook(input,input_pre,input_post)
        self:install_mapped(storage)
    end)
    self.ready=good;self.status=good and(self.mapped_ready and'原生映射输入交接已安装，待实机验收'or'仅 HID 辅助接口可用；训练需原生映射接口')or tostring(why)
    return good
end
function I:shutdown()self.alive=false;self:cancel('script_reset');self.panel=false;self.consume=false;self.prompt=false;self.management_draining=false;self.management_drain=nil end
M.merge=merge
return M
