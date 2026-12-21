-- Same-anchor branch coordinator. Results are measurements, never matchup guarantees.
local U=require("FootworkCoach/util")
local Executor=require("FootworkCoach/executor")
local M={};local B={};B.__index=B
function M.new()return setmetatable({state="idle",rows={}},B)end
function B:begin(anchor,side,candidates,confirmed)
    self:cancel("new_comparison")
    if not anchor or not anchor.paused or not Executor.writable(anchor.context) or not anchor.battle_instance or
        (side~=1 and side~=2)or confirmed~=side or(anchor.context.mode==24 and anchor.context.takeover_side~=side)then return false,"confirmed_native_anchor_required"end
    if type(candidates)~="table"or #candidates<2 or #candidates>12 then return false,"at_least_two_executable_options_required"end
    for _,c in ipairs(candidates)do if not Executor.validate(c.plan)then return false,"invalid_comparison_plan"end end
    self.anchor=U.copy(anchor);self.side=side;self.candidates=U.copy(candidates);self.rows={};self.index=1;self.state="running"
    return true
end
function B:active()return self.state=="running"or self.state=="restoring"end
function B:current()return self.candidates and self.candidates[self.index]end
function B:complete(result)
    if self.state~="running"or not result then return false end
    if result.reason~="time_limit"or result.frames~=120 then self:cancel(result.reason or"incomplete_branch");return false end
    self.rows[#self.rows+1]={option=self:current().option,name=self:current().name,result=U.copy(result),
        same_anchor=true,one_trial_only=true,guaranteed_counter=false}
    if self.index<#self.candidates then self.index=self.index+1;self.state="restoring";return "restore"end
    self.state="result";return "result"
end
function B:restored(snapshot)
    if self.state~="restoring"or not snapshot or not Executor.writable(snapshot.context)or not require("FootworkCoach/session").same_observed(self.anchor,snapshot)then self:cancel("comparison_anchor_not_verified");return false end
    self.state="running";return true
end
function B:cancel(reason)self.state="idle";self.reason=reason;self.anchor,self.candidates=nil,nil end
function B:summary()
    local lines={}
    for _,row in ipairs(self.rows)do local r=row.result
        local contact=U.contact_label(r.contact)
        lines[#lines+1]=row.name.."："..contact.."，自身血量 "..tostring(r.hp_change).."，对方血量 "..tostring(r.opponent_hp_change).."，Drive "..tostring(r.drive_change).."，距离 "..tostring(r.distance_change)
    end
    if #lines>0 then lines[#lines+1]="每项只有一次分支观测，不代表必胜或胜率"end
    return table.concat(lines," / ")
end
return M
