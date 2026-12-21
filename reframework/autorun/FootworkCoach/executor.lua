-- Simulation-input executor, never OS keys. Strictly local training only.
-- Mask/field references: MIT SF6_Tools SharedHooks.lua, fixed revision in notices.
local Core=require("FootworkCoach/core")
local U=require("FootworkCoach/util")
local M={}; local E={}; E.__index=E
function M.writable(c)
    return Core.allowed(c) and ((c.mode==2 and c.training_verified==true) or
        (c.mode==24 and c.native_takeover_verified==true and (c.takeover_side==1 or c.takeover_side==2)))
end
function M.new() return setmetatable({status="idle",serial=0},E) end
function M.validate(plan)
    if type(plan)~="table" or type(plan.steps)~="table" or #plan.steps==0 or #plan.steps>600 then return false end
    local count=0
    for k in pairs(plan.steps)do
        if not U.finite(k)or k%1~=0 or k<1 or k>#plan.steps then return false end
        count=count+1
    end
    if count~=#plan.steps then return false end
    local total=0
    for _,s in ipairs(plan.steps) do
        if type(s)~='table'or not U.finite(s.frames) or s.frames%1~=0 or s.frames<1 or s.frames>600 then return false end
        if s.relative_mask~=nil then
            if not U.finite(s.relative_mask) or s.relative_mask<0 or s.relative_mask>65535 or s.relative_mask%1~=0 then return false end
        elseif s.dir~="neutral" and s.dir~="forward" and s.dir~="back" and s.dir~="down" and s.dir~="down_back" then return false end
        if not U.finite(s.buttons or 0) or (s.buttons or 0)<0 or (s.buttons or 0)>65520 or (s.buttons or 0)%16~=0 then return false end
        total=total+s.frames
    end
    return total<=1800
end
function M.masks(step, facing_right)
    if type(step)~='table'or type(facing_right)~="boolean" then return nil end
    if step.relative_mask~=nil then
        local r=step.relative_mask;local a=U.without(r,12)
        if U.has(r,4) then a=a+(facing_right and 8 or 4) end
        if U.has(r,8) then a=a+(facing_right and 4 or 8) end
        return a,r
    end
    local d=step.dir; local absolute,relative=0,0
    if d=="forward" then absolute=facing_right and 8 or 4;relative=4
    elseif d=="back" then absolute=facing_right and 4 or 8;relative=8
    elseif d=="down" then absolute=2;relative=2
    elseif d=="down_back" then absolute=(facing_right and 4 or 8)+2;relative=10 end
    return absolute+(step.buttons or 0),relative+(step.buttons or 0)
end
function E:cancel(reason) self.plan=nil; self.cached=nil; self.status=reason or "cancelled"; self.serial=self.serial+1 end
function E:arm(plan,side,s,permission)
    self:cancel("not_armed")
    if not M.writable(s and s.context) or not s.players or not s.paused then return false,"pause_local_training_first" end
    if permission~=true or (side~=1 and side~=2) then return false,"side_not_confirmed" end
    if type(s.players[side])~='table'then return false,'player_snapshot_missing'end
    if s.context.mode==24 and s.context.takeover_side~=side then return false,"native_takeover_side_mismatch"end
    if not M.validate(plan) then return false,"invalid_plan" end
    if type(s.players[side].facing_right)~="boolean" then return false,"facing_unknown" end
    self.plan=U.copy(plan);self.side=side;self.segment=s.segment_key;self.frame=s.frame
    self.instance=s.battle_instance
    self.step,self.offset,self.elapsed=1,0,0;self.status="waiting_resume";self.cached=nil
    return true
end
function E:input(s,side,human_override)
    if not self.plan then return nil end
    if not M.writable(s and s.context) or not s.players or s.segment_key~=self.segment or s.battle_instance~=self.instance then self:cancel("context_or_anchor_changed");return nil end
    if s.context.mode==24 and s.context.takeover_side~=self.side then self:cancel("native_takeover_side_changed");return nil end
    if human_override then self:cancel("human_override");return nil end
    if side~=self.side or s.paused then return nil end
    if type(s.players[side])~='table'then self:cancel('player_snapshot_missing');return nil end
    if s.frame==self.frame then return self.cached and self.cached[1],self.cached and self.cached[2] end
    if s.frame~=self.frame+1 then self:cancel("simulation_gap");return nil end
    self.frame=s.frame
    if self.step>#self.plan.steps then self:cancel("completed");return nil end
    local a,b=M.masks(self.plan.steps[self.step],s.players[side].facing_right)
    if not a then self:cancel("facing_unknown");return nil end
    self.cached={a,b};self.offset=self.offset+1;self.elapsed=self.elapsed+1;self.status="running"
    if self.offset>=self.plan.steps[self.step].frames then self.step=self.step+1;self.offset=0 end
    return a,b
end
return M
