-- Record only inputs that have already occurred, never future dummy/replay data.
local Core=require("FootworkCoach/core")
local Executor=require("FootworkCoach/executor")
local U=require("FootworkCoach/util")
local M={};local R={};R.__index=R
function M.key(build,p,topic,index) return table.concat({build,tostring(p.character),p.style,topic,tostring(index)},":") end
function M.new() return setmetatable({status="idle"},R) end
function R:cancel(reason) self.status=reason or "cancelled";self.anchor=nil;self.steps=nil end
function R:arm(s,side,build)
    self:cancel("not_armed")
    if not Executor.writable(s and s.context) or not s.paused or not s.players or
        (side~=1 and side~=2) or(s.context.mode==24 and s.context.takeover_side~=side) or not build or build=="unverified" or build=="" then return false end
    if not s.players[side].character or not s.players[side].input_relative then return false end
    self.anchor=U.copy(s);self.side=side;self.build=build;self.last=s.frame;self.steps={};self.total=0;self.status="waiting_resume";return true
end
function R:update(s)
    if not self.anchor then return end
    if not Executor.writable(s and s.context) or(s.context.mode==24 and s.context.takeover_side~=self.side) or not s.players or s.segment_key~=self.anchor.segment_key then self:cancel("context_changed");return end
    if s.paused or s.frame==self.last then return end
    if s.frame~=self.last+1 then self:cancel("simulation_gap");return end
    local mask=s.players[self.side].input_relative
    if not U.finite(mask) or mask<0 or mask>65535 or mask%1~=0 then self:cancel("input_unknown");return end
    self.last=s.frame;self.total=self.total+1;self.status="recording"
    local step=self.steps[#self.steps]
    if step and step.relative_mask==mask then step.frames=step.frames+1
    else self.steps[#self.steps+1]={relative_mask=mask,frames=1} end
    if self.total>=300 then self.status="captured";self.anchor=nil end
end
function R:finish()
    if not self.steps or self.total==0 then return nil end
    local p=self.anchor and self.anchor.players[self.side]
    -- Keep metadata separately before clearing the live capture.
    local result={steps=U.copy(self.steps),source="locally_recorded_engine_inputs",build=self.build,
        frames=self.total,runtime_physics_verified=false}
    self.anchor=nil;self.status="captured";return result
end
return M
