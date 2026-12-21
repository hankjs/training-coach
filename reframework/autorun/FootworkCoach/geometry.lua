-- Collision field layout/classification adapted from MIT LabMonsterCapture,
-- be9a86f9037b4ee14d28e0036ec45bbdc4802871 (see THIRD_PARTY_NOTICES).
-- Keep every rectangle: union bounds can falsely bridge empty gaps.
local U = require("FootworkCoach/util")
local M = {}
local function try(fn) local ok,v=pcall(fn); if ok then return v end end
local function flag(r,k) return try(function() return tonumber(tostring(r[k])) end) end
local function declared(r,k) return try(function() return r:get_field(k) ~= nil end) == true end
function M.read(p)
    local items=try(function() return p.mpActParam.Collision.Infos._items end)
    if not items then return nil end
    local out={strike={},hurt={},other={},errors=0,complete=true,source="collision_infos"}
    local count=0
    local ok=pcall(function()
        for _,r in pairs(items) do
            count=count+1; if count>128 then out.complete=false; break end
            if r then
                local good=pcall(function()
                    local x,y,sx,sy=r.OffsetX.v/6553600,r.OffsetY.v/6553600,r.SizeX.v/6553600,r.SizeY.v/6553600
                    assert(U.finite(x) and U.finite(y) and U.finite(sx) and U.finite(sy))
                    if sx<=0 or sy<=0 then return end
                    local t,kind=flag(r,"TypeFlag"),"other"
                    if declared(r,"HitPos") and t and t>0 then kind="strike"
                    elseif declared(r,"HitNo") and t and U.has(t,1) and flag(r,"Type")~=1 and flag(r,"Type")~=2 then kind="hurt" end
                    out[kind][#out[kind]+1]={left=x-sx,right=x+sx,bottom=y-sy,top=y+sy,type_flag=t}
                end)
                if not good then out.errors=out.errors+1; out.complete=false end
            end
        end
    end)
    if not ok then return nil end
    return out
end
function M.compare(attack, target)
    if not attack or not target or not attack.complete or not target.complete then return {known=false,reason="boxes_unavailable"} end
    if #attack.strike==0 or #target.hurt==0 then return {known=false,reason="no_strike_or_vulnerable_hurt"} end
    local best,any_vertical=math.huge,false
    for _,a in ipairs(attack.strike) do for _,b in ipairs(target.hurt) do
        if a.top>=b.bottom and b.top>=a.bottom then
            any_vertical=true
            local gap=math.max(0,b.left-a.right,a.left-b.right)
            best=math.min(best,gap)
            if gap==0 then return {known=true,overlap=true,horizontal_gap=0,reason="geometric_overlap_only"} end
        end
    end end
    return {known=true,overlap=false,horizontal_gap=any_vertical and best or nil,
        reason=any_vertical and "horizontal_gap" or "vertical_separation"}
end
return M
