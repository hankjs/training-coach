-- Health loss alone is ambiguous (chip, recoverable damage, poison, armor).
-- Use observed stun evidence before labeling a contact as a landed strike.
local U=require("FootworkCoach/util")
local M={}
function M.classify(p,old)
    if not p or not old then return nil end
    local loss=U.finite(p.hp)and U.finite(old.hp)and p.hp<old.hp
    local hit=U.finite(p.hitstun)and U.finite(old.hitstun)and p.hitstun>old.hitstun
    local block=U.finite(p.blockstun)and U.finite(old.blockstun)and p.blockstun>old.blockstun
    if hit and block then return"damage_unknown"end
    if hit and p.blockstun==0 then return"hit"end
    if block and p.hitstun==0 then return"block"end
    if loss then
        if p.blockstun and p.blockstun>0 and p.hitstun==0 then return"block"end
        if p.hitstun and p.hitstun>0 and p.blockstun==0 then return"hit"end
        return"damage_unknown"
    end
end
function M.merge(a,b)
    if not b then return a end
    if not a then return b end
    if a=="hit_and_block"or(a=="hit"and b=="block")or(a=="block"and b=="hit")then return"hit_and_block"end
    if a=="damage_unknown"then return b end
    return a
end
return M
