-- Two Modern Ingrid target chains observed against standing Classic Ken.
-- D1 special-1797925000512-1 / 1797924983608-3 and
-- special-1797925035135-1 / 1797925017867-3 (delay 16, two trials each).
-- The ranges below are candidate bounds, not a guarantee of a second hit.
local U=require('FootworkCoach/util')
local Observer=require('FootworkCoach/lesson_observer')
local M={}
local standing={FOOTWORK=true,STAND=true,WALK=true}
local ken_standing_attack={[600]=true,[604]=true,[606]=true,[609]=true,[612]=true,[615]=true}

local function distance(me,other)
    if not me or not other or me.character~=32 or me.style~='modern'
        or other.character~=10 or other.style~='classic' or me.y~=0 or other.y~=0
        or not U.finite(me.hp) or me.hp<=0 or not U.finite(other.hp) or other.hp<=0
        or not U.finite(me.x) or not U.finite(other.x) or me.x==other.x
        or me.facing_right~=(me.x<other.x) or other.facing_right~=(other.x<me.x)
        or me.hitstun~=0 or me.blockstun~=0 or other.blockstun~=0 then return end
    return math.abs(other.x-me.x)
end

function M.candidates(me,other,window)
    local out={}
    local d=distance(me,other)
    if not d or not U.finite(window) or not Observer.free(me)
        or other.hitstun~=0 or other.hitstop~=0
        or not (standing[other.state_name] or other.state_name=='ATCK' and ken_standing_attack[other.action_id])
        then return out end
    -- 670 also reaches farther, but its follow-up was tested at 1.296301.
    if window>=9 and d<=1.296302 then
        out[1]={mask=136,action=670,startup=9,command='4+中',damage=1500,drive=0,sa=0,
            follow_mask=128,follow='中',first_damage=700,ingrid=true}
    end
    if window>=14 and d<=0.779302 then
        out[#out+1]={mask=264,action=674,startup=14,command='4+强',damage=1600,drive=0,sa=0,
            follow_mask=256,follow='强',first_damage=800,ingrid=true}
    end
    return out
end

-- Age starts at the first observed starter frame. Both follow-ups were read
-- at age 18. With +3 input latency, issue at 15, while hitstop is still live.
function M.confirm(route,me,other,age,contactAge,loss)
    local d=distance(me,other)
    if not d or not route or not route.ingrid or not U.finite(age) or age%1~=0 or age<0 or age>15
        or me.action_id~=route.action or me.state_name~='ATCK' then return 'drop' end
    local medium=route.action==670
    if not medium and route.action~=674 then return 'drop' end
    local hit=medium and 8 or 13
    if age<hit then
        if contactAge~=nil or me.action_frame~=age or me.hitstop~=0 then return 'drop' end
        return 'wait'
    end
    -- 674 locks Ken into 244 DAMAGE with zero hitstun. HP loss alone is
    -- ambiguous, so require the observed reaction and simultaneous freeze.
    if contactAge~=age-hit or not U.finite(loss) or loss<(medium and 700 or 800)
        or me.action_frame~=hit or not U.finite(me.hitstop) or me.hitstop<=0
        or not U.finite(other.hitstop) or other.hitstop<=0 or other.state_name~='DAMAGE'
        or other.action_id~=(medium and 205 or 244) or not U.finite(other.hitstun)
        or (medium and other.hitstun<=0 or not medium and other.hitstun~=0)
        or d>(medium and 0.906253 or 0.978729) then return 'drop' end
    return age==15 and 'fire' or 'wait'
end
return M
