-- Explicit source declarations used to propose conditional lessons. A note is
-- not a measured hurtbox, resource flag or a guarantee that the option works.
local U=require('FootworkCoach/util')
local M={}
-- A pack row is immutable. Weak keys let a replaced knowledge pack be freed;
-- only the availability checks below depend on the current simulation state.
local analyzed=setmetatable({},{__mode='k'})
local function lower(v)return type(v)=='string'and v:lower()or''end
local function add(t,s)if #t<8 then t[#t+1]=s end end
function M.analyze(row)
    local cached=analyzed[row];if cached then return cached end
    local out={proofs={},limits={},requires={},kind=row.move_type,id=row.id}
    local notation=lower(row.notation);local name=lower(row.name)
    if notation:find('(air',1,true)or notation:match('^[789]')or name:match('^jump ')then out.requires.air=true end
    if notation:find('monoid',1,true)or name:match('^monoid ')then out.requires.stance='monoid'end
    if row.move_type~='super'and(name:match('^od ')or notation:match('[^pk][pk][pk]$'))then out.requires.od=true end
    if row.move_type=='super'then out.requires.super=true end
    local stock=notation:match('%((%d+) stock')
    if stock then out.requires.stocks=tonumber(stock)end
    for i,note in ipairs(type(row.notes)=='table'and row.notes or{})do
        if i>64 then break end
        if type(note)=='string'and #note<=4096 then
            local text=note:lower();local relevant=false
            local from,to=text:match('on frames (%d+)%-(%d+)')
            if text:match('^invincible to airborne strikes')or text:match('^airborne strike invincible')
                or text:match('^air attack invincible')or text:match('^invincible to air attacks')then
                out.air_invulnerable=true;relevant=true
            end
            -- Prefix matching avoids promoting a hand/leg hurtbox extension,
            -- the counter-attack's later invincibility or a negative example
            -- into whole-body invincibility on the original move.
            local whole=text:match('^fully invincible')or text:match('^strike and projectile invincible')
                or text:match('^strike / throw / projectile invincible')
                or text:match('^strike and throw invincible')or text:match('^strike invincible')
            if whole then out.strike_invulnerable=true;relevant=true end
            if text:match('^fully invincible')or text:match('^projectile invincible on frames')
                or text:match('^strike and projectile invincible')or text:match('^strike / throw / projectile invincible')then
                out.projectile_invulnerable=true;relevant=true
            end
            if text:match('^can absorb.*projectile')then out.projectile_absorb=true;relevant=true end
            if text:match('^absorbing a strike')then out.strike_counter=true;relevant=true end
            if text:match('^armor break')or(text:match('^counter%-attack properties:')and text:find('armor break',1,true))then
                out.armor_break=true;relevant=true
            end
            if text:match('^primary anti%-air')or text:match('^main anti%-air')or text:match('^reliable anti%-air')
                or text:match('^good anti%-air')or text:match('^anti%-air normal')then out.air_option=true;relevant=true end
            if text:match('^can only hit airborne opponents')then out.air_target_only=true;out.air_option=true;relevant=true end
            if text:match('^cannot hit crouching opponents%.?$')then out.misses_crouch=true;add(out.limits,note)end
            if text:match('^can only hit grounded opponents')then out.ground_target_only=true end
            if text:match('^can only be performed during.*forward jump')then out.requires.air=true;out.requires.forward_jump=true end
            local qualifier=text:match('^%d+%-hit (.-)projectile')
            local quantified=qualifier==''or qualifier=='od 'or qualifier=='super 'or qualifier=='overhead '
                or qualifier=='low hitting 'or qualifier=='low '
            if(row.move_type=='special'or row.move_type=='super')and
                ((text:match('^sends ')or text:match('^fires ')or text:match('^launches '))and text:find('projectile',1,true)
                or quantified or text:match('^two separate %d+%-hit projectiles')
                or text:match('^%d+ separate %d+%-hit projectiles'))then
                out.projectile_emitter=true
                out.projectile_hits=tonumber(text:match('^(%d+)%-hit [^%.|;]*projectile'))or out.projectile_hits
                if qualifier=='super 'then out.super_projectile=true end
                if text:match('^%d+%-hit overhead projectile')then out.projectile_guard='standing'
                elseif text:match('^%d+%-hit low hitting projectile')or text:match('^%d+%-hit low projectile')then out.projectile_guard='crouching'end
            end
            if text:match('^cannot absorb multi%-hit')then out.cannot_absorb_multi=true end
            if text:match('^cannot absorb.*super projectiles')then out.cannot_absorb_super=true end
            local charge=text:match('^takes (%d+) frames to charge')
            if charge then out.requires.charge={frames=tonumber(charge),basis='source_note'};add(out.limits,note)end
            if text:match('^dark ingrid only')then out.requires.stance='dark_ingrid'end
            local consumed=text:match('^consumes (%d+) sun crest')
            if consumed then out.requires.stocks=math.max(out.requires.stocks or 0,tonumber(consumed))end
            if relevant then
                add(out.proofs,note)
                if from and to and not out.invulnerability_window and not text:match('^counter%-attack')then
                    out.invulnerability_window={first=tonumber(from),last=tonumber(to),basis='source_note'}
                end
            end
            if text:match('^cannot ')or text:match('^can.t ')or text:match('^can only ')or text:find('can be blocked',1,true)
                or text:find('safe jump',1,true)or text:match('^counter%-hit state')
                or text:match('^ingrid is in a counter%-hit')then add(out.limits,note)end
        end
    end
    out.air_option=out.air_option or out.air_invulnerable or(out.strike_counter and out.strike_invulnerable)
    analyzed[row]=out
    return out
end
function M.matches(traits,purpose)
    if purpose=='air'then return traits.air_option==true end
    if purpose=='projectile'then return traits.projectile_absorb or traits.projectile_invulnerable end
    if purpose=='impact'then return traits.armor_break or traits.kind=='throw'end
end
-- Unknown resource/state conditions remain visible knowledge candidates, but
-- do not grant an automatic input recipe. Native resource units stay opaque.
function M.availability(traits,me)
    local unknown={};local r=traits.requires
    if r.air and(not U.finite(me.y)or me.y<=.08)then return false,'需要空中状态'end
    if r.forward_jump then
        if me.jump_direction==nil then unknown[#unknown+1]='需要前跳，起跳方向待核对'
        elseif me.jump_direction~='forward'then return false,'需要前跳'end
    end
    if r.stance then
        if me.stance==nil then unknown[#unknown+1]='角色形态待核对'
        elseif me.stance~=r.stance then return false,'当前形态不符'end
    end
    if r.stocks then
        local stocks=me.sun_crests or me.stocks
        if not U.finite(stocks)then unknown[#unknown+1]='所需库存待核对'
        elseif stocks<r.stocks then return false,'当前库存不足'end
    end
    if r.od then
        if me.can_use_od==false or me.burnout==true or(U.finite(me.drive)and me.drive<=0)then return false,'当前不能使用 OD'end
        if me.can_use_od~=true and me.burnout~=false then unknown[#unknown+1]='OD 可用状态待核对'end
    end
    if r.super then
        if me.can_use_super==false then return false,'当前 Super 资源不足'end
        if not(me.available_actions and me.available_actions[traits.id]==true)then unknown[#unknown+1]='本招 Super 等级与资源待核对'end
    end
    if r.charge and not(me.charge_ready and me.charge_ready[traits.id]==true)then unknown[#unknown+1]='需要预先蓄力，当前蓄力状态待核对'end
    return true,#unknown>0 and table.concat(unknown,'；')or nil
end
return M
