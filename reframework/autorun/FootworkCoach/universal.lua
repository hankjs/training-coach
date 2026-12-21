-- Mapping-independent retrospective observations. No inference that an unknown
-- action is idle, punishable, cancelable, walking or safe to react to.
local Core=require("FootworkCoach/core")
local U=require("FootworkCoach/util")
local Contact=require("FootworkCoach/contact")
local M={};local O={};O.__index=O
local function stats()return{frames=0,toward=0,away=0,stationary=0,reversals=0,
    guard_contacts=0,hit_contacts=0,ambiguous_damage=0,input_changes=0}end
function M.new(config)return setmetatable({config=config,records={},stats=stats(),serial=0},O)end
function O:clear(reason)self.previous=nil;self.guard=nil;self.direction=nil;self.reason=reason end
function O:record(kind,s,details)
    self.serial=self.serial+1
    self.records[#self.records+1]={id=self.serial,kind=kind,frame=s.frame,source_frame=s.source_frame,
        segment_key=s.segment_key,side=self.config.side,details=details,grade="observation_only",pure_reaction_time=false}
    if #self.records>128 then table.remove(self.records,1)end
end
function O:update(s)
    local side=self.config.side==2 and 2 or 1
    if not Core.allowed(s and s.context)or not s.players or s.paused~=false or not U.finite(s.frame)
        or not s.players[side]or not s.players[3-side]then self:clear("paused_or_unreadable");return end
    local me,other=s.players[side],s.players[3-side]
    local key=table.concat({tostring(s.segment_key),side,tostring(me.character),tostring(other.character),
        tostring(me.style),tostring(other.style),tostring(self.config.build_label),tostring(self.config.revision)},":")
    if self.key~=key then self:clear("new_segment");self.key=key;self.stats=stats()end
    local old=self.previous
    if old and s.frame==old.frame then return end
    if old and s.frame~=old.frame+1 then self:clear("frame_gap");old=nil end
    if old then
        local before=old.players[side];self.stats.frames=self.stats.frames+1
        local input_changed=U.finite(me.input_absolute)and U.finite(before.input_absolute)and me.input_absolute~=before.input_absolute
        if input_changed then self.stats.input_changes=self.stats.input_changes+1 end
        local contact=Contact.classify(me,before)
        if contact=="block"and U.finite(before.blockstun)and me.blockstun>before.blockstun then
            self.stats.guard_contacts=self.stats.guard_contacts+1
            self.guard={contact_frame=s.frame,opponent_action=other.action_id}
        elseif contact=="hit"then
            self.stats.hit_contacts=self.stats.hit_contacts+1
            if self.guard then self:record("guard_followed_by_hit",s,{opponent_action=other.action_id});self.guard=nil end
        elseif contact=="damage_unknown"then self.stats.ambiguous_damage=self.stats.ambiguous_damage+1 end
        local g=self.guard
        if g and not g.release and before.blockstun and before.blockstun>0 and me.blockstun==0 then g.release=s.frame end
        if g and g.release then
            if input_changed and not g.input then g.input=s.frame-g.release end
            if U.finite(me.action_id)and U.finite(before.action_id)and me.action_id~=before.action_id and not g.action then g.action=s.frame-g.release end
            if s.frame-g.release>=60 or(g.input and g.action)then
                self:record("post_guard",s,{opponent_action=g.opponent_action,
                    stun_release_frame=g.release,release_to_input_change=g.input,release_to_action_change=g.action,
                    note="从观察到防御硬直清零计时；不证明当时可行动，也不判定错过确反"})
                self.guard=nil
            end
        end
        if U.finite(me.x)and U.finite(before.x)and U.finite(other.x)and U.finite(before.y)
            and U.finite(me.y)and me.y<=0.08 and before.y<=0.08
            and me.hitstun==0 and me.blockstun==0 and me.hitstop==0
            and before.hitstun==0 and before.blockstun==0 and before.hitstop==0 then
            local dx=(me.x-before.x)*(other.x>=before.x and 1 or -1)
            -- Crossovers change the reference side; do not count them as an
            -- intentional reversal or teleport-sized space concession.
            if U.finite(old.players[3-side].x)
                and(other.x-me.x)*(old.players[3-side].x-before.x)>0 and math.abs(dx)<0.3 then
                local direction=math.abs(dx)<0.0001 and 0 or(dx>0 and 1 or -1)
                if direction==0 then self.stats.stationary=self.stats.stationary+1
                elseif direction==1 then self.stats.toward=self.stats.toward+dx
                else self.stats.away=self.stats.away-dx end
                if direction~=0 then
                    if self.direction and direction~=self.direction then self.stats.reversals=self.stats.reversals+1 end
                    self.direction=direction
                end
            else self.direction=nil end
        end
    end
    -- Keep only fields used above; geometry arrays are never copied per frame.
    self.previous={frame=s.frame,players={}}
    for i=1,2 do
        self.previous.players[i]={}
        for _,k in ipairs({"x","y","hitstun","blockstun","hitstop","hp","action_id","input_absolute"})do self.previous.players[i][k]=s.players[i][k]end
    end
end
function O:summary()
    local s=self.stats
    if s.frames==0 then return"通用回顾：等待连续播放；无需先登记动作"end
    return string.format("通用回顾 %d 帧 | 向对手位移 %.2f / 远离 %.2f / 换向 %d | 被防 %d / 受击 %d / 掉血待核对 %d",
        s.frames,s.toward,s.away,s.reversals,s.guard_contacts,s.hit_contacts,s.ambiguous_damage)
end
function O:details()
    local r=self.records[#self.records]
    if not r then return"仅记录水平位移与接触事实；移动攻击也会位移，不直接算走位失误"end
    if r.kind=="post_guard"then
        return"防御硬直清零后：输入变化 "..tostring(r.details.release_to_input_change or"未观察到")..
            " 帧 / 动作变化 "..tostring(r.details.release_to_action_change or"未观察到").." 帧；不是纯反应时间或确反评分"
    end
    return"防御后又观察到受击；需要回看后续投打、间隔与操作，不直接归因于反应慢"
end
function O:export()return{schema="footwork-coach.universal.v1",stats=U.copy(self.stats),records=U.copy(self.records),pure_reaction_time=false}end
return M
