-- Native restore/takeover is never inferred from selecting 1P/2P in this UI.
local U=require("FootworkCoach/util")
local Core=require("FootworkCoach/core")
local Executor=require("FootworkCoach/executor")
local Contact=require("FootworkCoach/contact")
local M={};local S={};S.__index=S
local keys={"character","style","x","y","hp","drive","super","action_id","action_frame","facing_right","hitstun","blockstun","hitstop"}
function M.same_observed(a,b)
    if type(a)~='table'or type(b)~='table'or type(a.context)~='table'or type(b.context)~='table'
        or type(a.players)~='table'or type(b.players)~='table'or a.round~=b.round or a.source_frame~=b.source_frame then return false end
    if a.battle_instance~=b.battle_instance then return false end
    if not Core.allowed(a.context) or not Core.allowed(b.context) or a.context.mode~=b.context.mode then return false end
    for i=1,2 do
        if type(a.players[i])~='table'or type(b.players[i])~='table'then return false end
        for _,k in ipairs(keys) do
        local x,y=a.players[i][k],b.players[i][k]
        if type(x)=="number" and type(y)=="number" then if math.abs(x-y)>0.00001 then return false end
        elseif x~=y then return false end
        end
    end
    return true -- observed fields only, NOT a complete rollback-state proof
end
function M.new() return setmetatable({state="observe",points={},attempts={},serial=0,token=0,selected=1,option=1,tab=1,open=true},S) end
function S:stop(reason) self.token=self.token+1;self.state="observe";self.pending=nil;self.reason=reason;self.control_confirmed=nil end
function S:bookmark(s,event)
    if not Core.allowed(s and s.context) or not s.players then return false end
    self.serial=self.serial+1
    local p={id=self.serial,event=U.copy(event),snapshot=U.copy(s),side=self.side or 1,kind=event and event.module or "spacing",label=event and event.text or "手动书签"}
    self.points[#self.points+1]=p;if #self.points>80 then table.remove(self.points,1) end
    self.selected=#self.points;return true
end
function S:prepare(kind,s,side)
    if not Core.allowed(s and s.context) or not s.players or not s.paused then return false,"请先使用游戏原生暂停" end
    self.token=self.token+1;self.kind=kind;self.side=side;self.pending=U.copy(s);self.control_confirmed=nil
    self.restore_evidence=nil
    self.state=s.context.mode==24 and not Executor.writable(s.context) and "native_takeover" or "ready"
    self.reason=self.state=="native_takeover" and "请在原生回放菜单接管所选玩家；识别为本地训练前不写输入" or "核对当前局面与游戏实际控制方，再开始"
    return true
end
function S:confirm_control(side,s)
    if self.state~="ready" or not s.paused or not Executor.writable(s.context) or side~=self.side then return false end
    if s.context.mode==24 and s.context.takeover_side~=side then return false end
    if not M.same_observed(self.pending,s) then self:stop("anchor_changed");return false end
    self.control_confirmed=side;return true
end
function S:tick(s)
    if not Core.allowed(s and s.context) then self:stop("mode_disabled");return end
    if self.state=="native_takeover" and Executor.writable(s.context) and s.players and s.paused then
        -- This is a new manual native anchor, not claimed as restored replay state.
        self.pending=U.copy(s);self.state="ready";self.reason="原生进入本地训练；请重新核对起点及实际控制方"
    elseif self.state=="ready" and (not s.paused or not M.same_observed(self.pending,s)) then self:stop("anchor_changed") end
end
function S:start(s)
    if self.state~="ready" or self.control_confirmed~=self.side or not M.same_observed(self.pending,s) or not s.paused or not Executor.writable(s.context) then return false end
    self.state="waiting_resume";self.start_snapshot=U.copy(s);self.last=U.copy(s);self.samples=0;self.first_response=nil;self.contact=nil
    return true
end
function S:sample(s)
    if self.state~="waiting_resume" and self.state~="running" then return end
    if not Core.allowed(s.context) or not s.players or s.segment_key~=self.start_snapshot.segment_key then self:stop("attempt_interrupted");return end
    if s.paused then return end
    if s.frame==self.last.frame then return end
    if s.frame~=self.last.frame+1 then self:stop("simulation_gap");return end
    self.state="running";self.samples=self.samples+1
    local a,b=s.players[self.side],s.players[3-self.side]
    if not self.first_response and U.finite(a.input_absolute) and U.finite(self.start_snapshot.players[self.side].input_absolute) and
        a.input_absolute~=self.start_snapshot.players[self.side].input_absolute then self.first_response=self.samples end
    self.contact=Contact.merge(self.contact,Contact.classify(b,self.last.players[3-self.side]))
    self.last=U.copy(s)
    if self.samples>=120 then self:finish("time_limit") end
end
function S:finish(reason)
    if self.state~="running" and self.state~="waiting_resume" then return false end
    local a,b=self.start_snapshot.players[self.side],self.last.players[self.side]
    local result={kind=self.kind,side=self.side,frames=self.samples,input_change_after_frames=self.first_response,
        contact=self.contact or "none_observed",hp_change=a.hp and b.hp and b.hp-a.hp,
        opponent_hp_change=self.start_snapshot.players[3-self.side].hp and self.last.players[3-self.side].hp and
            self.last.players[3-self.side].hp-self.start_snapshot.players[3-self.side].hp,
        drive_change=a.drive and b.drive and b.drive-a.drive,
        distance_change=math.abs(b.x-self.last.players[3-self.side].x)-math.abs(a.x-self.start_snapshot.players[3-self.side].x),
        reason=reason,grade="observation_only",anchor=self.restore_evidence or "native_paused_observed",pure_reaction_time=false}
    self.attempts[#self.attempts+1]=result;if #self.attempts>100 then table.remove(self.attempts,1) end
    self.result=result;self.state="result";self.control_confirmed=nil;return true
end
function S:retry()
    self.token=self.token+1;self.control_confirmed=nil;self.state="restore_required"
    self.reason="正在请求游戏原生恢复；接口或历史不可用时，请用游戏菜单定位并重新准备"
end
return M
