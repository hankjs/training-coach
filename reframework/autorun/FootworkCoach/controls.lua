-- RE Engine HID masks, not XInput masks or browser Gamepad indices.
local U = require("FootworkCoach/util")
local M = {hid = {up=1,down=2,left=4,right=8,a=32,b=128,x=64,y=16,lb=256,rb=1024,view=16384}}
local C = {}; C.__index = C
function M.resolve(native, confirmation, build, device)
    if native and native.active == true and U.single(native.mask) and
        build ~= "unverified" and build ~= "" and confirmation and
        confirmation.mask == native.mask and confirmation.build == build and confirmation.device == device then
        return native.mask, "Func"
    end
    return 16384, "View"
end
function M.normalize(mask)
    if not U.finite(mask)or mask<0 or mask>4294967295 or mask%1~=0 then return nil end
    local low=mask%65536
    for _,pair in ipairs({{1048576,1},{2097152,8},{4194304,2},{8388608,4}})do
        if U.has(mask,pair[1])and not U.has(low,pair[2])then low=low+pair[2]end
    end
    return low
end
function M.new() return setmetatable({previous=0,device=nil,modifier=nil,ready=false},C) end
function C:reset() self.previous,self.device,self.modifier,self.ready=0,nil,nil,false end
function C:update(mask, device, modifier, panel, allowed)
    if not allowed or not U.finite(mask) or not device then self:reset(); return {} end
    if self.device ~= device or self.modifier ~= modifier then
        self.previous,self.device,self.modifier,self.ready=mask,device,modifier,false; return {}
    end
    -- Require release on mode/device/binding changes; never fire a held chord.
    if not self.ready then self.previous=mask; if mask == 0 then self.ready=true end; return {} end
    local commands, held = {}, U.has(mask,modifier)
    local dirs = {{1,"toggle"},{2,"stop"},{4,"retry"},{8,"bookmark"}}
    local edge = function(bit) return U.has(mask,bit) and not U.has(self.previous,bit) end
    local direction_count=0; for _,v in ipairs(dirs) do if U.has(mask,v[1]) then direction_count=direction_count+1 end end
    if held and direction_count == 1 then
        -- Modifier pressed last counts as a chord edge too.
        for _,v in ipairs(dirs) do if U.has(mask,v[1]) and (edge(v[1]) or not U.has(self.previous,modifier)) then commands[1]=v[2] end end
    elseif panel and not held then
        local buttons={{1,"up"},{2,"down"},{4,"previous"},{8,"next"},{32,"confirm"},{128,"back"},
            {64,"demo"},{16,"human"},{256,"tab_left"},{1024,"tab_right"}}
        for _,v in ipairs(buttons) do if edge(v[1]) then commands[#commands+1]=v[2] end end
    end
    self.previous=mask; return commands
end
return M
