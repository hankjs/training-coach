-- Match-only dispatch. Reuse the frame tracker and evidence checks, never
-- generate a lesson, route, or menu of alternatives on the input callback.
local U=require('FootworkCoach/util')
local Observer=require('FootworkCoach/lesson_observer')
local Tracker=require('FootworkCoach/lesson_adviser')
local Traits=require('FootworkCoach/lesson_move_traits')
local Feasibility=require('FootworkCoach/lesson_feasibility')
local M={};local State={};State.__index=State
-- Only the measured modern Ingrid press/press/release recipes are bound.
-- A valid lesson file can also contain other commands for teaching.
local inputs={[612]={16,'弱'},[615]={128,'中'},[618]={256,'强'},[635]={18,'2 + 弱'},
    [631]={258,'2 + 强'},[640]={130,'2 + 中'},[643]={262,'3 + 强'},[661]={132,'6 + 中'},
    [663]={260,'6 + 强'},[670]={136,'4 + 中'},[674]={264,'4 + 强'}}
function M.bound(p)
    local expected=inputs[p.own_action_id]
    local plan=p.plan
    local steps=plan and plan.steps
    return expected~=nil and p.verified==true and p.own_character==32 and p.style=='modern'
        and type(p.build)=='string' and p.build:match('^steam%-build:%d+$')~=nil and p.opponent_style=='classic' and p.own_ready=='free'
        and p.expected_contact=='hit' and p.own_facing_right==true
        and type(p.observed_hits)=='table' and #p.observed_hits>0
        and type(p.observed_frames)=='table' and #p.observed_frames==#p.observed_hits
        and p.observed_frames[1]==p.startup_frames
        and p.command==expected[2] and p.input_frames==0 and p.travel_frames==0
        and steps~=nil and #steps==2 and plan.source=='local_observed_recipe'
        and plan.build==p.build and plan.style==p.style and plan.character==p.own_character
        and plan.runtime_verified==true and steps[1].relative_mask==expected[1] and steps[1].frames==2
        and steps[2].relative_mask==0 and steps[2].frames==1
end
local function key(topic,own,state,other,other_state)
    if not own or not state or not other or not other_state then return end
    return table.concat({topic,own,state,other,other_state},'\0')
end
local function faster(a,b)
    if a.cost~=b.cost then return a.cost<b.cost end
    return a.option.id<b.option.id
end
function M.new(r,s,side)
    local pack=r.knowledge.pack
    local tracker=Tracker.new(r.config,pack,pack and pack.commands):set_profiles(r.profiles)
    local self=setmetatable({tracker=tracker,index={}},State)
    local db=r.profiles
    if not db or not db.current then return self end
    local current=db:current(s,side)
    local me=s.players[side]
    local options={}
    for _,p in ipairs(current.responses or {})do
        if M.bound(p) and (p.topic=='spacing' and p.opponent_phase=='neutral' and p.window_kind=='none'
            or p.topic=='punish' and p.opponent_phase=='post_block'
            or p.topic=='whiff' and p.observed_active)then
            local id=p.option_id
            if options[id]==nil then options[id]=tracker:source_option(me,id) or false end
            local o=options[id]
            if o and o.steps[1].actions[tostring(p.own_action_id)] then
                local k=key(p.topic,p.own_start_action_id,p.own_state,p.opponent_action_id,p.opponent_state)
                local bucket=self.index[k] or {};self.index[k]=bucket
                bucket[#bucket+1]={option=o,profile=p,cost=p.input_frames+p.travel_frames+p.startup_frames}
            end
        end
    end
    for _,bucket in pairs(self.index)do table.sort(bucket,faster)end
    return self
end
function State:reset()self.tracker:reset()end
local function bind(s,side,topic,me,other)
    return {side=side,frame=s.frame,topic=topic,options={},_binding={frame=s.frame,
        battle_instance=s.battle_instance,segment_key=s.segment_key,round=s.round,mode=s.context.mode,
        build=s.build_label,own_character=me.character,own_style=me.style,opponent_character=other.character,
        opponent_style=other.style,opponent_action=other.action_id,opponent_action_frame=other.action_frame}}
end
local function separated(a,s,other,before)
    local r=a and a.row
    if not r or not U.finite(r.startup) or not U.finite(r.active) or r.active<1 or a.contact
        or not a.separated or a.sample_count<r.active or before.action_id~=other.action_id
        or not U.finite(before.action_frame) or not U.finite(other.action_frame) or not U.finite(other.action_total)
        or before.action_frame>=r.startup+r.active or other.action_frame<r.startup+r.active
        or other.action_frame>=other.action_total or not s.objects or not s.objects.known or s.objects.count~=0 then return end
    return {basis='all_source_active_frames_observed',overlap=false,active_samples=a.sample_count,contact_observed=false}
end
function State:sample(s,side,topics,old,sequence)
    local t=self.tracker
    if old and not t.attacks[side] then t:track(old,nil) end
    t:track(s,old)
    local me,other=s.players[side],s.players[3-side]
    if sequence or not Observer.free(me) then return end
    local topic,geometry
    if topics.punish and old and (old.players[side].blockstun or 0)>0 then topic='punish'
    elseif topics.whiff and old and other.state_name=='ATCK' then
        topic='whiff';geometry=separated(t.attacks[3-side],s,other,old.players[3-side])
    elseif topics.spacing and Observer.free(other) then topic='spacing'
    else return end
    local bucket=self.index[key(topic,me.action_id,me.state_name,other.action_id,other.state_name)]
    if not bucket and not geometry then return end
    local point=bind(s,side,topic,me,other)
    point.geometry=geometry
    if not bucket then return point end
    local situation=t:situation(s,side,old)
    -- pos_old describes the completed simulation tick. At neutral it
    -- supplies displacement even if the coach was enabled on this tick.
    -- It cannot establish prior block, active frames or contact by itself.
    if topic=='spacing' then
        local supplied=false
        for i,p in ipairs(s.players)do
            local x,y=p.previous_x,p.previous_y
            if x~=nil or y~=nil then
                supplied=true
                if not U.finite(x) or not U.finite(y) or old and (old.players[i].x~=x or old.players[i].y~=y)then
                    point.reason='position_history_mismatch';return point
                end
            end
        end
        if supplied then
            if not me.previous_x or not other.previous_x or not U.finite(me.x) or not U.finite(other.x)then
                point.reason='incomplete_positions';return point
            end
            situation.own_dx=me.x-me.previous_x
            situation.opponent_dx=other.x-other.previous_x
            situation.opponent_dy=other.y-other.previous_y
        end
    end
    if topic=='whiff' and not situation.observed_active then point.reason='missing_sweep';return point end
    local db=t.profiles
    local checked={}
    for _,entry in ipairs(bucket)do
        local o,p=entry.option,entry.profile
        local d=situation.distance_native
        if not U.finite(d) or d<p.distance_min or d>p.distance_max then
            point.reason=point.reason or 'distance'
        elseif not checked[o.id] then
            local fits,why=Feasibility.context(p,s,side,situation)
            if fits~=true then
                point.reason=why
            else
                checked[o.id]=true
                local ok,unknown=Traits.availability(o.source_traits,me)
                if ok and not unknown and not(other.state_name=='SIT' and other.y==0 and o.source_traits.misses_crouch)then
                    local f,chosen=Feasibility.assess(s,side,topic,o,situation,db:responses(s,side,{o}),db:range(s,side))
                    if chosen and chosen.id==p.id and f.applicable and chosen.plan and chosen.plan.runtime_verified then
                        point.reason=nil
                        point.options[1]={id=o.id,command=chosen.command,plan=chosen.plan,feasibility=f}
                        return point
                    end
                    point.reason=f.reason
                else point.reason=unknown or 'unavailable' end
            end
        end
    end
    return point
end
return M
