-- Live matches only. No training pause, restore, player writes or replay ownership.
local Adapter=require('FootworkCoach/adapter')
local Context=require('FootworkCoach/match_context')
local Controls=require('FootworkCoach/controls')
local State=require('FootworkCoach/match_state')
local Policy=require('FootworkCoach/match_policy')
local Executor=require('FootworkCoach/executor')
local U=require('FootworkCoach/util')
local M={};local Live={};Live.__index=Live

-- BattleInputLayer precedes the translation into player input fields.
local buttons={[16]=16,[32]=32,[64]=512,[128]=64,[256]=128,[512]=2048}
function M.digital(mask,right,style)
    if mask==4096 and style=='modern' and type(right)=='boolean' then return 256 end
    if not U.finite(mask) or mask<0 or mask>=1024 or mask%1~=0 or type(right)~='boolean'
        or mask%4==3 or mask%16>=12 then return end
    local absolute=Executor.masks({relative_mask=mask},right)
    if style~='classic' and style~='modern' then return end
    local out=absolute%16
    for flag,button in pairs(buttons) do if U.has(absolute,flag) then out=out+button end end
    return out
end

function M.new(runtime,adapter)
    return setmetatable({r=runtime,adapter=adapter,controls=Controls.new(),policy=Policy.new(),serial=0},Live)
end
function Live:clear_attack_history()
    self.attack_history=nil;self.history_sequence=nil;self.current_attack=nil
    self.display_fresh=nil;self.history_clock=nil
end
function Live:clear()
    self.seed=nil;self.last=nil;self.decision=nil;self.value=nil;self.display=nil
    self:clear_attack_history()
    self.suppressed=nil;self.topic_enabled=nil
    self.policy:reset()
    if self.state then self.state:reset() end
end
function Live:stop()
    self.serial=self.serial+1
    self.active=nil;self.binding=nil;self.instance=nil;self.panel=false;self.armed=false;self.management=nil;self.command_mask=nil
    self.listening=nil;self.released=nil;self.selection=nil;self.opponent_style=nil;self.state=nil
    self.observed_since_tick=nil;self.menu_held=nil
    self:clear()
end
local function uint(value)
    return U.finite(value) and value>=0 and value<=4294967295 and value%1==0
end
local function input_ready(r)
    return r.alive~=false and r.input.alive~=false and r.input.array_boundary==true
        and r.input.ready==true and r.input.mapped_ready~=false
end
local function valid_snapshot(s,c)
    local me=s.players and s.players[c.side]
    local other=s.players and s.players[3-c.side]
    return me and other and s.battle_instance and s.battle_instance~=0 and s.build_label==c.build
        and me.character==c.character and me.style==c.style and other.character==c.opponent
        and (other.style=='classic' or other.style=='modern') and U.finite(s.frame) and U.finite(s.source_frame)
        and U.finite(s.round) and type(s.segment_key)=='string' and type(s.paused)=='boolean'
end
local function enable(self,kind)
    self:stop()
    if kind~='auto' and kind~='hint' then return false end
    local s=self.adapter:input_snapshot()
    local c=s.context
    if self.r.alive==false or not Context.valid(c) or not valid_snapshot(s,c) or s.paused or
        (kind=='auto' and not input_ready(self.r)) then return false end
    self.binding=c;self.instance=s.battle_instance;self.active=kind
    self.opponent_style=s.players[3-c.side].style
    self.state=State.new(self.r,s,c.side)
    self:clear()
    self.seed=s
    self.observed_since_tick=true
    if self.r.input.reader then self.listening=c end
    return true
end
local function same_tick(a,b)
    return a and b and a.segment_key==b.segment_key and a.round==b.round and a.stage==b.stage and a.source_frame==b.source_frame
end
local function same_scene(a,b)
    if a.battle_instance~=b.battle_instance or a.round~=b.round or a.stage~=b.stage then return false end
    if a.segment_key==b.segment_key then return true end
    -- Adapter appends its clock epoch to a stable mode/round/fighters/stage key.
    local base=a.segment_key:match('^(.*):%d+$')
    return base~=nil and base==b.segment_key:match('^(.*):%d+$')
end
local function history_continues(a,b)
    if not same_scene(a,b) then return false end
    local delta=b.source_frame-a.source_frame
    if delta>1 then return true end
    return delta>=0 and a.segment_key==b.segment_key and b.frame==a.frame+delta
end
function Live:mark_history_clock(s)
    local old=self.history_clock
    if same_tick(old,s) and old.frame==s.frame and old.battle_instance==s.battle_instance then return end
    if old and not history_continues(old,s) then self:clear_attack_history() end
    self.display_fresh=nil
    self.history_clock={battle_instance=s.battle_instance,round=s.round,stage=s.stage,
        segment_key=s.segment_key,source_frame=s.source_frame,frame=s.frame}
end
-- Native heavy-data tables are immutable for a cache generation. The common
-- case compares their references; a fresh observation compares every field.
local function same_evidence(a,b)
    if a==b then return true end
    if type(a)~='table' or type(b)~='table' then return false end
    for k,v in pairs(a)do if not same_evidence(v,b[k]) then return false end end
    for k in pairs(b)do if a[k]==nil then return false end end
    return true
end
local function same_player(a,b)
    for _,key in ipairs({'facing_right','action_id','action_frame','state_name','x','y','hitstop','hitstun','blockstun','input_relative','hp','drive','super'})do
        if a[key]~=b[key] then return false end
    end
    return same_evidence(a.boxes,b.boxes)
end
local function topic_enabled(topics,decision)
    return topics==nil or topics[decision.topic]==true
end
function Live:suppress(s)
    self:clear();self.suppressed=s
end
function Live:check_snapshot(s,why)
    local c=s.context
    if not self.active or not Context.same(c,self.binding) or self.r.alive==false
        or self.active=='auto' and not input_ready(self.r) then self:stop();return end
    if not s.players and s.paused and type(why)=='string' and why:match('round_not_active$') then
        self:clear();return
    end
    if not valid_snapshot(s,c) or s.battle_instance~=self.instance
        or s.players[3-c.side].style~=self.opponent_style then self:stop();return end
    if s.paused then
        self:suppress(s);return
    end
    return c
end
local function attack_input(mask,me)
    -- Digital accepts the six Classic buttons (including combined DI),
    -- Modern attack/SP buttons and the dedicated Modern DI mask.
    return U.finite(mask) and mask>=16 and M.digital(mask,me.facing_right,me.style)~=nil
end
local function throw_tech(decision)
    return type(decision.profile_id)=='string' and decision.profile_id:match('^throw%-tech%-')~=nil
end
function Live:remember_attack(decision,me,frame)
    local sequence=self.policy.sequence
    if sequence and sequence==self.history_sequence then return end
    self.history_sequence=sequence
    self.current_attack=nil
    if not decision or throw_tech(decision) then return end
    local attack=attack_input(decision.relative_mask,me)
    if sequence and not attack then
        for _,step in ipairs(sequence.plan.steps)do
            local _,mask=Executor.masks(step,me.facing_right)
            if attack_input(mask,me) then attack=true;break end
        end
    end
    if not attack then return end
    local record={command=decision.command,right=me.facing_right,frame=frame}
    self.attack_history=self.attack_history or {}
    table.insert(self.attack_history,1,record)
    self.attack_history[4]=nil
    self.current_attack=record
end
function Live:observe(s,why)
    local c=self:check_snapshot(s,why)
    if not c then return end
    if same_tick(self.suppressed,s) then return end
    self.suppressed=nil
    self:mark_history_clock(s)
    local me=s.players[c.side]
    local topics=self.r.config.topics
    if same_tick(self.last,s) then
        if self.last.frame~=s.frame or not same_player(self.last.players[c.side],me)
            or not same_player(self.last.players[3-c.side],s.players[3-c.side])
            or not same_evidence(self.last.objects,s.objects)
            or self.decision and self.topic_enabled~=topic_enabled(topics,self.decision) then
            self:suppress(s);return
        end
        return self.value
    end
    if self.last and (self.last.segment_key~=s.segment_key or self.last.round~=s.round or self.last.stage~=s.stage
        or self.last.frame+1~=s.frame or s.source_frame~=self.last.source_frame+1) then
        -- A forward sampling gap invalidates policy/geometry evidence. Only
        -- retain the recorded display strings when the match scene is stable.
        local history=s.source_frame>self.last.source_frame+1 and history_continues(self.last,s) and self.attack_history
        self:clear()
        self.attack_history=history or nil
        self:mark_history_clock(s)
    end
    -- Enabling already took a snapshot. Use its position only if contiguous.
    -- Missing history must never consume a movement or attack frame.
    local seed=self.seed
    self.seed=nil
    if seed and (seed.segment_key~=s.segment_key or seed.round~=s.round or seed.frame+1~=s.frame
        or seed.source_frame+1~=s.source_frame or seed.players[c.side].character~=me.character
        or seed.players[c.side].style~=me.style or seed.players[3-c.side].character~=c.opponent
        or seed.players[3-c.side].style~=s.players[3-c.side].style)then seed=nil end
    local point=self.state:sample(s,c.side,topics,self.last or seed,self.policy.sequence)
    local decision=self.policy:decide(s,c.side,topics,point,self.active=='hint')
    self.last=s;self.decision=decision
    self.value=decision and M.digital(decision.relative_mask,me.facing_right,me.style) or nil
    self.topic_enabled=decision and topic_enabled(topics,decision)
    if decision then self.display={row=decision,frame=s.frame,right=me.facing_right} end
    self.display_fresh=decision~=nil
    self:remember_attack(decision,me,s.frame)
    if self.on_sample then self.on_sample(s,decision,c,point) end
    return self.value
end
local function shortcut(mask)
    return mask==16385 or mask==16386
end
function Live:read_pad(c)
    local reader=self.r.input.reader
    reader.device=c.device
    local pad=reader:pad(self.adapter)
    if pad and pad.device==c.device+1 and uint(pad.raw_mask) and Controls.normalize(pad.raw_mask)==pad.mask then return pad end
end
function Live:menu_input(pad)
    -- Start alone is the native pause-menu key. Preserve its input, invalidate
    -- in-flight callbacks and sample the current clock once on the press edge.
    if pad.raw_mask~=32768 then self.menu_held=nil;return false end
    if not self.menu_held then
        self.menu_held=true;self.serial=self.serial+1
        self.management=nil;self.command_mask=nil
        if self.active then
            local s,why=self.adapter:input_snapshot()
            if self:check_snapshot(s,why) then self:suppress(s) end
            self.observed_since_tick=self.active~=nil
        end
    end
    return true
end
function Live:input_available()
    if self.r.alive==false or self.r.input.alive==false then self:stop();return false end
    if input_ready(self.r) then return true end
    if self.active=='auto' then self:stop()
    else self.management=nil;self.command_mask=nil end
    return false
end
function Live:owns_input(device)
    if not self:input_available() then return false end
    if device and self.listening and device==self.listening.device and not self.panel then
        -- Input can precede the application tick. Reserve only a recognized
        -- chord on the bound local pad, never a plain direction.
        local c=self.listening
        local pad=self:read_pad(c)
        if not pad then self:stop();return false end
        self.released=pad.raw_mask==0
        if self:menu_input(pad) then return false end
        if shortcut(pad.mask) and self.controls.ready and self.controls.device==pad.device then
            if self.active then self:stop();self.listening=c end
            self.management=c;self.command_mask=pad.mask;self.released=false
        elseif pad.raw_mask~=0 and (self.management and (pad.mask==0 or U.without(pad.mask,self.command_mask or 0)~=0)
            or self.active=='auto' and not self.management) then
            self:stop();return false
        end
    end
    return not self.menu_held and (self.active=='auto' or self.management~=nil)
end
function Live:request(layer,device)
    if not self:owns_input() then return end
    local c=self.adapter:context()
    if not Context.same(c,self.management or self.binding) then self:stop();return end
    if device~=c.device then return end
    local input=self.r.input
    local api=input.mapped_api
    local active=api.get_layer:call(api.manager)
    if not layer or layer==0 or not active or active:get_address()~=layer or input:native_device(c.side)~=device then
        self:stop();return
    end
    return {serial=self.serial,layer=layer,device=device}
end
function Live:deliver(request,raw)
    if not request or request.serial~=self.serial or not self:owns_input() then return end
    if not uint(raw) then self:stop();return end
    if not self:request(request.layer,request.device) then return end
    if self.management then
        if not self.panel and self.released then
            if raw~=0 then self:stop();return end
            self.management=nil;self.armed=true
        end
        return 0
    end
    if raw~=0 and self.active=='auto' then self:stop();return end
    if not self.armed then self.armed=true;return end
    self.observed_since_tick=true
    local value=self:observe(self.adapter:snapshot())
    if self.active=='auto' and value and value~=0 and request.serial==self.serial
        and self:request(request.layer,request.device) then return value end
end
function Live:tick()
    local r=self.r
    local c=self.adapter:context()
    self.listening=nil
    if not Context.valid(c) or not r.alive or r.input.alive==false then
        if self.active or self.management or self.panel then self:stop() end
        self.controls:reset();self.selection=nil;return
    end
    if (self.active or self.management) and not Context.same(self.management or self.binding,c) then
        self:stop();self.controls:reset()
    end
    local input=r.input
    if self.active=='auto' and not input_ready(r) then self:stop() end
    local pad=self:read_pad(c)
    if not pad then self:stop();self.controls:reset();return end
    if not input.ready then input:install(pad) end
    self.listening=c
    self.released=pad.raw_mask==0
    local menu=not self.panel and self:menu_input(pad)
    if not input.ready and self.released and not self.panel then self.management=nil end
    if not self.panel and not menu and not shortcut(pad.mask) and pad.raw_mask~=0 then
        if self.management and (pad.mask==0 or U.without(pad.mask,self.command_mask or 0)~=0)
            or self.active=='auto' and not self.management then self:stop() end
    end
    for _,command in ipairs(self.controls:update(pad.mask,pad.device,16384,self.panel,true)) do
        if (command=='toggle' or command=='stop') and not shortcut(pad.mask) then break end
        if command=='stop' or command=='back' then self:stop()
        elseif command=='toggle' then
            local open=not self.panel;self:stop();self.panel=open;self.selection='hint'
        elseif self.panel then
            if command=='previous' or command=='next' or command=='up' or command=='down' then
                self.selection=self.selection=='hint' and 'auto' or 'hint'
            -- Let the enclosing tick handle an activation exception before
            -- setting management for the normally consumed confirm key.
            elseif command=='confirm' then enable(self,self.selection) end
        end
        if command=='toggle' or command=='stop' or self.panel or command=='confirm' or command=='back' then
            self.management=c;self.command_mask=pad.mask
        end
    end
    if self.active=='hint' then self:observe(self.adapter:snapshot()) end
    -- A pause can begin after the preceding array callback, so even an
    -- observed tick must check the current native pause bits. Read the full
    -- light lifecycle state only without observation or when paused.
    if self.active=='auto' then
        local paused=false
        if self.observed_since_tick and r.pause then
            local _,bits=r.pause:manager()
            paused=bits~=64 and bits~=2112
        end
        if not self.observed_since_tick or not r.pause or paused then
            local s,why=self.adapter:input_snapshot()
            if self:check_snapshot(s,why) then
                if paused or self.menu_held then self:suppress(s)
                else self:mark_history_clock(s) end
            end
        end
    end
    self.observed_since_tick=nil
    self.listening=c
end

-- Native reads and decision callbacks can fail while a mapped-input callback is
-- in flight. Invalidate its serial and clear ownership before returning control.
local function protected(method,fallback)
    return function(self,...)
        local ok,value=pcall(method,self,...)
        if ok then return value end
        self:stop();self.controls:reset()
        local log=self.r.api and self.r.api.log
        if log and log.error then pcall(log.error,'实战教练已停止：'..tostring(value)) end
        return fallback
    end
end
Live.enable=protected(enable,false)
Live.observe=protected(Live.observe)
Live.owns_input=protected(Live.owns_input,false)
Live.request=protected(Live.request)
Live.deliver=protected(Live.deliver)
Live.tick=protected(Live.tick)

local function paint_command(ui,prefix,command,right,suffix,width)
    local Icons=ui.icon_font and require('FootworkCoach/input_icons')
    local label=Icons and Icons.command(command,right) or command
    for _,line in ipairs(U.wrap(prefix..label..suffix,width))do
        if Icons then Icons.paint(ui,line) else ui:hud_text(line) end
    end
end
function Live:draw()
    if not self.active and not self.panel then return end
    local c=self.adapter:context()
    if not Context.valid(c) or self.active and not Context.same(c,self.binding) then return end
    local ui=self.r.ui;local g=ui.gui
    ui:font()
    if ui.font_handle then g.push_font(ui.font_handle) end
    local ok,err=pcall(function()
        local size=g.get_display_size();local w,h=size.x or size[1],size.y or size[2]
        local width=math.max(16,math.floor((w*.56-24)/13))
        local height=self.panel and h*.42 or math.max(h*.42,math.min(h*.62,280))
        ui:window('SF6 Match Coach',{w*.075,h*.155},{w*.56,height},1+2+4+8+16+32+128+256+512+4096+8192+65536+131072,function()
            if self.panel then
                ui:hud_text(self.selection=='auto' and '  实战提示    > 自动操作' or '> 实战提示      自动操作')
                ui:hud_text('方向切换   A 开始   B 关闭')
            else
                ui:hud_text((self.active=='auto' and '自动操作' or '实战提示')..'  '..c.side..'P   View + ↓ 停止')
                local d=self.display
                local current=self.display_fresh and d and self.last and self.last.frame==d.frame and d.row==self.decision
                if current and not self.current_attack then
                    local prefix=throw_tech(d.row) and '当前：拆投 ' or '当前：'
                    paint_command(ui,prefix,d.row.command,d.right,'  / 最近提示',width)
                elseif current then ui:hud_text('最近提示')
                else ui:hud_text('当前：-  / 最近提示') end
                for i=1,3 do
                    local record=self.attack_history and self.attack_history[i]
                    if record then
                        local suffix=current and record==self.current_attack and '  当前' or ''
                        paint_command(ui,i..'. ',record.command,record.right,suffix,width)
                    else ui:hud_text(i..'. -') end
                end
                if current then
                    for _,line in ipairs(U.wrap(d.row.reason,width))do ui:hud_text(line) end
                end
            end
        end)
    end)
    if ui.font_handle then g.pop_font() end
    if not ok then error(err) end
end
function M.attach(r)
    local adapter=Adapter.new(r.api.sdk,r.config)
    adapter.context=Context.context
    local live=M.new(r,adapter)
    r.match=live;r.input.match=live
end
return M
