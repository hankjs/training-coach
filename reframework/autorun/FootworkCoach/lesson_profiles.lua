-- Optional machine-local lesson evidence. The validator checks the shape and
-- bindings of a claim; it does not turn a downloaded source into game evidence.
local U=require('FootworkCoach/util')
local Core=require('FootworkCoach/core')
local Executor=require('FootworkCoach/executor')
local Feasibility=require('FootworkCoach/lesson_feasibility')
local M={schema='footwork-coach.lesson-profiles.v1'};local P={};P.__index=P
local topics={whiff=true,punish=true,spacing=true,air=true,impact=true,dash=true,confirm=true,pressure=true,resource=true,projectile=true}
local tags={dash=true,raw_drive_rush=true,cancel_drive_rush=true,impact=true,parry=true,projectile=true,invincible=true}
local contacts={hit=true,block=true,block_received=true}
local movements={stop=true,forward=true,back=true}
local function integer(v,lo,hi)return U.finite(v)and v%1==0 and v>=lo and v<=hi end
local function text(v,n)return type(v)=='string'and #v>0 and #v<=n end
local function keys(t,allowed)
    if type(t)~='table'then return false end
    for k in pairs(t)do if not allowed[k]then return false end end
    return true
end
local function array(t,limit)
    if type(t)~='table'or #t>limit then return false end
    local n=0;for k in pairs(t)do n=n+1;if not integer(k,1,#t)then return false end end
    return n==#t
end
local function actions(t)
    if type(t)~='table'then return false end
    local n=0
    for k,v in pairs(t)do
        n=n+1;if n>2048 or type(k)~='string'or not k:match('^%d+$')or not integer(tonumber(k),0,1000000)or v~=true then return false end
    end
    return n>0
end
local function evidence(e)
    if not keys(e,{level=true,id=true,recorded_at=true,samples=true,source=true,passed=true,test_id=true})
        or(e.level~='observed'and e.level~='game_verified')or not text(e.id,128)
        or not text(e.recorded_at,64)or not integer(e.samples,1,1000000)then return false end
    -- This is a local recording identifier, never an arbitrary source URL.
    if e.source~='local_game_observation'and e.source~='local_game_test'then return false end
    if e.level=='game_verified'and(e.source~='local_game_test'or e.passed~=true or not text(e.test_id,128))then return false end
    return true
end
local function step(s)
    if not keys(s,{actions=true,movement=true,contact=true})then return false end
    local n=0
    if s.actions~=nil then n=n+1;if not actions(s.actions)then return false end end
    if s.movement~=nil then n=n+1;if not movements[s.movement]then return false end end
    if s.contact~=nil then n=n+1;if not contacts[s.contact]then return false end end
    return n==1
end
local function option(o,p)
    if not keys(o,{id=true,title=true,command=true,condition=true,steps=true,plan=true})
        or not text(o.id,128)or not text(o.title,768)or not text(o.command,768)
        or not array(o.steps,32)or #o.steps==0 then return false end
    for _,s in ipairs(o.steps)do if not step(s)then return false end end
    if o.condition~=nil and not text(o.condition,2048)then return false end
    if o.plan~=nil then
        if not keys(o.plan,{source=true,build=true,style=true,character=true,runtime_verified=true,steps=true})
            or not array(o.plan.steps,600)or not Executor.validate(o.plan)or o.plan.source~='local_observed_recipe'
            or o.plan.build~=p.build or o.plan.style~=p.style or o.plan.character~=p.own_character
            or o.plan.runtime_verified~=(p.evidence.level=='game_verified')then return false end
        for _,s in ipairs(o.plan.steps)do
            if not keys(s,{frames=true,relative_mask=true,dir=true,buttons=true})then return false end
        end
    end
    return true
end
local function valid(p)
    if type(p)~='table'or not text(p.id,128)or not text(p.build,128)or p.build=='unverified'
        or not integer(p.own_character,0,255)or not integer(p.opponent_character,0,255)
        or(p.style~='classic'and p.style~='modern')or not evidence(p.evidence)then return false,'invalid_profile_binding'end
    local allowed={kind=true,id=true,build=true,own_character=true,opponent_character=true,style=true,evidence=true}
    local fields={range={'own','own_action_id','opponent_action_id','boundary_method','tested_miss_distance'},
        drive_max={'value','unit','full_meter_confirmed'},mechanic={'tag','actions','actor'},
        lesson={'topic','title','trigger_action_id','options','followup'},corner={'left','right','threshold','stage'},
        response={'topic','option_id','own_action_id','own_start_action_id','opponent_action_id','own_state','opponent_state',
            'opponent_phase','own_frame_min','own_frame_max','opponent_frame_min','opponent_frame_max',
            'own_y_min','own_y_max','opponent_y_min','opponent_y_max','own_dx_min','own_dx_max',
            'opponent_dx_min','opponent_dx_max','opponent_dy_min','opponent_dy_max',
            'distance_min','distance_max','distance_unit','range_method','facing','opponent_facing','own_ready',
            'input_frames','travel_frames','startup_frames','window_kind','opponent_ready_frame','timing_method',
            'resources','objects_count','expected_contact','command','plan_scope','plan'}}
    if not fields[p.kind]then return false,'unknown_profile_kind'end
    for _,k in ipairs(fields[p.kind])do allowed[k]=true end
    if not keys(p,allowed)then return false,'unknown_profile_field'end
    if p.kind=='range'then
        if not U.finite(p.own)or p.own<=0 or p.own>10000 or not integer(p.opponent_action_id,0,1000000)
            or not integer(p.own_action_id,0,1000000)then return false,'invalid_range'end
        -- A measured contact sample is not a maximum range. Only a bracketed
        -- repeatable test can declare this lesson boundary.
        if p.evidence.level=='game_verified'and(p.boundary_method~='bracketed_contact_test'
            or not U.finite(p.tested_miss_distance)or p.tested_miss_distance<=p.own
            or p.tested_miss_distance-p.own>10)then return false,'range_not_bracketed'end
    elseif p.kind=='drive_max'then
        if not U.finite(p.value)or p.value<=0 or p.value>1000000000
            or p.unit~='native_focus' or p.full_meter_confirmed~=true then return false,'invalid_drive_unit'end
    elseif p.kind=='mechanic'then
        if not tags[p.tag]or not actions(p.actions)or(p.actor~='own'and p.actor~='opponent')then return false,'invalid_mechanic'end
    elseif p.kind=='lesson'then
        if not topics[p.topic]or not text(p.title,768)or not array(p.options,32)or #p.options==0
            or not integer(p.trigger_action_id,0,1000000)then return false,'invalid_lesson'end
        local seen={}
        for _,o in ipairs(p.options)do
            if not option(o,p)or seen[o.id]then return false,'invalid_lesson_option'end
            seen[o.id]=true
        end
        if p.followup~=nil then
            local f=p.followup
            if not keys(f,{latest=true,starters=true,targets=true,verified=true})
                or not integer(f.latest,1,600)or not actions(f.starters)or not actions(f.targets)
                or f.verified~=(p.evidence.level=='game_verified')then return false,'invalid_followup'end
        end
    elseif p.kind=='response'then
        if not topics[p.topic]or not text(p.option_id,128)or not text(p.own_state,128)or not text(p.opponent_state,128)
            or not integer(p.own_action_id,0,1000000)or not integer(p.own_start_action_id,0,1000000)
            or not integer(p.opponent_action_id,0,1000000)
            or not({startup=true,active=true,recovery=true,guard=true,hitstun=true,neutral=true})[p.opponent_phase]
            or p.distance_unit~='native_x'or p.range_method~='bounded_context_test'or p.facing~='toward'
            or(p.opponent_facing~='toward'and p.opponent_facing~='away')
            or not integer(p.objects_count,0,128)
            or(p.own_ready~='free'and p.own_ready~='tested_cancel')
            or p.timing_method~='measured_input_to_contact' then return false,'invalid_response_context'end
        for _,field in ipairs({'own_frame','opponent_frame','own_y','opponent_y','own_dx','opponent_dx','opponent_dy','distance'})do
            local lo,hi=p[field..'_min'],p[field..'_max']
            if not U.finite(lo)or not U.finite(hi)or lo>hi or math.abs(lo)>10000 or math.abs(hi)>10000
                or((field=='own_frame'or field=='opponent_frame'or field=='distance')and lo<0)
                or((field=='own_frame'or field=='opponent_frame')and(lo%1~=0 or hi%1~=0))then return false,'invalid_response_bounds'end
        end
        if not integer(p.input_frames,0,600)or not integer(p.travel_frames,0,600)or not integer(p.startup_frames,1,600)
            or p.input_frames+p.travel_frames+p.startup_frames>1800
            or not({action_frame=true,hitstun=true,blockstun=true,none=true})[p.window_kind]
            or(p.window_kind=='action_frame'and(not integer(p.opponent_ready_frame,1,10000)
                or p.opponent_ready_frame<=p.opponent_frame_min))
            or(p.window_kind~='action_frame'and p.opponent_ready_frame~=nil)
            or(p.window_kind=='hitstun'and p.opponent_phase~='hitstun')
            or(p.window_kind=='blockstun'and p.opponent_phase~='guard')
            or(p.expected_contact~='hit'and p.expected_contact~='block')then return false,'invalid_response_timing'end
        if not keys(p.resources,{drive_min=true,drive_max=true,stocks_min=true,can_use_od=true,can_use_super=true,burnout=true,stance=true})then
            return false,'invalid_response_resources'
        end
        for k,v in pairs(p.resources)do
            if(k=='drive_min'or k=='drive_max')and(not U.finite(v)or v<0 or v>1000000000)
                or(k=='stocks_min'and not integer(v,0,1000))
                or((k=='can_use_od'or k=='can_use_super')and v~=true)
                or(k=='burnout'and v~=false)or(k=='stance'and not text(v,128))then return false,'invalid_response_resources'end
        end
        if p.resources.drive_min and p.resources.drive_max and p.resources.drive_min>p.resources.drive_max then return false,'invalid_response_resources'end
        if p.command~=nil and not text(p.command,768)then return false,'invalid_response_command'end
        if p.plan~=nil and(p.plan_scope~='first_response_only'or not option({id=p.option_id,title=p.option_id,command=p.option_id,
            steps={{actions={[tostring(p.own_action_id)]=true}}},plan=p.plan},p))then return false,'invalid_response_recipe'end
        if p.plan==nil and p.plan_scope~=nil then return false,'invalid_response_recipe'end
    elseif p.kind=='corner'then
        if not U.finite(p.left)or not U.finite(p.right)or p.left>=p.right or p.right-p.left>10000
            or not U.finite(p.threshold)or p.threshold<=0 or p.threshold>=(p.right-p.left)/2
            or not text(p.stage,128)then return false,'invalid_corner'end
    else return false,'unknown_profile_kind'end
    return true
end
function M.validate(data)
    if not keys(data,{schema=true,profiles=true})or data.schema~=M.schema or not array(data.profiles,4096)then return nil,'invalid_profile_pack'end
    local seen={}
    for _,p in ipairs(data.profiles)do
        local ok,why=valid(p);if not ok then return nil,why end
        if seen[p.id]then return nil,'duplicate_profile_id'end;seen[p.id]=true
    end
    return U.copy(data)
end
function M.new(load,config)
    return setmetatable({load=load,config=config or{},pack={schema=M.schema,profiles={}},bindings={},
        status='尚未建立本机证据；使用离线来源候选'},P)
end
local function binding_key(build,own,opponent,style)
    if not text(build,128)or build=='unverified'or not integer(own,0,255)or not integer(opponent,0,255)
        or(style~='classic'and style~='modern')then return end
    return table.concat({build,own,opponent,style},'\0')
end
local empty={ranges={},lessons={},mechanics={},corners={},responses={}}
-- Static interval tree: a neutral query follows one branch plus intervals
-- crossing that point. It never scans the complete profile pack on a frame.
local function interval_tree(rows)
    if #rows==0 then return end
    local midpoints={};for _,p in ipairs(rows)do midpoints[#midpoints+1]=(p.distance_min+p.distance_max)/2 end
    table.sort(midpoints);local center=midpoints[math.ceil(#midpoints/2)]
    local left,right,cross={},{},{}
    for _,p in ipairs(rows)do
        local target=p.distance_max<center and left or p.distance_min>center and right or cross
        target[#target+1]=p
    end
    local high={};for i,p in ipairs(cross)do high[i]=p end
    table.sort(cross,function(a,b)return a.distance_min==b.distance_min and a.id<b.id or a.distance_min<b.distance_min end)
    table.sort(high,function(a,b)return a.distance_max==b.distance_max and a.id<b.id or a.distance_max>b.distance_max end)
    return{center=center,low=cross,high=high,left=interval_tree(left),right=interval_tree(right)}
end
local function intervals_at(tree,distance,out)
    if not tree or out.overflow then return end
    local rows=distance<=tree.center and tree.low or tree.high
    for _,p in ipairs(rows)do
        if(distance<=tree.center and p.distance_min>distance)or(distance>tree.center and p.distance_max<distance)then break end
        if #out>=32 then out.overflow=true;return end
        out[#out+1]=p
    end
    if distance<tree.center then intervals_at(tree.left,distance,out)
    elseif distance>tree.center then intervals_at(tree.right,distance,out)end
end
local function neutral_key(p)
    return table.concat({p.opponent_action_id,p.opponent_state,p.own_start_action_id,p.own_state},'\0')
end
local function index_profiles(pack)
    local bindings={}
    for _,raw in ipairs(pack.profiles)do
        local key=binding_key(raw.build,raw.own_character,raw.opponent_character,raw.style)
        local out=bindings[key]
        if not out then out={ranges={},lessons={},mechanics={},corners={},responses={},response_options={},neutral={}};bindings[key]=out end
        local p=U.copy(raw);p.evidence_level=p.evidence.level;p.verified=p.evidence.level=='game_verified'
        if p.kind=='mechanic'then out.mechanics[#out.mechanics+1]=p
        elseif p.verified then
            if p.kind=='range'then out.ranges[#out.ranges+1]=p
            elseif p.kind=='lesson'then out.lessons[#out.lessons+1]=p
            elseif p.kind=='response'then
                out.responses[#out.responses+1]=p
                local options=out.response_options[p.option_id]
                if not options then options={};out.response_options[p.option_id]=options end
                options[p.opponent_action_id]=options[p.opponent_action_id]or{}
                options[p.opponent_action_id][#options[p.opponent_action_id]+1]=p
                if p.topic=='spacing'and p.opponent_phase=='neutral'and p.window_kind=='none'then
                    local nk=neutral_key(p);out.neutral[nk]=out.neutral[nk]or{};out.neutral[nk][#out.neutral[nk]+1]=p
                end
            elseif p.kind=='corner'then out.corners[#out.corners+1]=p
            elseif p.kind=='drive_max'then
                if out.drive_max~=nil and out.drive_max~=p.value then out.drive_conflict=true end
                out.drive_max=p.value
            end
        end
    end
    for _,out in pairs(bindings)do
        if out.drive_conflict then out.drive_max=nil end
        for key,rows in pairs(out.neutral)do out.neutral[key]=interval_tree(rows)end
    end
    return bindings
end
function P:reload()
    if type(self.load)~='function'then return false,'profile_loader_unavailable'end
    local ok,data=pcall(self.load,'FootworkCoach/lesson_profiles.json')
    if not ok or data==nil then self.status='本机证据未更新；保留已载入课题';return false,'profile_file_unavailable'end
    local value,why=M.validate(data)
    if not value then self.status='本机证据格式不符；保留已载入课题';return false,why end
    self.pack=value;self.bindings=index_profiles(value)
    self.status=#value.profiles>0 and'本机证据已载入；按版本、双方角色与控制方式核对'or'本机证据为空；使用离线来源候选'
    return true
end
function P:resolve(build,own,opponent,style)
    local key=binding_key(build,own,opponent,style)
    return U.copy(key and self.bindings[key]or empty)
end
function P:current(s,side)
    if not Core.can_advise(s and s.context)or not s.players or(side~=1 and side~=2)
        or not s.players[side]or not s.players[3-side]then return empty end
    local me,other=s.players[side],s.players[3-side]
    local key=binding_key(s.build_label or self.config.build_label,me.character,other.character,me.style)
    return key and self.bindings[key]or empty
end
local function unique(values,predicate)
    local out
    for _,p in ipairs(values)do if predicate(p)then if out then return nil,'ambiguous_profile'end;out=p end end
    return out and U.copy(out)or nil
end
function P:range(s,side)
    if side~=1 and side~=2 then return end
    local p=s and s.players and s.players[3-side]
    if not p then return end
    return unique(self:current(s,side).ranges,function(r)return r.opponent_action_id==p.action_id end)
end
function P:drive_max(s,side)return self:current(s,side).drive_max end
function P:mechanic(s,side,tag)
    return unique(self:current(s,side).mechanics,function(p)return p.tag==tag end)
end
function P:lesson(s,side,topic)
    if side~=1 and side~=2 then return end
    local p=s and s.players and s.players[side]
    if not p then return end
    return unique(self:current(s,side).lessons,function(r)return r.topic==topic and r.trigger_action_id==p.action_id end)
end
function P:corner(s,side)
    return unique(self:current(s,side).corners,function(p)return s.stage~=nil and p.stage==s.stage end)
end
function P:responses(s,side,options)
    local current=self:current(s,side)
    if not options then return U.copy(current.responses)end
    local out={by_option={}}
    local other=s.players and s.players[3-side]
    for _,option in ipairs(options)do
        local entries=current.response_options and current.response_options[option.id]
        if entries and other then out.by_option[option.id]=U.copy(entries[other.action_id]or{})end
    end
    return out
end
function P:spacing(s,side,situation)
    local current=self:current(s,side)
    if not current.neutral or not situation or not U.finite(situation.distance_native)
        or not situation.own_can_act or not situation.opponent_can_act then return{}end
    local me,other=s.players[side],s.players[3-side]
    local key=table.concat({other.action_id,other.state_name or'',me.action_id,me.state_name or''},'\0')
    local hits={};intervals_at(current.neutral[key],situation.distance_native,hits)
    if hits.overflow then return{},'overlapping_neutral_profiles_limit'end
    local out={}
    for _,p in ipairs(hits)do if Feasibility.context(p,s,side,situation)==true then out[#out+1]=p end end
    table.sort(out,function(a,b)return a.id<b.id end)
    return out
end
M.valid_actions=actions
return M
