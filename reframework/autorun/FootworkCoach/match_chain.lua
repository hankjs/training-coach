-- Rank short, grounded punish routes. No source input stream is executed.
local U=require('FootworkCoach/util')
local Normals=require('FootworkCoach/match_normals')
local Ingrid=require('FootworkCoach/match_ingrid_chain')
local Commands=require('FootworkCoach/lesson_commands')
local priors=require('FootworkCoach/match_tradeoff_data')
local windows=require('FootworkCoach/match_window_data')
local M={}
function M.window(other,topic,fallback)
    local roster=windows[other.character]
    local style=roster and roster[other.style]
    local row=style and style[other.action_id]
    local frame=other.action_frame
    if not row then return fallback or 0 end
    if not U.finite(frame) or not U.finite(other.action_total) or frame<row[1] then return 0 end
    local limit=math.min(row[2],other.action_total)-frame
    if topic=='punish' then limit=math.min(limit,row[3]) end
    return limit-3
end
local index={}
local function press(mask)
    return {steps={{relative_mask=mask,frames=2},{relative_mask=0,frames=1}}}
end
local function recipe(r)
    if r.style=='classic' then return Commands.classic(r.follow) end
    local motion=r.follow:match('^(%d%d%d)[LMH]$')
    if not motion then return press(r.follow_mask)end
    local plan=Commands.classic(motion..'LP')
    if not plan then return end
    local last=plan.steps[#plan.steps-1]
    last.relative_mask=last.relative_mask%16+r.follow_mask
    return plan
end
-- Resolve each binding once. Never synthesize a Modern starter from a Classic mask.
for _,r in ipairs(require('FootworkCoach/match_chain_data'))do
    local rows=Normals.rows(r)
    for _,row in ipairs(rows or {})do
        local command=row[r.style]
        local action=r.style=='classic' and row[2] or row[6] and row[6][1]
        local plan=command and command[1]==r.mask and action==r.action and recipe(r)
        if plan then
            r.command=command[2];r.normal=row;r.plan=plan
            r.startup=r.style=='classic' and row[3] or row[6][2]
            index[row]=index[row] or {}
            table.insert(index[row],r)
        end
    end
end

-- Rank by damage after reserving a share proportional to the fraction
-- of available meter consumed. Observed frequencies are priors, not odds of success.
local function cost(amount,stock,rate,high)
    if amount==0 then return 0 end
    return (amount/stock)*(1-(stock>=high and rate.high or rate.low))
end
local function allowed(r,me,resources)
    return (r.drive==0 or resources and U.finite(me.drive) and me.drive>=r.drive)
       and (r.sa==0 or resources and U.finite(me.super) and me.super>=r.sa)
end
function M.best(routes,me,hp,resources,tail)
    if not U.finite(hp) or hp<=0 then return end
    local best,score,damage,expense
    for _,r in ipairs(routes)do
        if allowed(r,me,resources) then
            local dmg=r.damage-(tail and r.first_damage or 0)
            local penalty=cost(r.drive,me.drive,priors.drive,50000)+cost(r.sa,me.super,priors.sa,30000)
            local value=dmg>=hp and dmg or dmg/(1+penalty)
            local burns_out=r.drive>0 and r.drive>=me.drive and dmg<hp
            if not burns_out and (not best or value>score or value==score and (penalty<expense
                or penalty==expense and (r.startup<best.startup or r.startup==best.startup
                and (r.samples or 0)>(best.samples or 0)))) then
                best,score,damage,expense=r,value,dmg,penalty
            end
        end
    end
    return best,damage
end
local function enabled(t,key)return t==nil or t[key]==true end
function M.pick(me,other,window,topics,calibrated)
    if me.y~=0 or other.y~=0 or not enabled(topics,'confirm') or not U.finite(window) or window<=0 then return end
    local candidates={}
    if me.character==32 then
        if not calibrated then return end
        candidates=Ingrid.candidates(me,other,window)
    else
        if not Normals.gap(me,other) then return end
        for _,row in ipairs(Normals.rows(me) or {})do
            if index[row] and Normals.reachable(row,me,other,window) then
                for _,r in ipairs(index[row])do
                    if r.style==me.style then candidates[#candidates+1]=r end
                end
            end
        end
    end
    local best=M.best(candidates,me,other.hp,enabled(topics,'resource'))
    if not best then return end
    return {route=best,candidates=candidates,right=me.facing_right}
end

-- A normal chosen for spacing can also convert. Do not change its starter.
function M.attach(me,mask,topic,frame,topics)
    for _,row in ipairs(Normals.rows(me) or {})do
        if index[row] and row[me.style] and row[me.style][1]==mask then
            local candidates={}
            for _,r in ipairs(index[row])do
                if r.style==me.style and allowed(r,me,enabled(topics,'resource')) then
                    candidates[#candidates+1]=r
                end
            end
            if #candidates>0 then
                return {route=candidates[1],candidates=candidates,right=me.facing_right,topic=topic,sent=frame}
            end
        end
    end
end
local function advance(q,s,me,other,old,contact,topics)
    local r=q.route
    if not enabled(topics,'confirm') or not enabled(topics,q.topic) or q.right~=me.facing_right
        or other.facing_right==me.facing_right or me.y~=0 or other.y~=0
        or other.blockstun~=0 or not U.finite(other.hp) or other.hp<=0
        or not s.objects or not s.objects.known or s.objects.count~=0 then return 'drop' end
    if not q.start then
        if s.frame-q.sent>6 or contact then return 'drop' end
        if me.state_name~='ATCK' then return s.frame-q.sent>=3 and 'drop' or 'wait' end
        if me.action_frame~=0 then return 'drop' end
        q.start=s.frame
    end
    local age=s.frame-q.start
    if me.state_name~='ATCK' or me.action_id~=r.action or age>30 then return 'drop' end
    if contact then
        if q.hit or not old or not U.finite(old.hp) or old.hp<=other.hp
            or other.state_name~='DAMAGE' or not U.finite(me.hitstop) or me.hitstop<=0
            or not U.finite(other.hitstop) or other.hitstop<=0 then return 'drop' end
        if contact~='hit' and not (r.ingrid and r.action==674 and other.action_id==244) then return 'drop' end
        q.hit=s.frame;q.loss=old.hp-other.hp
    end
    if r.ingrid then return Ingrid.confirm(r,me,other,age,q.hit and s.frame-q.hit,q.loss) end
    if not q.hit then return age<r.startup and 'wait' or 'drop' end
    if age~=r.startup-1 or q.loss<r.first_damage then return 'drop' end
    local follow={}
    for _,candidate in ipairs(q.candidates)do
        if candidate.action==r.action and candidate.mask==r.mask and q.loss>=candidate.first_damage
            and me.hitstop>=#candidate.plan.steps-1+3 then
            follow[#follow+1]=candidate
        end
    end
    q.route=M.best(follow,me,other.hp,enabled(topics,'resource'),true)
    return q.route and 'fire' or 'drop'
end
function M.tick(policy,s,me,other,old,contact,topics)
    local q=policy.chain
    local result=advance(q,s,me,other,old,contact,topics)
    if result=='wait' then return end
    policy.chain=nil
    if result=='fire' then
        local r=q.route
        local hit=policy:start(r.plan or press(r.follow_mask),'confirm',r.follow,
            r.ingrid and '命中确认，接实测目标连段' or '命中确认，尝试排位取消路线',me,topics)
        if hit then policy.sequence.chain=r end
        return hit
    end
end
function M.valid_step(r,me,other,topics,s)
    return s.objects and s.objects.known and s.objects.count==0 and other.facing_right==not me.facing_right
        and me.action_id==r.action and other.state_name=='DAMAGE' and other.blockstun==0 and U.finite(other.hp) and other.hp>0
        and allowed(r,me,enabled(topics,'resource'))
end
function M.begin(policy,q,s,me,topics,topic)
    local r=q.route
    local hit=policy:start(press(r.mask),topic,r.command,'反击候选 '..r.command..' → '..r.follow,me,topics)
    if hit then q.sent=s.frame;q.topic=topic;policy.chain=q end
    return hit
end
return M
