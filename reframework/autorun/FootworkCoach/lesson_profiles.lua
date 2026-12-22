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
        response={'topic','opponent_style','own_facing_right','option_id','own_action_id','own_start_action_id','opponent_action_id','own_state','opponent_state',
            'opponent_phase','own_frame_min','own_frame_max','opponent_frame_min','opponent_frame_max',
            'own_y_min','own_y_max','opponent_y_min','opponent_y_max','own_dx_min','own_dx_max',
            'opponent_dx_min','opponent_dx_max','opponent_dy_min','opponent_dy_max',
            'distance_min','distance_max','distance_unit','range_method','facing','opponent_facing','own_ready',
            'input_frames','travel_frames','startup_frames','window_kind','opponent_ready_frame','timing_method',
            'resources','objects_count','expected_contact','command','plan_scope','plan','observed_hits','observed_frames','zero_stun_reaction','observed_active','observed_actions','blocked_action','guard_elapsed','delayed_guard','delay_test','impact_loss','target_hp'}}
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
        if p.zero_stun_reaction~=nil then
            local r=p.zero_stun_reaction
            if not p.observed_hits or not array(r,3)or not integer(r[1],0,1000000)
                or not integer(r[2],1,600)or not integer(r[3],1,600)then return false,'invalid_reaction'end
        end
        if p.observed_actions~=nil then
            if not p.observed_active or not array(p.observed_actions,601)or #p.observed_actions-1~=p.opponent_frame_min
                or p.observed_actions[#p.observed_actions]~=p.opponent_action_id then return false,'invalid_sweep_sequence'end
            for _,action in ipairs(p.observed_actions)do
                if not integer(action,0,1000000)then return false,'invalid_sweep_sequence'end
            end
        end
        if p.observed_active~=nil then
            if p.topic~='whiff'or not p.observed_hits or not array(p.observed_active,600)or #p.observed_active==0
                or not integer(p.opponent_frame_min,1,600)or p.opponent_frame_min~=p.opponent_frame_max then
                return false,'invalid_sweep_frames'
            end
            local last=-1
            for _,frame in ipairs(p.observed_active)do
                if not integer(frame,last+1,p.opponent_frame_min-1)then return false,'invalid_sweep_frames'end
                last=frame
            end
        end
        local post=p.opponent_phase=='post_block'
        local test=p.delay_test
        if test~=nil and(not post or p.delayed_guard~=nil or not array(test,3)or #test~=3
            or not integer(test[1],1,17)or(test[2]~='guard'and test[2]~='miss')
            or(test[3]~='guard'and test[3]~='miss')or(test[2]=='guard'and test[3]=='guard'))then
            return false,'invalid_delay_test'
        end
        if p.delayed_guard~=nil and(not post or not integer(p.delayed_guard,1,17))then
            return false,'invalid_delayed_guard'
        end
        if post or p.blocked_action~=nil or p.guard_elapsed~=nil then
            if not post or p.topic~='punish' or p.window_kind~='action_frame' or not p.observed_hits
                or not integer(p.blocked_action,0,1000000) or not integer(p.guard_elapsed,1,600)
                or p.own_state~='SIT' or p.opponent_state~='ATCK' then return false,'invalid_guard_observation'end
        end
        local impact=p.opponent_phase=='impact_start'
        local approach=p.opponent_phase=='air_start' or p.opponent_phase=='dash_start'
        if approach then
            local air=p.opponent_phase=='air_start'
            local steps=type(p.plan)=='table' and p.plan.steps
            local size=air and 2 or 1
            if p.topic~=(air and 'air' or 'dash') or p.window_kind~='none'
                or p.own_character~=32 or p.style~='modern' or p.opponent_style~='classic'
                or not integer(p.target_hp,8000,12000) or p.impact_loss~=nil
                or p.own_action_id~=(air and 944 or 618) or p.opponent_action_id~=(air and 37 or 17)
                or p.opponent_state~=(air and 'JUMP_NORM' or 'DASH')
                or p.opponent_frame_min~=p.opponent_frame_max or p.distance_min~=p.distance_max
                or not p.observed_frames or not p.observed_hits or p.own_facing_right~=true
                or type(p.resources)~='table' or p.resources.drive_min~=60000 or p.resources.drive_max~=60000
                or not array(steps,size) or #steps~=size or type(steps[size])~='table'
                or steps[size].relative_mask~=(air and 36 or 256) or steps[size].frames~=1
                or air and (type(steps[1])~='table' or steps[1].relative_mask~=0 or (steps[1].frames~=8 and steps[1].frames~=7
                    and not (p.opponent_character==8 and steps[1].frames==26)))
                then return false,'invalid_approach_observation'end
        elseif impact or p.impact_loss~=nil or p.target_hp~=nil then
            if not (p.opponent_character==10 and p.target_hp==nil) and not integer(p.target_hp,8000,12000) then
                return false,'invalid_opponent_hp'
            end
            if not impact or p.topic~='impact' or p.option_id~='counter_di' or p.window_kind~='none'
                or p.own_character~=32 or p.style~='modern' or p.opponent_style~='classic'
                or p.own_action_id~=855 or p.opponent_action_id~=(p.opponent_character==21 and 862 or 855) or p.opponent_state~='SPECIAL'
                or p.opponent_frame_min~=0 or p.opponent_frame_max~=0 or p.distance_min~=p.distance_max
                or not integer(p.impact_loss,1,20000) or not p.observed_frames or not p.observed_hits
                or type(p.resources)~='table' or p.resources.drive_min~=60000 or p.resources.drive_max~=60000
                or type(p.plan)~='table' or not array(p.plan.steps,1) or type(p.plan.steps[1])~='table'
                or p.plan.steps[1].relative_mask~=4096 or p.plan.steps[1].frames~=1
                then return false,'invalid_impact_observation'end
        end
        if p.observed_hits~=nil then
            local neutral=p.topic=='spacing'and p.window_kind=='none'
            local recovery=p.topic=='whiff'and p.observed_active and p.window_kind=='action_frame'and p.opponent_phase=='recovery'
            if not(neutral or recovery or post or impact or approach)or p.expected_contact~='hit'
                or not array(p.observed_hits,16)or #p.observed_hits==0 then return false,'invalid_hit_observations'end
            for _,damage in ipairs(p.observed_hits)do
                if not integer(damage,1,20000)then return false,'invalid_observed_damage'end
            end
        end
        if p.observed_frames~=nil then
            local frames=p.observed_frames
            if not p.observed_hits or not array(frames,16)or #frames~=#p.observed_hits
                or frames[1]~=p.startup_frames then return false,'invalid_contact_frames'end
            for i,t in ipairs(frames)do
                if not integer(t,1,600)or(i>1 and t<=frames[i-1])then return false,'invalid_contact_frames'end
            end
        end
        if (p.opponent_style~=nil and p.opponent_style~='classic' and p.opponent_style~='modern')
            or (p.own_facing_right~=nil and type(p.own_facing_right)~='boolean')
            or not topics[p.topic]or not text(p.option_id,128)or not text(p.own_state,128)or not text(p.opponent_state,128)
            or not integer(p.own_action_id,0,1000000)or not integer(p.own_start_action_id,0,1000000)
            or not integer(p.opponent_action_id,0,1000000)
            or not({startup=true,active=true,recovery=true,impact_start=true,air_start=true,dash_start=true,post_block=true,guard=true,hitstun=true,neutral=true})[p.opponent_phase]
            or p.distance_unit~='native_x'or p.range_method~='bounded_context_test'or p.facing~='toward'
            or(p.opponent_facing~='toward'and p.opponent_facing~='away')
            or not integer(p.objects_count,0,128)
            or(p.own_ready~='free'and p.own_ready~='tested_cancel')
            or p.timing_method~='measured_input_to_contact' then return false,'invalid_response_context'end
        for _,field in ipairs({'own_frame','opponent_frame','own_y','opponent_y','own_dx','opponent_dx','opponent_dy','distance'})do
            local lo,hi=p[field..'_min'],p[field..'_max']
            if not U.finite(lo)or not U.finite(hi)or lo>hi or math.abs(lo)>10000 or math.abs(hi)>10000
                or((field=='own_frame'or field=='opponent_frame'or field=='distance')and lo<0)
                or((field=='own_frame'or field=='opponent_frame')and not(post and field=='own_frame')and(lo%1~=0 or hi%1~=0))then return false,'invalid_response_bounds'end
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
local reach_moves={[612]={16,'弱'},[615]={128,'中'},[618]={256,'强'},[635]={18,'2 + 弱'},
    [631]={258,'2 + 强'},[640]={130,'2 + 中'},[643]={262,'3 + 强'},[661]={132,'6 + 中'},
    [663]={260,'6 + 强'},[670]={136,'4 + 中'},[674]={264,'4 + 强'}}
local function valid_reach(models)
    if not array(models,32)then return false end
    local seen={}
    for _,m in ipairs(models)do
        if not keys(m,{build=true,action=true,mask=true,command=true,samples=true,sweep=true,uncertain=true,
            evidence_level=true,runtime_verified=true,counter_verified=true})then return false end
        local move=reach_moves[m.action]
        if not move or m.mask~=move[1]or m.command~=move[2]or m.evidence_level~='reference'
            or m.runtime_verified~=false or m.counter_verified~=false or not integer(m.samples,3,1000000)
            or not text(m.build,64)or not m.build:match('^steam%-build:%d+$')
            or not array(m.sweep,120)or #m.sweep==0 then return false end
        if m.uncertain~=nil then
            if not array(m.uncertain,256)then return false end
            for _,v in ipairs(m.uncertain)do
                if not array(v,3)or not integer(v[1],0,255)or not integer(v[2],0,1000000)
                    or not U.finite(v[3])or v[3]<0 or v[3]>100 then return false end
            end
        end
        local id=m.build..'/'..m.action
        if seen[id]then return false end
        seen[id]=true
        local last=0
        for _,row in ipairs(m.sweep)do
            if not array(row,2)or not integer(row[1],last+1,120)or not array(row[2],64)or #row[2]==0 then return false end
            last=row[1]
            for _,box in ipairs(row[2])do
                if not array(box,4)or #box~=4 then return false end
                for _,v in ipairs(box)do if not U.finite(v)or math.abs(v)>100 then return false end end
                if box[1]>=box[2]or box[3]>=box[4]then return false end
            end
        end
    end
    return true
end
function M.validate(data)
    if not keys(data,{schema=true,profiles=true,reach=true,cancels=true})or data.schema~=M.schema or not array(data.profiles,4096)then return nil,'invalid_profile_pack'end
    if data.cancels~=nil and not require('FootworkCoach/lesson_cancel').validate(data.cancels,array,integer,keys)then
        return nil,'invalid_cancel_evidence'
    end
    if data.reach~=nil and not valid_reach(data.reach)then return nil,'invalid_reach_model'end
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
        if not out then out={ranges={},lessons={},mechanics={},corners={},responses={},response_options={},neutral={},sweeps={}};bindings[key]=out end
        local p=U.copy(raw);p.evidence_level=p.evidence.level;p.verified=p.evidence.level=='game_verified'
        if p.kind=='mechanic'then out.mechanics[#out.mechanics+1]=p
        elseif p.verified then
            if p.kind=='range'then out.ranges[#out.ranges+1]=p
            elseif p.kind=='lesson'then out.lessons[#out.lessons+1]=p
            elseif p.kind=='response'then
                out.responses[#out.responses+1]=p
                if p.observed_active then
                    local id=p.opponent_action_id
                    out.sweeps[id]=out.sweeps[id]or{}
                    table.insert(out.sweeps[id],p)
                end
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
function P:sweep(s,side,attack)
    if not attack or attack.contact or not attack.active_frames then return end
    local current=self:current(s,side)
    local other=s.players[3-side]
    local entries=current.sweeps and current.sweeps[other.action_id]
    if not entries or other.state_name~='ATCK'or attack.action~=other.action_id then return end
    for _,p in ipairs(entries)do
        if other.style==p.opponent_style and other.action_frame==p.opponent_frame_min
            and attack.last_frame==other.action_frame and #attack.active_frames==#p.observed_active then
            local same=true
            for i,t in ipairs(p.observed_active)do if attack.active_frames[i]~=t then same=false;break end end
            for i,action in ipairs(attack.sequence)do
                if action~=(p.observed_actions and p.observed_actions[i]or p.opponent_action_id)then same=false;break end
            end
            if same then return attack.active_frames end
        end
    end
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
-- Read-only projection. Never index these as training responses or input plans.
local function first_overlap(model,x,hurt)
    for _,row in ipairs(model.sweep)do
        for _,a in ipairs(row[2])do
            for _,b in ipairs(hurt)do
                if x+a[1]<=b.right and x+a[2]>=b.left and a[3]<=b.top and a[4]>=b.bottom then return row[1]end
            end
        end
    end
end
function P:projection(s,side,motion,misses_crouch)
    if not self.pack.reach or not Core.allowed(s and s.context)or s.context.mode~=2 or s.paused
        or s.recording_playing or not s.players or (side~=1 and side~=2) or not s.battle_instance or not s.segment_key
        or not s.objects or not s.objects.known or s.objects.count~=0 or not motion or motion.dx~=0 then return end
    local a,b=s.players[side],s.players[3-side]
    if not a or not b or a.character~=32 or a.style~='modern'or type(a.facing_right)~='boolean'or b.facing_right~=not a.facing_right
        or not U.finite(a.x)or not U.finite(b.x)or a.x==b.x or a.facing_right~=(a.x<b.x) or a.y~=0 or a.input_absolute~=0
        or a.state_name~='FOOTWORK'or(a.action_id~=11 and a.action_id~=1 and a.action_id~=2)
        or a.hitstop~=0 or a.hitstun~=0 or a.blockstun~=0 or b.hitstop~=0 then return end
    local boxes=b.boxes
    if not boxes or boxes.complete~=true or boxes.errors~=0 or not array(boxes.hurt,64)or #boxes.hurt==0 then return end
    for _,v in ipairs(boxes.hurt)do
        if type(v)~='table'or not U.finite(v.left)or not U.finite(v.right)or not U.finite(v.top)
            or not U.finite(v.bottom)or v.left>=v.right or v.bottom>=v.top then return end
    end
    local x,hurt=a.x,boxes.hurt
    if not a.facing_right then
        x,hurt=-x,{}
        for i,v in ipairs(boxes.hurt)do
            hurt[i]={left=-v.right,right=-v.left,bottom=v.bottom,top=v.top}
        end
    end
    local distance=math.abs(b.x-a.x)
    local hits,raw,uncertain,excluded,known={},{},{},{},false
    for _,m in ipairs(self.pack.reach)do
        if m.build==s.build_label then
            known=true
            local elapsed=first_overlap(m,x,hurt)
            -- Both D5 crouching Ken traces at 2.14230057 resolve on 16,
            -- despite overlap on 15. Older packs warn only from 2.1545.
            local disputed=m.build=='steam-build:26450656' and m.action==618
                and b.character==10 and b.style=='classic' and b.action_id==4
                and b.state_name=='SIT' and b.y==0 and distance>=2.14230057-.00001
            for _,v in ipairs(m.uncertain or{})do
                if b.character==v[1]and b.action_id==v[2]and distance>=v[3]-.00001 then disputed=true end
            end
            if elapsed then
                local entry={frame=elapsed,command=m.command,action=m.action}
                raw[#raw+1]=entry
                if b.state_name=='SIT'and b.y==0 and misses_crouch and misses_crouch[tostring(m.action)]then
                    excluded[#excluded+1]=m.command
                elseif disputed then uncertain[#uncertain+1]=m.command else hits[#hits+1]=entry end
            end
        end
    end
    if known then
        table.sort(hits,function(l,r)
            if l.frame==r.frame then return l.command<r.command end
            return l.frame<r.frame
        end)
        local lines,line={},'预计相交'
        for _,hit in ipairs(hits)do
            local label=hit.command..' '..hit.frame..'F'
            if #line+#label>41 then lines[#lines+1]=line;line=label
            else line=line..' · '..label end
        end
        lines[#lines+1]=line
        return {frame=s.frame,segment_key=s.segment_key,battle_instance=s.battle_instance,
            intersections=raw,displayed=hits,label=string.format('间距 %.2f · 若对方受击框不变',distance),
            detail=(#hits>0 and table.concat(lines,'\n')or((#uncertain>0 or #excluded>0)and'暂无可靠交点'or'已测招式均未相交'))
                ..(#excluded>0 and('\n资料注明打不到蹲姿 · '..table.concat(excluded,' / '))or'')
                ..(#uncertain>0 and('\n实测有偏差 · '..table.concat(uncertain,' / '))or'')}
    end
end
M.valid_actions=actions
return M
