-- Measured response applicability. Source frame tables alone cannot establish
-- range, a cancel window, recognition latency, travel time or a usable recipe.
local U=require('FootworkCoach/util')
local Observer=require('FootworkCoach/lesson_observer')
local M={}
local function phase(p,row)
    if not p then return 'unknown','unavailable' end
    if U.finite(p.hitstun)and p.hitstun>0 then return 'hitstun','observed_stun' end
    if U.finite(p.blockstun)and p.blockstun>0 then return 'guard','observed_stun' end
    if Observer.free(p)then return 'neutral','observed_actionable_state' end
    if p.state_name=='ATCK'and row and U.finite(row.startup)and U.finite(row.active)
        and U.finite(p.action_frame)then
        if p.action_frame<row.startup then return 'startup','source_frames' end
        if p.action_frame<row.startup+row.active then return 'active','source_frames' end
        return 'recovery','source_frames'
    end
    return 'unknown','unavailable'
end
function M.situation(s,side,own_row,other_row,previous)
    local me,other=s.players[side],s.players[3-side]
    local own_phase,own_basis=phase(me,own_row)
    local other_phase,basis=phase(other,other_row)
    local out={own_state=me.state_name,opponent_state=other.state_name,own_phase=own_phase,
        opponent_phase=other_phase,opponent_move=other_row and other_row.name,
        own_can_act=Observer.free(me)==true,opponent_can_act=Observer.free(other)==true,
        timing_basis=basis,own_timing_basis=own_basis,distance_unit='native_x'}
    if U.finite(me.x)and U.finite(other.x)then out.distance_native=math.abs(other.x-me.x)end
    if not out.opponent_can_act and U.finite(other.action_frame)and U.finite(other.action_total)then
        out.remaining_animation=math.max(0,other.action_total-other.action_frame)
    end
    if not out.own_can_act and U.finite(me.action_frame)and U.finite(me.action_total)then
        out.own_remaining_animation=math.max(0,me.action_total-me.action_frame)
    end
    -- An animation remainder is descriptive, never a forced response window.
    if previous and previous.frame==s.frame-1 and previous.players then
        local before=previous.players[3-side]
        local mine=previous.players[side]
        if before and mine then
            if U.finite(other.x)and U.finite(before.x)then out.opponent_dx=other.x-before.x end
            if U.finite(other.y)and U.finite(before.y)then out.opponent_dy=other.y-before.y end
            if U.finite(me.x)and U.finite(mine.x)then out.own_dx=me.x-mine.x end
        end
    end
    return out
end
local function bounds(value,lo,hi)return U.finite(value)and value>=lo and value<=hi end
local function contains(option,action)
    local step=option.steps and option.steps[1]
    return step and step.actions and step.actions[tostring(action)]==true
end
local function result(status,summary,reason,situation)
    return{status=status,summary=summary,reason=reason,distance_native=situation.distance_native,
        distance_unit='native_x',runtime_verified=false,counter_verified=false}
end
local function resources(profile,me)
    for field,b in pairs(profile.resources or{})do
        if field=='drive_min'or field=='drive_max'or field=='stocks_min'then
            local value=me.drive
            if field=='stocks_min'then value=me.sun_crests or me.stocks end
            if not U.finite(value)then return nil,'所需资源读数未知'end
            if(field=='drive_max'and value>b)or(field~='drive_max'and value<b)then return false,'当前资源不在本机测试范围'end
        elseif me[field]==nil then return nil,'所需资源 / 形态状态未知'
        elseif me[field]~=b then return false,'当前资源 / 形态条件不符'end
    end
    return true
end
local function context(profile,s,side,situation)
    local me,other=s.players[side],s.players[3-side]
    local impact=profile.opponent_phase=='impact_start'
    local air=profile.opponent_phase=='air_start'
    local approach=air or profile.opponent_phase=='dash_start'
    if approach and (not s.context or s.context.mode~=2 or other.drive~=60000
        or other.input_relative~=(air and 0 or 4) or me.input_relative~=0 or me.hp~=10000
        or other.hp~=profile.target_hp)then return false,'接近方式或资源与实测不符'end
    if impact and (not s.context or s.context.mode~=2 or other.drive~=60000 or other.action_frame~=0
        or other.action_id~=profile.opponent_action_id or other.input_relative~=576 or me.input_relative~=0
        or me.hp~=10000 or other.hp~=(profile.target_hp or 10000))then return false,'返 DI 起手或资源与实测不符'end
    if profile.opponent_phase=='post_block' and (not situation.blocked_action
        or profile.blocked_action~=situation.blocked_action or profile.guard_elapsed~=situation.guard_elapsed)then
        return false,'格挡动作或恢复时点与实测不符'
    end
    if profile.observed_active then
        if profile.observed_actions then
            local actions=situation.observed_actions
            if not actions or #actions~=#profile.observed_actions then return nil,'动作序列不完整'end
            for i,id in ipairs(actions)do
                if id~=profile.observed_actions[i]then return false,'动作分支与实测不符'end
            end
        end
        local observed=situation.observed_active
        if not observed or #observed~=#profile.observed_active then return nil,'攻击框记录不完整'end
        for i,t in ipairs(observed)do
            if t~=profile.observed_active[i]then return false,'攻击框时序与实测不符'end
        end
    end
    if profile.opponent_style and other.style~=profile.opponent_style then return false,'对方操作方式与实测不符'end
    -- Compare horizontal velocities in the recorded facing, independent of player slot.
    local reflected=profile.own_facing_right~=nil and me.facing_right~=profile.own_facing_right
    if me.action_id~=profile.own_start_action_id or me.state_name~=profile.own_state
        or other.state_name~=profile.opponent_state or (not impact and not approach and profile.opponent_phase~='post_block' and situation.opponent_phase~=profile.opponent_phase) then return false,'敌我状态不在本机测试范围'end
    if not bounds(me.action_frame,profile.own_frame_min,profile.own_frame_max)
        or not bounds(other.action_frame,profile.opponent_frame_min,profile.opponent_frame_max)then return false,'动作阶段已超出本机测试范围'end
    if not bounds(me.y,profile.own_y_min,profile.own_y_max)
        or not bounds(other.y,profile.opponent_y_min,profile.opponent_y_max)then return false,'目标高度不在本机测试范围'end
    for _,field in ipairs({'own_dx','opponent_dx','opponent_dy'})do
        if situation[field]==nil then return nil,'缺少连续位置观测'end
        local value=situation[field]
        if reflected and field~='opponent_dy'and U.finite(value)then value=-value end
        if not bounds(value,profile[field..'_min'],profile[field..'_max'])then return false,'移动速度不在本机测试范围'end
    end
    if type(me.facing_right)~='boolean'or not U.finite(me.x)or not U.finite(other.x)or me.x==other.x then return nil,'朝向未知'end
    if me.facing_right~=(other.x>me.x)then return false,'当前背向目标'end
    if type(other.facing_right)~='boolean'then return nil,'对方朝向未知'end
    local target_toward=other.facing_right==(me.x>other.x)
    if target_toward~=(profile.opponent_facing=='toward')then return false,'对方朝向不在本机测试条件内'end
    if me.hitstop~=0 or other.hitstop~=0 then return nil,'停帧期间不推算响应时间'end
    if me.hitstun~=0 or me.blockstun~=0 then return false,'我方仍在受击 / 防御硬直'end
    if profile.own_ready=='free'and not situation.own_can_act then return false,'我方尚未恢复行动'end
    if not s.objects or s.objects.known~=true then return nil,'场上物件状态未知'end
    if s.objects.count~=profile.objects_count then return false,'场上物件不在本机测试条件内'end
    return resources(profile,me)
end
M.context=context
function M.assess(s,side,topic,option,situation,profiles,legacy_range)
    local me,other=s.players[side],s.players[3-side]
    if option.steps and option.steps[1]and not option.steps[1].actions then
        local f=result(situation.own_can_act and'conditional'or'unavailable',
            situation.own_can_act and'观察 / 防守选择'or'我方尚不能行动','仅记录移动或防守，不等于打回成功',situation)
        f.movement_only=true;return f
    end
    local fallback=result('unknown','射程 / 时机待测','没有匹配本距离、敌我状态和输入的本机测试；来源招式表不能证明现在可行',situation)
    if not situation.own_can_act then fallback.summary='我方行动窗口待验证' end
    if option.availability_unknown then fallback.reason=option.availability_unknown end
    -- The old maximum boundary can disprove reach, but cannot prove every
    -- smaller distance hits (dead zones, crouching and target height differ).
    if legacy_range and legacy_range.verified==true and U.finite(legacy_range.own)
        and legacy_range.opponent_action_id==other.action_id and contains(option,legacy_range.own_action_id)
        and U.finite(situation.distance_native)and situation.distance_native>legacy_range.own then
        fallback=result('unavailable','已超出本题已测边界','当前距离超过该招式的本机边界；不能用原地轻拳脚打回',situation)
        fallback.range_max=legacy_range.own
    end
    local matches={}
    local candidates=profiles and profiles.by_option and profiles.by_option[option.id]or profiles
    if profiles and profiles.by_option and not profiles.by_option[option.id]then candidates=nil end
    for _,p in ipairs(candidates or{})do
        if p.verified==true and p.topic==topic and p.option_id==option.id
            and p.opponent_action_id==other.action_id and contains(option,p.own_action_id)then
            local f=result('unknown','本机条件待核对','',situation)
            f.profile_id=p.id;f.range_min=p.distance_min;f.range_max=p.distance_max
            f.input_frames=p.input_frames;f.travel_frames=p.travel_frames;f.startup_frames=p.startup_frames
            f.needed_frames=p.input_frames+p.travel_frames+p.startup_frames
            local fits,why=context(p,s,side,situation)
            if fits~=true then
                f.status=fits==false and'unavailable'or'unknown';f.summary=why;f.reason=why
            elseif not bounds(situation.distance_native,p.distance_min,p.distance_max)then
                f.status=U.finite(situation.distance_native)and'unavailable'or'unknown'
                f.summary=U.finite(situation.distance_native)and'距离不在已测区间'or'距离未知'
                f.reason='原地出招与带移动路线分别按各自实测起始距离区间判断，不能借用其他招式射程'
            elseif option.availability_unknown then f.reason=option.availability_unknown;f.summary='资源 / 招式条件待核对'
            elseif topic=='projectile' then f.reason='仅有物件计数，尚不能匹配飞行道具归属、段数和轨迹';f.summary='飞行道具场景待测'
            else
                if p.window_kind=='action_frame'then f.window_frames=p.opponent_ready_frame-other.action_frame
                elseif p.window_kind=='hitstun'then f.window_frames=other.hitstun
                elseif p.window_kind=='blockstun'then f.window_frames=other.blockstun end
                f.window_basis=p.window_kind=='action_frame'and'local_tested_first_actionable_frame'or p.window_kind
                if topic=='whiff'and p.observed_hits and p.window_kind=='action_frame'then
                    f.window_basis='observed_back_walk'
                elseif p.opponent_phase=='post_block'then f.window_basis='passive_guard_control'
                end
                if U.finite(f.window_frames)then f.slack_frames=f.window_frames-f.needed_frames end
                if p.window_kind~='none'and not U.finite(f.window_frames)then
                    f.status='unknown';f.summary='剩余窗口未知';f.reason='缺少有限的实际窗口读数，不能把未知窗口视为足够'
                elseif f.window_frames~=nil and f.window_frames<f.needed_frames then
                    f.status='unavailable';f.summary='窗口不足';f.reason='输入准备、移动与发生耗时之和超过本机实测的剩余窗口'
                elseif p.window_kind~='none'and situation.opponent_can_act then
                    f.status='unavailable';f.summary='对方已能行动';f.reason='对手实际可动状态优先于登记的帧数，不能再称确反'
                else
                    f.status=p.window_kind=='none'and'conditional'or'verified'
                    f.summary=(p.travel_frames>0 and('先移动 '..p.travel_frames..' 帧')or'原地距离已测')..
                        (p.window_kind=='none'and'；对方可选择应对'or'；窗口内')
                    f.reason='匹配本机测试的距离、动作阶段、移动趋势与资源；只适用于该测试上下文，取消或其他分支仍可能改变结果'
                    if p.zero_stun_reaction then
                        f.reaction=U.copy(p.zero_stun_reaction);f.reaction_move=p.own_action_id
                    end
                    if p.opponent_phase=='air_start' or p.opponent_phase=='dash_start' then
                        local air=p.opponent_phase=='air_start'
                        f.summary=(air and ('等 '..p.plan.steps[1].frames..'F 对空') or '立即截前冲')..' · 实测 '..table.concat(p.observed_hits,'+')
                        f.reason=air and '对方前跳不出招时实测命中，跳攻和空中变招需另测' or '对方普通前冲时实测命中，不适用于绿冲'
                        if air then f.reaction_delay=p.plan.steps[1].frames end
                    end
                    if p.impact_loss then
                        f.summary='实测先损失 '..p.impact_loss..'，再打出 '..p.observed_hits[1]
                        f.reason='同一距离在对方 DI 起手首帧输入，包含斗气迸放的停顿时间'
                    end
                    f.delayed_guard=p.delayed_guard
                    if p.delay_test then f.delay_test=U.copy(p.delay_test)end
                    if p.observed_hits then f.observed_hits=U.copy(p.observed_hits)end
                    if p.observed_frames then f.observed_frames=U.copy(p.observed_frames)end
                    f.runtime_verified=true;f.applicable=true;f.own_ready=p.own_ready
                    f.counter_verified=false
                end
            end
            matches[#matches+1]={feasibility=f,profile=p}
        end
    end
    local found
    for _,m in ipairs(matches)do if m.feasibility.applicable then
        if found then return result('unknown','本机记录冲突','多个本机契约同时成立，不能按文件顺序选择输入',situation)end
        found=m
    end end
    if found then return found.feasibility,found.profile end
    return matches[1]and matches[1].feasibility or fallback
end
return M
