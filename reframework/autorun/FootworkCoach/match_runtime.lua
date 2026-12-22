-- Live matches only. No training pause, restore, player writes or replay ownership.
local Adapter=require('FootworkCoach/adapter')
local Context=require('FootworkCoach/match_context')
local Controls=require('FootworkCoach/controls')
local Adviser=require('FootworkCoach/lesson_adviser')
local Observer=require('FootworkCoach/lesson_observer')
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
function Live:clear()
    self.last=nil;self.decision=nil;self.value=nil;self.display=nil
    self.policy:reset();self.adviser:reset()
end
function Live:stop()
    self.serial=self.serial+1
    self.active=nil;self.binding=nil;self.instance=nil;self.panel=false;self.armed=false;self.management=nil;self.command_mask=nil
    if self.adviser then self:clear() end
end
function Live:enable(kind)
    self:stop()
    if kind~='auto' and kind~='hint' then return false end
    local s=self.adapter:input_snapshot()
    local c=s.context
    if not Context.valid(c) or not s.players or not s.battle_instance or s.paused or
        (kind=='auto' and (not self.r.input.array_boundary or not self.r.input.ready)) then return false end
    self.binding=c;self.instance=s.battle_instance;self.active=kind
    local pack=self.r.knowledge.pack
    self.adviser=Adviser.new(self.r.config,pack,pack and pack.commands)
    self.adviser:set_profiles(self.r.profiles):set_routes(self.r.routes)
    self:clear()
    return true
end
function Live:observe(s)
    local c=s.context
    if not self.active or not Context.same(c,self.binding) then self:stop();return end
    if not s.players or s.paused then self:clear();return end
    local me=s.players[c.side]
    if s.battle_instance~=self.instance or me.character~=c.character or me.style~=c.style
        or s.players[3-c.side].character~=c.opponent then self:stop();return end
    if self.last and self.last.segment_key==s.segment_key and self.last.source_frame==s.source_frame then
        return self.value
    end
    if self.last and (self.last.segment_key~=s.segment_key or s.source_frame~=self.last.source_frame+1) then
        self:clear()
    end
    local topics=self.r.config.topics
    local point=self.adviser:update(s,c.side,topics,true)
    -- Neutral distance contracts compare two positions. An immediate generic
    -- attack would occupy the very frame on which that comparison is ready.
    local profiles=self.r.profiles
    local warmup=not self.last and not point and topics.spacing and profiles and profiles.current
        and Observer.free(me) and Observer.free(s.players[3-c.side])
        and next(profiles:current(s,c.side).neutral or {})~=nil
    local decision
    if warmup then
        decision={relative_mask=0,topic='spacing',command='停步',reason='核对双方移动与本机距离记录'}
    else decision=self.policy:decide(s,c.side,topics,point) end
    self.last=s;self.decision=decision
    self.value=decision and M.digital(decision.relative_mask,me.facing_right,me.style) or nil
    if decision then self.display={row=decision,frame=s.frame,right=me.facing_right} end
    if self.on_sample then self.on_sample(s,decision,c,point) end
    return self.value
end
local function shortcut(mask)
    return U.has(mask,16384) and (mask%16==1 or mask%16==2)
end
function Live:owns_input(device)
    if device and self.listening and device==self.listening.device and not self.panel then
        -- Input can precede the application tick. Reserve only a recognized
        -- chord on the bound local pad, never a plain direction.
        local pad=self.r.input.reader:pad(self.adapter)
        if not pad then self:stop();return false end
        self.released=pad.raw_mask==0
        if shortcut(pad.mask) then
            self.management=self.listening;self.command_mask=pad.mask;self.released=false
        elseif self.management and pad.mask~=0 and U.without(pad.mask,self.command_mask or 0)~=0 then
            self:stop();return false
        end
    end
    return self.active=='auto' or self.management~=nil
end
function Live:request(layer,device)
    local c=self.adapter:context()
    if not Context.same(c,self.management or self.binding) then self:stop();return end
    if device~=c.device then return end
    local input=self.r.input
    local api=input.mapped_api
    local active=api.get_layer:call(api.manager)
    if not active or active:get_address()~=layer or input:native_device(c.side)~=device then
        self:stop();return
    end
    return {serial=self.serial,layer=layer,device=device}
end
function Live:deliver(request,raw)
    if not self:owns_input() or request.serial~=self.serial then return end
    if not self:request(request.layer,request.device) then return end
    if self.management then
        if not self.panel and self.released then
            if raw~=0 then self:stop();return end
            self.management=nil;self.armed=true
        end
        return 0
    end
    if not self.armed then self.armed=raw==0;return end
    if raw~=0 and self.active=='auto' then self:stop();return end
    local value=self:observe(self.adapter:snapshot())
    if self.active=='auto' and value and value~=0 and request.serial==self.serial
        and self:request(request.layer,request.device) then return value end
end
function Live:tick()
    local r=self.r
    local c=self.adapter:context()
    self.listening=nil
    if not Context.valid(c) or not r.alive then
        if self.active or self.management then self:stop() end
        self.controls:reset();self.selection=nil;return
    end
    if (self.active or self.management) and not Context.same(self.management or self.binding,c) then
        self:stop();self.controls:reset()
    end
    local input=r.input
    input.reader.device=c.device
    local pad=input.reader:pad(self.adapter)
    if not pad then self:stop();self.controls:reset();return end
    if not input.ready then input:install(pad) end
    self.listening=c
    self.released=pad.raw_mask==0
    if not input.ready and self.released and not self.panel then self.management=nil end
    if not self.panel and self.management and not shortcut(pad.mask) and pad.mask~=0
        and U.without(pad.mask,self.command_mask or 0)~=0 then self:stop() end
    for _,command in ipairs(self.controls:update(pad.mask,pad.device,16384,self.panel,true)) do
        if command=='stop' or command=='back' then self:stop()
        elseif command=='toggle' then
            local open=not self.panel;self:stop();self.panel=open;self.selection='hint'
        elseif self.panel then
            if command=='previous' or command=='next' or command=='up' or command=='down' then
                self.selection=self.selection=='hint' and 'auto' or 'hint'
            elseif command=='confirm' then self:enable(self.selection) end
        end
        if command=='toggle' or command=='stop' or self.panel or command=='confirm' or command=='back' then
            self.management=c;self.command_mask=pad.mask
        end
    end
    if self.active=='hint' then self:observe(self.adapter:snapshot()) end
    if self.active=='auto' and not input.ready then self:stop() end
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
        ui:window('SF6 Match Coach',{w*.075,h*.155},{w*.56,h*.42},1+2+4+8+16+32+128+256+512+4096+8192+65536+131072,function()
            if self.panel then
                ui:hud_text(self.selection=='auto' and '  实战提示    > 自动操作' or '> 实战提示      自动操作')
                ui:hud_text('方向切换   A 开始   B 关闭')
            else
                ui:hud_text((self.active=='auto' and '自动操作' or '实战提示')..'  '..c.side..'P   View + ↓ 停止')
                local d=self.display
                if d and self.last and self.last.frame-d.frame<=24 then
                    if ui.icon_font then local Icons=require('FootworkCoach/input_icons');Icons.paint(ui,Icons.command(d.row.command,d.right))
                    else ui:hud_text(d.row.command) end
                    ui:hud_text(d.row.reason)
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
