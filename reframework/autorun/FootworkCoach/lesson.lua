-- Live lesson state. All timing is simulation time; no wall-clock combo timeout.
local Core=require('FootworkCoach/core')
local U=require('FootworkCoach/util')
local Contact=require('FootworkCoach/contact')
local M={};local L={};L.__index=L
local active={active=true,settling=true}
local current={await_pause=true,prompt=true,active=true,settling=true,needs_takeover=true,demonstrating=true}
local function selection(mode,topics)
    if mode~='coach'and mode~='practice'then return end
    if type(topics)~='table'then return end
    local out={};for k,v in pairs(topics)do if type(k)=='string'and v==true then out[k]=true end end
    if not next(out)then return end
    return{mode=mode,topics=out}
end
local function valid_options(point)
    if type(point)~='table'or type(point.id)~='string'or(point.side~=1 and point.side~=2)
        or type(point.options)~='table'or #point.options>32 then return false end
    if point.knowledge_options~=nil and(type(point.knowledge_options)~='table'or #point.knowledge_options>32)then return false end
    if #point.options==0 and(not point.knowledge_options or #point.knowledge_options==0)then return false end
    local ids={}
    for _,o in ipairs(point.options)do
        if type(o)~='table'or type(o.id)~='string'or ids[o.id]or type(o.steps)~='table'or #o.steps==0 or #o.steps>32 then return false end
        if o.knowledge_only==true or(type(o.feasibility)=='table'and(o.feasibility.status=='unknown'or o.feasibility.status=='unavailable'))then return false end
        ids[o.id]=true
        for _,step in ipairs(o.steps)do
            if type(step)~='table'or(type(step.actions)~='table'and type(step.movement)~='string'and type(step.contact)~='string')then return false end
        end
    end
    return true
end
function M.new()
    return setmetatable({phase='stopped',mode='practice',topics={},panel=false,records={},seen={},seen_order={},
        quiet=0,serial=0,actions={},matches={},input_mask=0},L)
end
function L:configure(mode,topics)
    local value=selection(mode,topics);if not value then return false,'至少勾选一项训练内容'end
    self.panel=false
    if current[self.phase]then self.pending=value;return true,'next_episode'end
    self.mode,self.topics=value.mode,value.topics;self.phase='observing';self.notice=nil;self.result=nil
    return true,'started'
end
function L:commit()
    if self.pending then self.mode,self.topics=self.pending.mode,self.pending.topics;self.pending=nil end
end
function L:cancel(reason,phase)
    self:commit();self.point=nil;self.actions={};self.matches={};self.route=nil;self.quiet=0
    self.phase=phase or'stopped';self.result=nil;self.resume_pending=nil;self.demo_finished=nil
    self.notice=reason and{kind='unknown',text=reason}or nil
end
function L:stop(reason)self:cancel(reason or'本次训练已停止','stopped');self.panel=false end
function L:offer(point,s)
    if self.phase~='observing'or not Core.allowed(s and s.context)or not s.players or s.paused~=false
        or type(point)~='table'or type(point.id)~='string'or not self.topics[point.topic]or self.seen[point.id]
        or not valid_options(point)then return false end
    self.point=U.copy(point);self.episode_key=s.segment_key;self.episode_instance=s.battle_instance
    self.side=point.side;self.actions={};self.matches={};self.route=nil;self.result=nil;self.notice=nil
    self.quiet=0;self.missed=false;self.serial=self.serial+1;self.first_input=nil;self.demo_finished=nil;self:reset_progress()
    self.seen[point.id]=true;self.seen_order[#self.seen_order+1]=point.id
    if #self.seen_order>128 then self.seen[table.remove(self.seen_order,1)]=nil end
    self.phase=s.context.mode==24 and not s.context.native_takeover_verified and self.mode=='practice'and'needs_takeover'or'await_pause'
    return true
end
function L:refresh_paused(point,s)
    if self.phase~='await_pause'or not self.point or not Core.allowed(s and s.context)or s.paused~=true
        or s.segment_key~=self.episode_key or s.battle_instance~=self.episode_instance
        or not valid_options(point)or point.id~=self.point.id or point.side~=self.side
        or point.topic~=self.point.topic then return false end
    local offered=self.point.offered_frame or self.point.frame
    self.point=U.copy(point);self.point.offered_frame=offered;self.point.pause_frame=s.frame
    self.point.source_frame=s.source_frame
    self.actions={};self.matches={};self.route=nil;self:reset_progress()
    return true
end
function L:pause_confirmed(mask)
    if self.phase~='await_pause'then return false end
    self.phase='prompt';self.input_mask=mask or 0
    if self.point and #self.point.options==0 then self.demo_finished=true end
    return true
end
function L:physical(mask,management,can_resume)
    if not U.finite(mask)or mask<0 or mask>4294967295 or mask%1~=0 then return false end
    local fresh=U.without(mask,self.input_mask);self.input_mask=mask
    if management or self.panel or self.phase~='prompt'or fresh==0 or not can_resume then return false end
    self.first_input={mask=mask,frame=self.frame,control=self.mode};self.resume_pending=true
    return true
end
function L:resumed()
    if self.phase~='prompt'or not self.resume_pending then return false end
    self.phase='active';self.resume_pending=nil;self.quiet=0;return true
end
local function accepts(step,event)
    if event.kind=='action'then return type(step.actions)=='table'and step.actions[tostring(event.action)]==true end
    if event.kind=='movement'then return step.movement==event.movement end
    if event.kind=='contact'then return step.contact==event.contact end
    return false
end
function L:event(event)
    if not active[self.phase]or not self.point or type(event)~='table'then return end
    if event.kind=='miss'then self.missed=true;self.notice={kind='miss',text=event.text or'后续没接上 · 本段继续，不暂停'};return end
    if event.kind=='contact'and event.contact~='block_received'then self.contact=Contact.merge(self.contact,event.contact)end
    local candidates={};local max_progress=0
    for i,o in ipairs(self.point.options)do
        local progress=self.progress and self.progress[i]or 0
        if progress>=0 then
            local step=o.steps[progress+1]
            if step and accepts(step,event)then
                progress=progress+1
                self.actions[#self.actions+1]={option=o.id,step=progress,frame=self.frame,kind=event.kind,action=event.action}
            elseif event.kind=='action'and step and step.actions and not(step.ignore_actions and step.ignore_actions[tostring(event.action)])then
                progress=-1
            end
        end
        self.progress=self.progress or{};self.progress[i]=progress
        if progress>0 then candidates[#candidates+1]={option=o,progress=progress};max_progress=math.max(max_progress,progress)end
    end
    self.matches=candidates;self.route=#candidates==1 and candidates[1].option or nil
    self.progress_count=max_progress
end
function L:finish()
    if not active[self.phase]then return false end
    local complete={};for _,m in ipairs(self.matches)do if m.progress==#m.option.steps then complete[#complete+1]=m.option.id end end
    self.result={topic=self.point.topic,mode=self.mode,side=self.side,complete=complete,missed=self.missed,
        contact=self.contact,grade='observation_only',frame=self.frame,source='live_observation',
        situation=U.copy(self.point.situation),offered_frame=self.point.offered_frame or self.point.frame,
        pause_frame=self.point.pause_frame,opponent_action=self.point.opponent_action,
        text=self.missed and'本段结束：后续漏接，下次继续练'or #complete>0 and'本段动作已完成，结果按实际接触记录'or'本段结束：保留实际选择，不凭按键判错'}
    self.records[#self.records+1]=U.copy(self.result);if #self.records>128 then table.remove(self.records,1)end
    self:commit();self.phase='observing';self.point=nil;self.route=nil;self.notice=nil;self.quiet=0
    return true
end
function L:observe(s,evidence)
    if not Core.allowed(s and s.context)then self:cancel(nil,'blocked');self.last_frame=nil;return end
    if type(s.players)~='table'or type(s.players[1])~='table'or type(s.players[2])~='table'or not U.finite(s.frame)then
        if current[self.phase]then self:cancel('观测字段缺失，本段不评分','observing')end
        self.last_frame=nil;return
    end
    local key=table.concat({tostring(s.segment_key),tostring(s.battle_instance),tostring(s.context.takeover_side),
        tostring(s.players[1].character),tostring(s.players[2].character),tostring(s.players[1].style),tostring(s.players[2].style)},':')
    if self.key~=key then
        if self.key and current[self.phase]then self:cancel('场景或控制方已变化，本段不评分','observing')end
        self.key=key;self.last_frame=nil;self.seen={};self.seen_order={}
    end
    if s.paused then return end
    if self.last_frame==s.frame then return end
    if self.last_frame and s.frame~=self.last_frame+1 then
        if current[self.phase]then self:cancel('观测不连续，本段不评分','observing')end
    end
    self.frame=s.frame;self.last_frame=s.frame
    if self.result and s.frame-self.result.frame>180 then self.result=nil end
    if not active[self.phase]or self.panel then return end
    for _,event in ipairs(evidence and evidence.events or{})do self:event(event)end
    -- Both fighters, any projectile/installed object and open follow-up windows
    -- must be accounted for by the game observer. Unknown is never neutral.
    if evidence and evidence.neutral==true and evidence.sequence_open==false then
        self.quiet=self.quiet+1;self.phase='settling'
        if self.quiet>=12 then self:finish()end
    else self.quiet=0;self.phase='active'end
end
function L:reset_progress()self.progress={};self.contact=nil;self.progress_count=0 end
function L:hud_visible()return self.phase~='blocked'and(self.point~=nil or self.result~=nil or self.notice~=nil)end
M.active=active
return M
