-- Same-point, multi-option demonstrations use only native snapshot restoration
-- and the simulation-input interface. A source recipe is an input attempt; its
-- outcome never grants a verified matchup counter or proves full state equality.
local U=require('FootworkCoach/util')
local Core=require('FootworkCoach/core')
local Executor=require('FootworkCoach/executor')
local Session=require('FootworkCoach/session')
local Contact=require('FootworkCoach/contact')
local Observer=require('FootworkCoach/lesson_observer')
local M={};local D={};D.__index=D
local active={waiting_resume=true,running=true,waiting_restore_pause=true,restoring=true}
local function integer(v)return U.finite(v)and v%1==0 end
local function delta(a,b)return U.finite(a)and U.finite(b)and b-a or nil end
local function distance(s,side)
    local a,b=s.players[side],s.players[3-side]
    return U.finite(a.x)and U.finite(b.x)and math.abs(a.x-b.x)or nil
end
local function same_battle(a,b)
    if not a or not b or not a.players or not b.players or not a.context or not b.context
        or not Core.allowed(b.context)or a.battle_instance==nil or a.battle_instance~=b.battle_instance
        or a.context.mode~=b.context.mode or a.round~=b.round then return false end
    for i=1,2 do
        if type(a.players[i])~='table'or type(b.players[i])~='table'or a.players[i].character~=b.players[i].character
            or a.players[i].style~=b.players[i].style then return false end
    end
    return true
end
local function matches(step,event)
    if not step or not event then return false end
    if event.kind=='action'and type(step.actions)=='table'then return step.actions[tostring(event.action)]==true end
    if event.kind=='movement'and step.movement then return step.movement==event.movement end
    if event.kind=='contact'and step.contact then return step.contact==event.contact end
    return false
end
function M.new(dependencies)
    assert(dependencies and dependencies.input and dependencies.restore and dependencies.pause,'demo_dependencies_required')
    return setmetatable({input=dependencies.input,restore=dependencies.restore,pause=dependencies.pause,
        build_label=dependencies.build_label,status='idle',records={},skipped={},observer=Observer.new()},D)
end
function D:is_active()return active[self.status]==true end
function D:eligible(option,s,side,point)
    if type(option)=='table'then
        if option.knowledge_only==true then return false,'knowledge_only_option'end
        local feasibility=type(option.feasibility)=='table'and option.feasibility.status
        if feasibility=='unknown'or feasibility=='unavailable'then return false,'feasibility_'..feasibility end
    end
    local plan=type(option)=='table'and option.plan
    if not Executor.validate(plan)then return false,'no_compiled_input_recipe'end
    local me=s.players[side]
    if point.own_character~=nil and point.own_character~=me.character then return false,'point_character_mismatch'end
    if plan.character~=nil and plan.character~=me.character then return false,'recipe_character_mismatch'end
    if plan.own_character~=nil and plan.own_character~=me.character then return false,'recipe_character_mismatch'end
    if plan.style~=nil and plan.style~=me.style then return false,'recipe_style_mismatch'end
    if plan.build~=nil and plan.build~=self.build_label then return false,'recipe_build_mismatch'end
    if me.style~='classic'and me.style~='modern'and plan.source~='basic_movement'then return false,'control_style_unknown'end
    if me.style=='modern'and plan.source=='notation_reference'then return false,'classic_notation_on_modern'end
    if type(plan.source)~='string'or #plan.source==0 or #plan.source>128 then return false,'recipe_source_missing'end
    return true
end
function D:release_owned()
    for _,owner in ipairs({'demo_transition','demo_result','restored_anchor'})do self.pause:release(owner)end
end
function D:cancel(reason)
    local was_active=self:is_active()
    if was_active and self.attempt then self:record(reason or'cancelled',false)end
    self.input:cancel(reason or'demo_cancelled');self.input.prompt=false
    self.restore:cancel(reason or'demo_cancelled');self:release_owned()
    self.observer:reset();self.attempt=nil;self.status='cancelled';self.reason=reason or'cancelled'
    self.notice=self.reason=='human_override'and'检测到你的操作，演示已停止并交还控制'
        or'演示已取消：'..tostring(self.reason)
end
function D:fail(reason)
    self:cancel(reason);self.status='failed';self.notice='演示已停止：'..tostring(reason)..'；本次不算对策验证'
    return false,reason
end
function D:begin(point,s,side)
    if self:is_active()or self.status=='completed'then self:cancel('new_demonstration')end
    self.records={};self.skipped={};self.routes={};self.index=1;self.reason=nil
    if not Executor.writable(s and s.context)then
        self.status='unavailable';self.reason=Core.allowed(s and s.context)and'takeover_required'or'mode_disabled'
        self.notice='当前没有本地输入控制；需先进入原生接管再演示'
        return false,self.reason
    end
    if not s.paused or type(s.players)~='table'or not integer(s.frame)or s.battle_instance==nil
        or(side~=1 and side~=2)or type(s.players[1])~='table'or type(s.players[2])~='table'then
        self.status='unavailable';self.reason='pause_local_training_first';return false,self.reason
    end
    if s.context.mode==24 and s.context.takeover_side~=side then
        self.status='unavailable';self.reason='native_takeover_side_mismatch';return false,self.reason
    end
    if type(point)~='table'or type(point.options)~='table'or #point.options>32 then
        self.status='unavailable';self.reason='invalid_lesson_point';return false,self.reason
    end
    for _,option in ipairs(point.options)do
        if type(option)~='table'then
            self.status='unavailable';self.reason='invalid_lesson_option';return false,self.reason
        end
        local ok,why=self:eligible(option,s,side,point)
        if ok then self.routes[#self.routes+1]=U.copy(option)
        else self.skipped[#self.skipped+1]={id=option.id,reason=why}end
    end
    if #self.routes==0 then
        self.status='unavailable';self.reason='no_compilable_options'
        self.notice='本点暂无可执行输入配方；可看全部知识选项并亲自练习'
        return false,self.reason
    end
    self.anchor=U.copy(s);self.point=U.copy(point);self.side=side
    -- A new native capture is required for each lesson point. The restorer is
    -- dedicated to this demonstration session, never the game's saved slot.
    self.restore:forget_anchor()
    local good,ok,why=pcall(self.restore.capture,self.restore,s)
    if not good or not ok then return self:fail(good and why or ok)end
    self.restore_evidence='native_snapshot_observed_readback'
    return self:launch(s)
end
function D:launch(s)
    if not same_battle(self.anchor,s)or not s.paused or not Session.same_observed(self.anchor,s)then
        return self:fail('restored_anchor_not_observed')
    end
    if not Executor.writable(s.context)or(s.context.mode==24 and s.context.takeover_side~=self.side)then
        return self:fail('control_side_changed')
    end
    local option=self.routes[self.index]
    local good,ok,why=pcall(self.input.arm,self.input,option.plan,s,self.side)
    if not good or not ok then return self:fail(good and why or ok)end
    self.option=option;self.attempt={first=U.copy(s),last=U.copy(s),frames=0,neutral_frames=0,expected_step=1,
        losses={},own_losses={},actions={},action_seen={},contact=nil,received=nil,first_action_after_frames=nil}
    self.observer:reset()
    local baseline=U.copy(s);baseline.paused=false;self.observer:sample(baseline,self.side,self.point)
    self.status='waiting_resume';self.notice='演示 '..self.index..' / '..#self.routes..'：'..tostring(option.command or option.title or option.id)
        ..'（来源配方试演，结果仅作观察）'
    self.input.prompt=false
    -- These leases belong to this point/demo only. An open control panel or an
    -- unrelated owner keeps the game paused until that owner releases it.
    self.pause.resume_replay=true
    self.pause:release('lesson');self:release_owned()
    return true
end
function D:record(reason,complete)
    local a=self.attempt;if not a then return end
    local first,last=a.first,a.last;local side=self.side
    local result={option_id=self.option.id,title=self.option.title,command=self.option.command,
        source=self.option.plan.source,source_certainty=self.option.certainty or'conditional_reference',
        recipe_runtime_verified=self.option.plan.runtime_verified==true,
        grade='observation_only',counter_verified=false,complete=complete==true,reason=reason,
        anchor_evidence=self.restore_evidence,full_state_equality_proven=false,
        expected_steps_observed=a.expected_step-1,expected_step_count=#(self.option.steps or{}),
        expected_route_observed=type(self.option.steps)=='table'and #self.option.steps>0 and a.expected_step>#self.option.steps or false,
        frames=a.frames,first_action_after_frames=a.first_action_after_frames,actions=U.copy(a.actions),
        contact=a.contact or'none_observed',received=a.received or'none_observed',
        own_hp_losses=U.copy(a.own_losses),own_losses_truncated=a.own_truncated==true,
        own_hp_change=delta(first.players[side].hp,last.players[side].hp),
        profile_id=self.option.feasibility and self.option.feasibility.profile_id,
        expected_losses=self.option.feasibility and self.option.feasibility.observed_hits,
        opponent_hp_losses=U.copy(a.losses),losses_truncated=a.truncated==true,
        initial_distance=distance(first,side),target_action=first.players[3-side].action_id,
        target_frame=first.players[3-side].action_frame,opponent_character=first.players[3-side].character,
        opponent_hp_change=delta(first.players[3-side].hp,last.players[3-side].hp),
        drive_change=delta(first.players[side].drive,last.players[side].drive),
        distance_change=delta(distance(first,side),distance(last,side))}
    self.records[#self.records+1]=result;self.result=result;self.attempt=nil
end
function D:request_restore(s,final)
    self.input:cancel('demo_attempt_finished')
    local held,why=self.pause:acquire('demo_transition')
    if not held then return self:fail(why or'demo_pause_unavailable')end
    self.final_restore=final==true
    -- requestPause is asynchronous in the game. Acquiring another pause lease
    -- before the native bit arrives correctly fails its ownership check.
    -- Wait for a fresh, genuinely paused readback before asking Restore to load.
    self.status='waiting_restore_pause';self.restore_pause_ticks=0
    self.notice='本段结束，正在等待原生暂停后恢复同点'
    return true
end
function D:restore_when_paused(s)
    self.restore_pause_ticks=(self.restore_pause_ticks or 0)+1
    if not s.paused or not self.pause:confirmed()then
        if self.restore_pause_ticks>600 then return self:fail('demo_transition_pause_not_confirmed')end
        return true
    end
    local good,ok,reason=pcall(self.restore.request,self.restore,self.anchor,s)
    if not good or not ok then return self:fail(good and reason or ok)end
    self.status='restoring';self.notice=self.final_restore and'演示结束，正在恢复原暂停点' or'正在恢复同一暂停点，准备演示下一方案'
    return true
end
function D:tick(s,observation,control)
    if not self:is_active()then return self.status end
    if not same_battle(self.anchor,s)then self:cancel('context_changed');return self.status end
    if control and control.human_override==true then self:cancel('human_override');return self.status end
    if self.status=='waiting_restore_pause'then
        if not Executor.writable(s.context)or(s.context.mode==24 and s.context.takeover_side~=self.side)then
            self:cancel('control_side_changed');return self.status
        end
        self:restore_when_paused(s);return self.status
    end
    if self.status=='restoring'then
        local good,status=pcall(self.restore.tick,self.restore,s)
        if not good then self:fail(status);return self.status end
        if status=='verified'then
            local restored=self.restore.result or s
            if not restored.paused or not Session.same_observed(self.anchor,restored)then
                self:fail('restored_anchor_not_observed');return self.status
            end
            if not Executor.writable(restored.context)or(restored.context.mode==24 and restored.context.takeover_side~=self.side)then
                self:fail('control_side_changed');return self.status
            end
            if self.final_restore then
                local held,why=self.pause:acquire('demo_result')
                if not held then self:fail(why or'demo_pause_unavailable');return self.status end
                self.pause:release('demo_transition');self.pause:release('restored_anchor')
                self.status='completed';self.notice='已在同一暂停点试演 '..#self.records..' 个方案；结果仅作观察，现已回到起点'
            else self.index=self.index+1;self:launch(restored)end
        elseif status~='waiting_native'and status~='verifying_pause'and status~='verifying_snapshot'then self:fail(status)end
        return self.status
    end
    if not Executor.writable(s.context)or(s.context.mode==24 and s.context.takeover_side~=self.side)then
        self:cancel('control_side_changed');return self.status
    end
    local a=self.attempt
    if s.segment_key~=a.first.segment_key then self:cancel('segment_changed');return self.status end
    if s.paused then return self.status end
    if s.frame==a.last.frame then return self.status end
    if not integer(s.frame)or s.frame~=a.last.frame+1 then self:cancel('simulation_gap');return self.status end
    self.status='running';a.frames=a.frames+1
    local me,before=s.players[self.side],a.last.players[self.side]
    if me.action_id~=before.action_id or(U.finite(me.action_frame)and U.finite(before.action_frame)and me.action_frame<before.action_frame)then
        if not Observer.free(me)then
            if not a.first_action_after_frames then a.first_action_after_frames=a.frames end
            if not a.action_seen[tostring(me.action_id)]and #a.actions<64 then
                a.actions[#a.actions+1]=me.action_id;a.action_seen[tostring(me.action_id)]=true
            end
        end
    end
    local other,previous=s.players[3-self.side],a.last.players[3-self.side]
    local measured_hit=false
    local kind=Contact.classify(other,previous)
    -- Training can restore HP before the episode ends. Preserve each loss
    -- independently of the net change and without treating chip as a hit.
    if U.finite(other.hp)and U.finite(previous.hp)and other.hp<previous.hp then
        -- Some training knockdowns have no stun counter. Only identify the
        -- exact locally measured first response, never infer a cancel window.
        local f=self.option.feasibility
        local r=f and f.reaction
        if kind=='damage_unknown'and r and f.applicable and f.runtime_verified and s.context.mode==2
            and #a.losses==0 and a.frames==f.needed_frames and me.action_id==f.reaction_move
            and f.observed_hits and previous.hp-other.hp==f.observed_hits[1]
            and other.action_id==r[1]and other.hitstop==r[2]and me.hitstop==r[3]
            and other.state_name=='DAMAGE'and other.blockstun==0 and other.hitstun==0
            and s.objects and s.objects.known and s.objects.count==0 then
            kind='hit';measured_hit=true
        end
        if #a.losses<64 then
            a.losses[#a.losses+1]={elapsed=a.frames,amount=previous.hp-other.hp,contact=kind,
                action=me.action_id,action_frame=me.action_frame,target_action=other.action_id,
                target_state=other.state_name,hitstun=other.hitstun,hitstop=other.hitstop,blockstun=other.blockstun}
        else a.truncated=true end
    end
    a.contact=Contact.merge(a.contact,kind)
    local received=Contact.classify(me,before)
    if U.finite(me.hp)and U.finite(before.hp)and me.hp<before.hp then
        if #a.own_losses<64 then
            a.own_losses[#a.own_losses+1]={elapsed=a.frames,amount=before.hp-me.hp,contact=received,
                action=other.action_id,action_frame=other.action_frame,target_action=me.action_id,
                target_state=me.state_name,hitstun=me.hitstun,hitstop=me.hitstop,blockstun=me.blockstun}
        else a.own_truncated=true end
    end
    a.received=Contact.merge(a.received,received)
    a.last=U.copy(s)
    local sample=observation or self.observer:sample(s,self.side,self.point)
    for _,event in ipairs(sample.events or{})do
        if event.kind=='contact' and event.contact=='hit'then measured_hit=false end
        if matches((self.option.steps or{})[a.expected_step],event)then a.expected_step=a.expected_step+1 end
    end
    -- The generic observer cannot recognize a zero-stun knockdown. Only
    -- consume a pending hit after this recipe's exact measured reaction.
    if measured_hit and matches((self.option.steps or{})[a.expected_step],{kind='contact',contact='hit'})then
        a.expected_step=a.expected_step+1
    end
    if self.input.demo~=true and not(self.input.executor and self.input.executor.plan)then
        local status=self.input.executor and self.input.executor.status
        if status and status~='completed'and status~='idle'then self:fail('execution_'..tostring(status));return self.status end
        if sample.neutral==true and sample.sequence_open==false then a.neutral_frames=a.neutral_frames+1 else a.neutral_frames=0 end
        if sample.boundary_reason then self.notice=sample.boundary_reason..'；不会截断本段，请结束后再继续'end
        if a.neutral_frames>=12 then
            self:record('neutral_after_recipe',true);self:request_restore(s,self.index>=#self.routes)
        end
    else a.neutral_frames=0 end
    return self.status
end
function D:release_result()
    if self.status~='completed'then return false end
    self.pause.resume_replay=true;self:release_owned();self.status='idle';return true
end
return M
