-- Offline conditional suggestions. Source tables do not become confirmed range,
-- recovery, cancel or invulnerability evidence merely because a name matches.
local U=require('FootworkCoach/util')
local Ref=require('FootworkCoach/reference')
local Observer=require('FootworkCoach/lesson_observer')
local Commands=require('FootworkCoach/lesson_commands')
local Core=require('FootworkCoach/core')
local Contact=require('FootworkCoach/contact')
local Geometry=require('FootworkCoach/geometry')
local Traits=require('FootworkCoach/lesson_move_traits')
local Feasibility=require('FootworkCoach/lesson_feasibility')
local Cancel=require('FootworkCoach/lesson_cancel')
local M={};local A={};A.__index=A
M.topics={{'whiff','差合'},{'punish','防后选择'},{'spacing','进退停步'},{'air','对空'},
    {'impact','返 DI'},{'dash','截前冲 / 绿冲'},{'confirm','命中确认'},{'pressure','压制与防守'},{'resource','资源与角落'},
    {'projectile','飞行道具应对'}}
M.topic_help={whiff='区分已经接触与收招候选；有完整几何观测时显示间距证据',punish='比较本次双方可动状态，再列出发生帧满足的条件选项',
    spacing='避开有效拳脚后练停步；实测距离边界只用于对应课题',air='离地后显示普通技及明确对空无敌、反击属性的来源选项',
    impact='显示返 DI、近身投及来源破甲/反击选项；时机与距离仍按实际结果观察',dash='识别普通前冲、裸绿冲与取消绿冲的来源动作',
    confirm='实际命中后显示离线来源的后续路线；有测量窗口才判漏接',pressure='被防后记录双方何时恢复，提示防守与后续选择',
    resource='Drive 归零无需猜单位；低资源和角落边界使用本机题库',
    projectile='新增物件与飞行道具招式来源吻合时，显示吸收、无敌与防守条件；物件归属仍未知'}
function M.new(config,pack,commands)
    local reference=pack and Ref.new(pack.curriculum)
    local self=setmetatable({config=config or{},reference=reference,commands=commands,starts={},indexes={},command_indexes={}},A)
    self.status=reference and'已载入离线参考；射程、状态与版本需核对'or'离线招式资料不可用'
    return self
end
function A:set_profiles(profiles)self.profiles=profiles;return self end
function A:set_routes(routes)self.routes=routes;return self end
function A:reset()self.pressure=nil;self.cancel_sample=nil;self.projection=nil;self.previous=nil;self.motion=nil;self.spacing_cell=nil;self.starts={};self.blocked={};self.attacks={};self.retreat_stall={}end
local function call(object,name,...)
    if not object or type(object[name])~='function'then return end
    local ok,value=pcall(object[name],object,...);if ok then return value end
end
function A:row(p)
    if not self.reference then return end
    return self.reference:unique(p.character,p.action_id,p.style)
end
function A:mechanic(s,side,tag)
    local p=s.players[3-side]
    for _,name in ipairs(tag=='drive_rush'and{'raw_drive_rush','cancel_drive_rush'}or{tag})do
        local profile=call(self.profiles,'mechanic',s,side,name)
        if profile and profile.actor~='own'and profile.actions and profile.actions[tostring(p.action_id)]then return profile.evidence_level or'observed'end
    end
    local command=self:command(p)
    if(tag=='dash'and command=='66')or(tag=='drive_rush'and(command=='DRC'or command=='RAW DR'))
        or(tag=='impact'and command=='DI')then return'conditional_reference'end
end
function A:command(p)
    local c=self.commands and self.commands.characters[tostring(p.character)]
    local row=c and c.actions[tostring(p.action_id)]
    return row and row.classic
end
function A:command_ids(character,command)
    local cid=tostring(character);local index=self.command_indexes[cid]
    if not index then
        index={};self.command_indexes[cid]=index
        local c=self.commands and self.commands.characters[cid]
        for id,action in pairs(c and c.actions or{})do if action.classic then
            index[action.classic]=index[action.classic]or{};index[action.classic][tostring(id)]=true
        end end
    end
    return index[command]
end
local function canonical(v)return type(v)=='string'and v:upper():gsub('[%s+]','')or nil end
-- Build once for a character actually used by a lesson. Nothing here depends
-- on a frame, resources or an opponent; replacing the pack creates a new A.
function A:index(character)
    local c,key;if self.reference then c,key=self.reference:character(character)end
    if not c then return end
    if self.indexes[key]then return self.indexes[key]end
    local index={character=c,misses_crouch={},actions={},normals={},templates={},plans={},rows={}}
    local counts,source_notations={},{}
    for _,row in ipairs(c.moves)do
        index.actions[row.id]={}
        index.rows[row.id]=row
        local n=canonical(row.notation);if n then counts[n]=(counts[n]or 0)+1 end
        if row.group=='normal'and row.ground_normal and U.finite(row.startup)and row.startup>0 then
            index.normals[#index.normals+1]=row
        end
    end
    for action,link in pairs(c.action_links)do
        if #link.moves==1 then
            local id=link.moves[1]
            index.actions[id][tostring(action)]=true
            if Traits.analyze(index.rows[id]).misses_crouch then index.misses_crouch[tostring(action)]=true end
        end
    end
    local catalog=self.commands and self.commands.characters[tostring(c.character_id)]
    for action,value in pairs(catalog and catalog.actions or{})do
        local n=canonical(value.classic)
        if n then source_notations[n]=source_notations[n]or{};source_notations[n][tostring(action)]=true end
    end
    for _,row in ipairs(c.moves)do
        local ids=index.actions[row.id];local n=canonical(row.notation)
        -- Keep exact generic notation only when its source row is unique.
        -- State suffixes and ambiguous variants are never collapsed.
        if not next(ids)and n and counts[n]==1 then
            for action in pairs(source_notations[n]or{})do ids[action]=true end
        end
    end
    table.sort(index.normals,function(a,b)return a.startup==b.startup and a.id<b.id or a.startup<b.startup end)
    self.indexes[key]=index;return index
end
function A:source_option(me,id)
    local index=self:index(me.character);local row=index and index.rows[id]
    if not row or(me.style~='classic'and(me.style~='modern'or row.modern_status~='listed'))then return end
    local ids=index.actions[id]
    if not ids or not next(ids)then return end
    local command=me.style=='classic'and row.notation or table.concat(row.modern_routes or{},' / ')
    if not command or command==''then command=row.modern or'输入待核对'end
    return{id=row.id,title=row.name,command=command,startup=row.startup,condition='本机课题按当前距离与状态逐项核对',
        source_only=true,certainty='conditional_reference',source_traits=Traits.analyze(row),steps={{actions=U.copy(ids)}}}
end
function A:action_set(character,id)
    local index=self:index(character)
    return U.copy(index and index.actions[id]or{})
end
function A:input_plan(me,ids,notation)
    if me.style=='classic'then return Commands.classic(notation)end
    if me.style~='modern'then return end
    local c=self.commands and self.commands.characters[tostring(me.character)]
    local routes={}
    for id in pairs(ids)do
        local action=c and c.actions[tostring(id)]
        if action then for _,field in ipairs({'modern_routes','modern_display_routes','motion_routes'})do
            for _,route in ipairs(action[field]or{})do
                if #routes>=64 then return end
                routes[#routes+1]=route
            end
        end end
    end
    return Commands.modern(routes)
end
function A:row_plan(me,index,row)
    local plans=index.plans[me.style]
    if not plans then plans={};index.plans[me.style]=plans end
    if plans[row.id]==nil then plans[row.id]=self:input_plan(me,index.actions[row.id],row.notation)or false end
    return plans[row.id]or nil
end
function A:normal_options(me,window,notation_filter)
    local out={}
    if me.style~='classic'and me.style~='modern'then return out end
    local index=self:index(me.character);if not index then return out end
    local templates=index.templates[me.style]
    if not templates then
        templates={};index.templates[me.style]=templates
        for _,r in ipairs(index.normals)do if me.style=='classic'or r.modern_status=='listed'then
            local ids=index.actions[r.id]
            if next(ids)then
                local command=me.style=='classic'and r.notation or(table.concat(r.modern_routes or{},' / '))
                if me.style=='modern'and command==''then command=r.modern end
                templates[#templates+1]={row=r,option={id=r.id,title=r.name,command=command or'该控制方式输入待核对',startup=r.startup,
                    condition='资料候选：确认够得到、状态与版本相符，且对方没有取消或派生',
                    certainty='conditional_reference',source_only=true,steps={{actions=ids}},
                    source_traits=Traits.analyze(r),
                    plan=self:row_plan(me,index,r)}}
            end
        end end
    end
    for _,entry in ipairs(templates)do
        local r=entry.row
        if(not window or r.startup<=window)and(not notation_filter or notation_filter[r.notation_key])then
            out[#out+1]=U.copy(entry.option);if #out>=30 then break end
        end
    end
    return out
end
local function append_options(out,more)
    local ids={};for _,o in ipairs(out)do ids[o.id]=true end
    for _,o in ipairs(more)do if #out<30 and not ids[o.id]then out[#out+1]=o;ids[o.id]=true end end
end
function A:trait_options(me,purpose,target_traits)
    local out={}
    if me.style~='classic'and me.style~='modern'then return out end
    local index=self:index(me.character);if not index then return out end
    if not index.traits then
        index.traits={air={},projectile={},impact={}}
        for _,row in ipairs(index.character.moves)do
            local traits=Traits.analyze(row)
            for name,entries in pairs(index.traits)do if Traits.matches(traits,name)then
                entries[#entries+1]={row=row,traits=traits}
            end end
        end
    end
    for _,entry in ipairs(index.traits[purpose]or{})do
        local row,traits=entry.row,entry.traits
        if me.style=='classic'or row.modern_status=='listed'then
            local available,unknown=Traits.availability(traits,me)
            if(purpose=='air'and traits.ground_target_only)or(purpose=='impact'and traits.air_target_only)then available=false end
            if purpose=='projectile'and target_traits then
                if(traits.cannot_absorb_multi and target_traits.projectile_hits and target_traits.projectile_hits>1)
                    or(traits.cannot_absorb_super and target_traits.super_projectile)then available=false end
            end
            local ids=available and index.actions[row.id]or{}
            local knowledge_only=available and not next(ids)and row.move_type=='throw'and Commands.classic(row.notation)~=nil
            if available and(next(ids)or knowledge_only)then
                local command=me.style=='classic'and row.notation or table.concat(row.modern_routes or{},' / ')
                if not command or command==''then command=row.modern or'输入方式待核对'end
                local condition='来源属性：'..tostring(traits.proofs[1]or(row.move_type=='throw'and'投技需贴近，不能用来源射程保证现在够到'or'性质待核对'))
                local limit=traits.limits[1]
                for _,note in ipairs(traits.limits)do
                    local text=note:lower()
                    if(purpose=='projectile'and text:find('projectile',1,true))
                        or(purpose=='air'and(text:find('cross-up',1,true)or text:find('air',1,true)))then limit=note;break end
                end
                if limit then condition=condition..'；限制：'..limit end
                if unknown then condition=condition..'；'..unknown..'（只显示知识选项）'end
                if knowledge_only then condition=condition..'；动作编号尚未对应：只做知识说明，不演示、不评分'end
                condition=condition..'；距离、朝向、版本与发动时机仍需在本机核对'
                out[#out+1]={id=row.id,title=row.name..(knowledge_only and'（知识）'or''),command=command,startup=row.startup,condition=condition,
                    certainty='conditional_reference',steps={{actions=U.copy(ids)}},source_traits=U.copy(traits),
                    availability_unknown=unknown,knowledge_only=knowledge_only or nil,
                    plan=not unknown and not knowledge_only and U.copy(self:row_plan(me,index,row))or nil}
            end
        end
    end
    table.sort(out,function(a,b)
        if(a.availability_unknown==nil)~=(b.availability_unknown==nil)then return a.availability_unknown==nil end
        local aw=a.source_traits.invulnerability_window;local bw=b.source_traits.invulnerability_window
        local af=aw and aw.first or math.huge;local bf=bw and bw.first or math.huge
        if af~=bf then return af<bf end
        local ast=a.startup or math.huge;local bst=b.startup or math.huge
        return ast~=bst and ast<bst or ast==bst and a.id<b.id
    end)
    while #out>10 do table.remove(out)end
    return out
end
local function movement(kind,title,command,condition)
    return{id=kind,title=title,command=command,condition=condition,certainty='movement_only',
        steps={kind=='guard'and{contact='block_received'}or{movement=kind}},plan=Commands.direction(kind,kind=='guard'and 12 or 1)}
end
function A:situation(s,side,previous)
    local me,other=s.players[side],s.players[3-side]
    local out=Feasibility.situation(s,side,self:row(me),self:row(other),previous)
    local active=call(self.profiles,'sweep',s,side,self.attacks and self.attacks[3-side])
    if active then
        out.observed_active=U.copy(active);out.observed_actions=U.copy(self.attacks[3-side].sequence);out.opponent_phase='recovery';out.timing_basis='measured_sweep'
    end
    local block=self.blocked and self.blocked[side]
    if block and block.own_free==s.frame and not block.other_free and other.state_name=='ATCK'
        and me.input_relative==10 and block.frame<s.frame then
        out.blocked_action=block.action;out.guard_elapsed=s.frame-block.frame
    end
    local motion=self.motion
    if out.opponent_dx==nil and motion and motion.frame==s.frame and motion.segment_key==s.segment_key
        and motion.battle_instance==s.battle_instance then
        local matches=true
        for i,p in ipairs(s.players)do
            local observed=motion.players[i]
            if not observed or observed.x~=p.x or observed.y~=p.y or observed.action_id~=p.action_id
                or observed.action_frame~=p.action_frame then matches=false end
        end
        if matches then
            out.own_dx=motion.players[side].dx;out.opponent_dx=motion.players[3-side].dx;out.opponent_dy=motion.players[3-side].dy
        end
    end
    return out
end
function A:make(s,side,topic,title,options,reason,previous)
    local me,other=s.players[side],s.players[3-side]
    local source_reason=reason
    local source_options=U.copy(options)
    local situation=self:situation(s,side,previous)
    local responses=call(self.profiles,'responses',s,side,options)or{}
    local range=call(self.profiles,'range',s,side)
    local usable,knowledge={},{};local attacks=0
    for _,option in ipairs(options)do
        if option.source_traits then
            local available,unknown=Traits.availability(option.source_traits,me)
            if other.state_name=='SIT'and other.y==0 and option.source_traits.misses_crouch then
                available=false;unknown='资料注明不能命中蹲姿'
            end
            option.availability_unknown=unknown
            if not available then option.availability_unknown=unknown or'当前招式资源或状态不符'end
        end
        local f,profile=Feasibility.assess(s,side,topic,option,situation,responses,range)
        option.feasibility=f
        if f.applicable and not option.knowledge_only then
            -- Input recognition must have been tested for this action and this
            -- context. A structurally compiled source recipe is insufficient.
            option.plan=profile.plan and U.copy(profile.plan)or nil
            option.command=profile.command or option.command
            option.source_only=nil;option.certainty='local_context_test'
            if #option.steps>1 then
                local followup=U.copy(option);followup.id='followup:'..option.id
                followup.plan=nil;followup.knowledge_only=true
                followup.feasibility={status='unknown',summary='完整后续路线待测',reason='本机契约只验证首个响应；后续动作的距离、取消与资源尚未逐步验证'}
                knowledge[#knowledge+1]=followup
                option.title=option.title..'（只验证首个响应）'
                option.command=profile.command or('本机首响应 #'..profile.own_action_id)
            end
            option.steps={{actions={[tostring(profile.own_action_id)]=true}},{contact=profile.expected_contact}}
            usable[#usable+1]=option;attacks=attacks+1
        elseif f.movement_only and situation.own_can_act then usable[#usable+1]=option
        else
            option.plan=nil;option.knowledge_only=true;knowledge[#knowledge+1]=option
        end
    end
    if attacks==0 and(topic=='whiff'or topic=='punish'or topic=='dash'or topic=='air'or topic=='impact')then
        reason=reason..'；未确认本距离能打回，保留位置'
    end
    return{id=table.concat({s.segment_key,topic,side,self.starts[3-side]or s.frame,self.starts[side]or s.frame},':'),
        side=side,topic=topic,title=title,options=usable,knowledge_options=knowledge,situation=situation,
        reason=reason,opponent_action=other.action_id,
        opponent_name=(self:row(other)or{}).name,own_character=me.character,opponent_character=other.character,
        frame=s.frame,source_frame=s.source_frame,conditional=true,knowledge_source='FAT / SF6_Tools（离线快照）',
        build_label=s.build_label or self.config.build_label,
        requires_revalidation=true,_source_options=source_options,_source_reason=source_reason,
        _binding={battle_instance=s.battle_instance,segment_key=s.segment_key,round=s.round,mode=s.context.mode,build=s.build_label or self.config.build_label,
            frame=s.frame,opponent_action=other.action_id,opponent_action_frame=other.action_frame,
            opponent_start=self.starts[3-side],opponent_phase=situation.opponent_phase,
            own_character=me.character,own_style=me.style,opponent_character=other.character,opponent_style=other.style}}
end
function A:revalidate(point,s)
    if not Core.allowed(s and s.context)or not s.paused or type(s.players)~='table'
        or type(point)~='table'or(point.side~=1 and point.side~=2)then return nil,'paused_context_unavailable'end
    local b=point._binding;local me,other=s.players[point.side],s.players[3-point.side]
    if not b or not me or not other or s.battle_instance~=b.battle_instance or s.segment_key~=b.segment_key
        or(s.build_label or self.config.build_label)~=b.build
        or s.round~=b.round or s.context.mode~=b.mode or me.character~=b.own_character or me.style~=b.own_style
        or other.character~=b.opponent_character or other.style~=b.opponent_style then return nil,'opportunity_context_changed'end
    if not U.finite(s.frame)or s.frame<b.frame or other.action_id~=b.opponent_action
        or not U.finite(other.action_frame)or not U.finite(b.opponent_action_frame)
        or other.action_frame<b.opponent_action_frame or self.starts[3-point.side]~=b.opponent_start then
        return nil,'opponent_action_occurrence_changed'
    end
    if s.frame>b.frame and(not self.previous or self.previous.frame<s.frame-1)then return nil,'opportunity_observation_gap'end
    if self:situation(s,point.side,self.previous).opponent_phase~=b.opponent_phase then return nil,'opportunity_phase_changed'end
    if point.topic=='whiff'and self.attacks[3-point.side]and self.attacks[3-point.side].contact then return nil,'opponent_contact_changed'end
    if type(point._source_options)~='table'or #point._source_options>32 then return nil,'opportunity_candidates_unavailable'end
    local refreshed=self:make(s,point.side,point.topic,point.title,U.copy(point._source_options),
        point._source_reason or point.reason,self.previous)
    if point.cancel_source then
        local option=Cancel.option(self,s,point.side)
        if not option or option.feasibility.profile_id~=point.cancel_source then return nil,'cancel_timing_changed'end
        refreshed.options={option};refreshed.cancel_source=point.cancel_source
    end
    refreshed.id=point.id;refreshed.timing=U.copy(point.timing)
    if refreshed.timing then
        refreshed.timing.own_can_act=refreshed.situation.own_can_act
        refreshed.timing.opponent_can_act=refreshed.situation.opponent_can_act
        refreshed.timing.remaining_animation=refreshed.situation.remaining_animation
    end
    if point.geometry and point.geometry.basis=='all_source_active_frames_observed'
        and s.objects and s.objects.known==true and s.objects.count==0 then refreshed.geometry=U.copy(point.geometry)end
    refreshed.source_projectile_traits=U.copy(point.source_projectile_traits)
    if #refreshed.options>0 then refreshed.followup=U.copy(point.followup)end
    return refreshed
end
-- Track this exact action occurrence. A connected move must never reappear as
-- a whiff opportunity after hitstop. Missing frames reset the entire ledger.
function A:track(s,old)
    self.attacks=self.attacks or{};self.blocked=self.blocked or{};self.retreat_stall=self.retreat_stall or{}
    for i,p in ipairs(s.players)do
        local previous=old and old.players[i]
        local started=not previous or p.action_id~=previous.action_id
            or(U.finite(p.action_frame)and U.finite(previous.action_frame)and p.action_frame<previous.action_frame)
            or(self.attacks[i]and(self.attacks[i].character~=p.character or self.attacks[i].style~=p.style))
        local prior=self.attacks[i]
        if started then
            self.starts[i]=s.frame
            self.attacks[i]={action=p.action_id,first=s.frame,samples={},sample_count=0,separated=true,
                row=self:row(p),character=p.character,style=p.style}
        end
        local a=self.attacks[i]
        if started and previous and prior and prior.active_frames and not prior.contact
            and prior.character==p.character and prior.style==p.style and p.action_frame==prior.last_frame+1 then
            a.sequence=prior.sequence;a.active_frames=prior.active_frames;a.last_frame=prior.last_frame
        end
        if p.state_name=='ATCK'and p.boxes and p.boxes.complete and p.boxes.errors==0
            and type(p.boxes.strike)=='table'and U.finite(p.action_frame)and p.action_frame<=600
            and((started and p.action_frame==0)or(a.active_frames and p.action_frame==a.last_frame+1))then
            a.active_frames=a.active_frames or{};a.last_frame=p.action_frame
            a.sequence=a.sequence or{};a.sequence[#a.sequence+1]=p.action_id
            if #p.boxes.strike>0 then table.insert(a.active_frames,p.action_frame)end
        else a.active_frames=nil end
        local target=s.players[3-i];local target_before=old and old.players[3-i]
        if a and target_before then
            local contact=Contact.classify(target,target_before)
            if contact then a.contact=Contact.merge(a.contact,contact)end
            local r=a.row
            if r and U.finite(r.startup)and U.finite(r.active)and r.active>=1 and r.active<=600
                and U.finite(p.action_frame)and p.action_frame>=r.startup and p.action_frame<r.startup+r.active then
                if not a.samples[p.action_frame]then
                    local geometry=Geometry.compare(p.boxes,target.boxes)
                    a.samples[p.action_frame]=true;a.sample_count=a.sample_count+1
                    if not geometry.known or geometry.overlap then a.separated=false end
                end
            end
        end
        if old and U.finite(p.blockstun)and U.finite(previous.blockstun)and p.blockstun>previous.blockstun then
            self.blocked[i]={row=self:row(target),action=target.action_id,frame=s.frame}
        end
        local b=self.blocked[i]
        if b then
            if Observer.free(p)and not b.own_free then b.own_free=s.frame end
            if Observer.free(target)and not b.other_free then b.other_free=s.frame end
        end
        -- Detect the observable problem without inventing stage coordinates or
        -- declaring that a training-position lock is necessarily a corner.
        local target_previous=old and old.players[3-i]
        if previous and target_previous and Observer.free(p)and Observer.free(target)
            and(p.state_name=='WALK'or p.state_name=='DUCK_WALK')
            and U.finite(p.input_relative)and U.has(p.input_relative,8)
            and U.finite(p.x)and U.finite(previous.x)and U.finite(target.x)and U.finite(target_previous.x)
            and math.abs(p.x-previous.x)<0.0001 and math.abs(target.x-target_previous.x)<0.0001 then
            self.retreat_stall[i]=(self.retreat_stall[i]or 0)+1
        else self.retreat_stall[i]=0 end
    end
end
local previous_fields={'action_id','action_frame','blockstun','hitstun','hitstop','hp','x','y','state_name','drive','boxes','input_relative'}
function A:update(s,side,topics,can_offer)
    if not Core.can_advise(s and s.context)then self:reset();return end
    if not s.players or(side~=1 and side~=2)or not s.players[side]or not s.players[3-side]
        or not U.finite(s.frame)or s.paused then return end
    local old=self.previous
    if old and old.frame==s.frame and old.segment_key==s.segment_key then return end
    if old and(s.segment_key~=old.segment_key or s.battle_instance~=old.battle_instance or s.frame~=old.frame+1)then old=nil;self:reset()end
    local me,other=s.players[side],s.players[3-side]
    self:track(s,old)
    self.motion={frame=s.frame,segment_key=s.segment_key,battle_instance=s.battle_instance,players={}}
    for i,p in ipairs(s.players)do
        local before=old and old.players[i]
        self.motion.players[i]={x=p.x,y=p.y,action_id=p.action_id,action_frame=p.action_frame,
            dx=before and U.finite(p.x)and U.finite(before.x)and p.x-before.x or nil,
            dy=before and U.finite(p.y)and U.finite(before.y)and p.y-before.y or nil}
    end
    self.previous={frame=s.frame,segment_key=s.segment_key,battle_instance=s.battle_instance,players={},
        objects=s.objects and{known=s.objects.known,count=s.objects.count}or nil}
    for i,p in ipairs(s.players)do local copy={};for _,k in ipairs(previous_fields)do copy[k]=p[k]end;self.previous.players[i]=copy end
    self.projection=nil
    local cancel_index=Cancel.track(self,s,side,can_offer and topics and topics.confirm)
    if not old or not can_offer then self.pressure=nil;return end
    -- A blocked strike can still be in hitstop. Defer movement to the first
    -- free frame of this attack only. A later block refreshes the evidence.
    local pressed=self.pressure
    self.pressure=nil
    local pressure_ready=false
    if topics.pressure then
        if Contact.classify(other,old.players[3-side])=='block'then
            if Observer.free(me)then pressure_ready=true
            elseif me.state_name=='ATCK' and me.hitstun==0 and me.blockstun==0 then
                self.pressure={side=side,first=self.starts[side],character=me.character,style=me.style}
            end
        elseif pressed and side==pressed.side and me.character==pressed.character and me.style==pressed.style
            and me.hitstun==0 and me.blockstun==0 and other.hitstun==0
            and not Contact.classify(other,old.players[3-side])then
            if Observer.free(me)then pressure_ready=true
            elseif me.state_name=='ATCK' and self.starts[side]==pressed.first then self.pressure=pressed end
        end
    end
    if cancel_index==24 then
        local option=Cancel.option(self,s,side)
        if option then
            local losses=table.concat(self.cancel_sample.entry.damage,'+')
            local p=self:make(s,side,'confirm','站重脚命中 '..losses..' · 练习取消',{},
                '同距离起手、逐段掉血、停顿和能量与本机记录一致。仅验证进入超必杀',old)
            p.cancel_source=option.feasibility.profile_id;p.options={option}
            return p
        end
    end
    if topics.spacing then
        local index=other.state_name=='SIT'and other.y==0 and self:index(me.character)
        self.projection=call(self.profiles,'projection',s,side,self.motion.players[side],index and index.misses_crouch)
    end
    local options,topic,title,reason,timing,geometry,projectile_traits
    local row=self.attacks[3-side]and self.attacks[3-side].row;local free=Observer.free(me)
    if not topics.spacing or not free or not Observer.free(other)then self.spacing_cell=nil end
    if topics.punish and free and old.players[side].blockstun and old.players[side].blockstun>0 and me.blockstun==0 then
        topic='punish';title='防御结束：先核对谁能行动'
        local other_free=Observer.free(other)==true
        local remaining=not other_free and U.finite(other.action_total)and U.finite(other.action_frame)
            and math.max(0,other.action_total-other.action_frame)or nil
        local blocked=self.blocked[side];local source=blocked and blocked.row
        timing={own_can_act=true,opponent_can_act=other_free,remaining_animation=remaining,
            own_first_actionable_frame=blocked and blocked.own_free,opponent_first_actionable_frame=blocked and blocked.other_free,
            basis='observed_state_and_animation',runtime_verified=false}
        if blocked and blocked.other_free and blocked.own_free then timing.observed_lead=blocked.other_free-blocked.own_free end
        options=other_free and{}or self:normal_options(me)
        options[#options+1]=movement('guard','继续防守，留意取消或派生','后 / 下后','不能仅凭基础负帧保证确反；当前收招、射程和状态仍需核对')
        if other_free then
            options[#options+1]=movement('stop','先停步，观察对方选择','松开方向','双方已可行动，不能把先按一拳叫作保证确反')
            title='防御结束：对手也已能行动'
            reason='本次双方都已恢复可动；不把待机动画剩余帧当成确反窗口'
        else reason='已观察到本次防御硬直结束；按对方当前动画余量筛候选，取消或派生仍可能改变窗口'end
        if source then reason=source.name..' · 来源基准被防 '..tostring(source.raw_on_block or'未知')..'F；'..reason end
    elseif topics.air and free and U.finite(other.y)and U.finite(old.players[3-side].y)and other.y>0.08 and old.players[3-side].y<=0.08 then
        topic='air';title='对手离地：观察落点与出手时机'
        options=self:normal_options(me,nil,{['2HP']=true})
        append_options(options,self:trait_options(me,'air'))
        options[#options+1]=movement('guard','落点不合适时先防住','后 / 下后','对空角度、无敌与落点需确认，不能看到跳跃就保证升龙命中')
        reason='基于已经发生的离地，不预测对手下一招'
    elseif topics.dash and free and self.starts[3-side]==s.frame and(self:mechanic(s,side,'dash')or self:mechanic(s,side,'drive_rush'))then
        topic='dash';title='对手接近：截停或守住位置';options=self:normal_options(me)
        options[#options+1]=movement('guard','先守住，防止撞进攻击','后 / 下后','取消绿冲、普通前冲与不同距离需要分别核对')
        reason=(self:mechanic(s,side,'drive_rush')and'动作目录匹配到绿冲来源候选；'or'动作目录匹配到普通前冲来源候选；')..'截停仍取决于剩余时间与距离，不从 DP 猜绿冲'
    elseif topics.impact and free and self.starts[3-side]==s.frame and self:mechanic(s,side,'impact')then
        topic='impact';title='对手 DI 候选：能行动时返 DI'
        local ids=U.copy(self:command_ids(me.character,'DI')or{})
        options={}
        if next(ids)then
            options[1]={id='counter_di',title='返 DI',command=me.style=='classic'and'HP + HK'or'DI（按游戏内绑定）',
                condition='确认可以行动、输入映射与 DI 状态相符；角落、取消和时间窗需核对',
                certainty='conditional_reference',steps={{actions=ids}},plan=me.style=='classic'and Commands.classic('DI')or nil}
        end
        append_options(options,self:trait_options(me,'impact'))
        reason='来源可能包含 DI 变体；返 DI、贴近投和破甲/反击属性分别有输入、距离、资源与时机条件'
        if #options==0 then topic=nil end
    elseif topics.projectile and free and s.objects and s.objects.known==true and old.objects and old.objects.known==true
        and U.finite(s.objects.count)and U.finite(old.objects.count)and s.objects.count>old.objects.count
        and row and Traits.analyze(row).projectile_emitter then
        topic='projectile';title='场上新增物件：观察飞行道具的段数与位置'
        projectile_traits=Traits.analyze(row)
        options=self:trait_options(me,'projectile',projectile_traits)
        local guard=movement('guard','来不及确认时先防守','后 / 下后','物件归属、投射物段数与高低仍未确认；不保证每个物件都能靠防守处理')
        -- At the training reset distance Ken's shot arrived after frame 28.
        -- Bound the attempt, without inferring that any object is blockable.
        guard.plan=Commands.direction('guard',60)
        if projectile_traits.projectile_guard=='standing'then
            guard.title='来源为中段弹候选：站防';guard.command='后（站防）'
            guard.condition='该来源明确写中段投射物，当前物件归属与招式变体仍需确认；不把中段交给蹲防'
        elseif projectile_traits.projectile_guard=='crouching'then
            guard.title='来源为下段弹候选：蹲防';guard.command='下后（蹲防）';guard.plan=Commands.direction('crouch_guard',60)
            guard.condition='该来源明确写下段投射物，当前物件归属与招式变体仍需确认；不把下段交给站防'
        end
        options[#options+1]=guard
        options[#options+1]=movement('stop','停步观察，避免盲目追入','松开方向','确认位置与后续后再接近，不把所有新增物件当成对手的弹')
        reason='当前对手招式的来源描述含飞行道具，且物件数实际增加；只提示应对候选，不宣称物件归属或预测轨迹'
    elseif topics.whiff and free and call(self.profiles,'sweep',s,side,self.attacks[3-side])then
        topic='whiff';title='收招打回'
        options=self:normal_options(me)
        options[#options+1]=movement('stop','先停步，保留位置','松开方向','距离或状态不同可以不追')
        reason='攻击框出现的帧与训练场对照一致，未观察到接触。后退时点仅代表实测分支，仍需留意派生。'
    elseif topics.whiff and free and row and U.finite(row.startup)and U.finite(row.active)
        and U.finite(other.action_frame)and U.finite(other.action_total)
        and other.action_frame>=row.startup+row.active and other.action_total>other.action_frame
        and(old.players[3-side].action_frame or math.huge)<row.startup+row.active
        and other.action_id==old.players[3-side].action_id and not(self.attacks[3-side]and self.attacks[3-side].contact)then
        topic='whiff';title='收招候选：够得到再打回'
        options=self:normal_options(me)
        options[#options+1]=movement('stop','先停步，保留位置','松开方向','没有确认距离或后续时可以不追；后退本身不算错误')
        local a=self.attacks[3-side]
        geometry=a and a.separated and a.sample_count>=row.active and s.objects and s.objects.known and s.objects.count==0
            and{basis='all_source_active_frames_observed',overlap=false,active_samples=a.sample_count,contact_observed=false}or nil
        reason=geometry and'来源有效帧全程有几何间距、未观察到接触，且场上无物件；打回仍需够到并排除取消、状态与版本差异'
            or'来源单段有效帧已过，尚无完整落空证据；需确认距离、版本及取消，不是所有收招都能打'
    elseif topics.spacing and free then
        local r=call(self.profiles,'range',s,side)or(self.config.ranges and self.config.ranges[s.matchup_key])
        local before=old.players[side]
        if r and r.verified==true and U.finite(r.own)and r.own>0 and r.opponent_action_id==other.action_id
            and U.finite(before.x)and U.finite(old.players[3-side].x)and U.finite(me.x)and U.finite(other.x)
            and math.abs(old.players[3-side].x-before.x)<=r.own and math.abs(other.x-me.x)>r.own
            and(me.x-before.x)*(other.x-me.x)<0 then
            topic='spacing';title='正在退出本题已测的打回距离';options={movement('stop','现在停步','松开方向','本题指定招式的实测边界；不推广为整个角色射程')}
            reason='退后跨过本题已测边界；最终是否错失打回仍按后续结果观察'
        elseif U.finite(before.x)and U.finite(me.x)and U.finite(other.x)
            and(me.x-before.x)*(other.x-me.x)<0 and other.action_id==old.players[3-side].action_id
            and not(self.attacks[3-side]and self.attacks[3-side].contact)then
            local now=Geometry.compare(other.boxes,me.boxes)
            local was=Geometry.compare(old.players[3-side].boxes,before.boxes)
            if now.known and not now.overlap and U.finite(now.horizontal_gap)and now.horizontal_gap>0
                and was.known and was.overlap then
                topic='spacing';title='已退出当前拳脚的几何范围'
                options={movement('stop','停步观察收招，准备打回','松开方向','这是当前有效拳脚的几何观察；不代表下一招、取消或整个角色的最大射程'),
                    movement('guard','不确定后续时先防守','后 / 下后','不将继续后移一律判成错误')}
                reason='后移从当前攻击框重叠变为分离，未观察到接触；练习避开后及时停止持续后退'
                geometry={basis='current_attack_boxes',horizontal_gap=now.horizontal_gap,overlap=false}
            end
        end
    end
    if not topic and topics.spacing and free and Observer.free(other)then
        local situation=self:situation(s,side,old)
        local cells=call(self.profiles,'spacing',s,side,situation)or{}
        local keys={};for _,p in ipairs(cells)do keys[#keys+1]=p.id end
        local key=#keys>0 and(table.concat(keys,'\0')..':'..tostring(self.starts[3-side]))or nil
        if key~=self.spacing_cell then
            self.spacing_cell=key
            if key then
                options={};local seen={}
                for _,p in ipairs(cells)do if not seen[p.option_id]and #options<30 then
                    local o=self:source_option(me,p.option_id)
                    if o then options[#options+1]=o;seen[p.option_id]=true end
                end end
                if #options>0 then
                    self.spacing_serial=(self.spacing_serial or 0)+1
                    topic='spacing';title='已测中立距离 · 双方均可行动'
                    options[#options+1]=movement('stop','保留位置，观察对方','松开方向','双方都能行动；停步不等于差合成功')
                    options[#options+1]=movement('guard','需要时防守','后 / 下后','不把中立距离的可达选项说成保证命中')
                    reason='帧数为原地出招到首次命中。对方可防守或移动。'
                end
            end
        end
    end
    if not topic and topics.confirm and not cancel_index and Contact.classify(other,old.players[3-side])=='hit'then
        -- Only authored, version-bound follow-up paths may define this lesson.
        local profile=call(self.profiles,'lesson',s,side,'confirm')or(self.config.lessons and self.config.lessons[tostring(me.character)..':'..tostring(me.action_id)])
        if profile and profile.verified==true and profile.build==(s.build_label or self.config.build_label)and profile.style==me.style then
            local p=self:make(s,side,'confirm',profile.title,U.copy(profile.options),
                '已命中首招；后续仍按当前距离、状态与本机响应契约判断',old)
            p.id=s.segment_key..':confirm:'..s.frame
            if #p.options>0 then p.followup=U.copy(profile.followup)end
            return p
        end
        local followups=call(self.routes,'options',me.character,me.style,me.action_id)
        if type(followups)=='table'and #followups>0 then
            options={};for i=1,math.min(30,#followups)do options[#options+1]=U.copy(followups[i])end
            topic='confirm';title='已经命中：确认后续路线'
            reason='对手命中硬直实际增加；以下为离线来源后续，不预设取消时序、伤害或保证连上'
        end
    end
    if not topic and pressure_ready then
        topic='pressure';title='招式被防：看硬直与后续';options={movement('stop','先不追按，观察对方动作','松开方向','是否继续压制取决于实际帧差、间距和可取消路线'),movement('guard','准备防守','后 / 下后','不把被防一律判成丢失回合')}
        reason='观察到对方防御硬直上升，不凭基础帧表宣布必然优势'
    end
    if not topic and topics.resource and free then
        local max=call(self.profiles,'drive_max',s,side)or(self.config.drive_max and self.config.drive_max[tostring(self.config.build_label)..':'..tostring(me.character)])
        local zero=U.finite(me.drive)and U.finite(old.players[side].drive)and old.players[side].drive>0 and me.drive==0
        local corner=call(self.profiles,'corner',s,side)
        local gap,before_gap
        if corner and corner.verified==true and U.finite(corner.left)and U.finite(corner.right)
            and U.finite(corner.threshold)and U.finite(me.x)and U.finite(other.x)and U.finite(old.players[side].x)
            and U.finite(old.players[3-side].x)
            and(me.x-other.x)*(old.players[side].x-old.players[3-side].x)>0 then
            gap=me.x<other.x and me.x-corner.left or corner.right-me.x
            before_gap=me.x<other.x and old.players[side].x-corner.left or corner.right-old.players[side].x
        end
        if zero or(U.finite(max)and max>0 and U.finite(me.drive)and U.finite(old.players[side].drive)
            and old.players[side].drive>max*.25 and me.drive<=max*.25)then
            topic='resource';title=zero and'Drive 读数归零：调整防守与位置'or'Drive 已低于本机登记值的四分之一';options={movement('stop','停下额外消耗，观察局面','松开方向','是否回气与防守由当前角色状态决定'),movement('back','需要空间时后移','后','角落与对方接近能力仍需确认')};reason=zero and'观察到本机 Drive 从正值降为零，无需假设满槽量纲；具体 Burnout 状态由游戏表现确认'or'使用本机登记的资源量纲，不混用网站数值'
        elseif gap and gap>=0 and gap<=corner.threshold and before_gap>corner.threshold then
            topic='resource';title='进入本机题库登记的角落距离'
            options={movement('stop','停下持续后退，观察局面','松开方向','角落边界来自本版本、舞台与双方角色的本机课题'),
                movement('guard','先守住，留意 DI 与投打','后 / 下后','脱角时机取决于对方实际动作，不凭接近墙面保证前跳或前冲安全')}
            reason='本次位置跨过对应舞台的实测角落边界；不将网站射程当成舞台坐标'
        elseif self.retreat_stall[side]==12 then
            topic='resource';title='持续后退未拉开距离：检查身后空间'
            options={movement('stop','停止空退，观察对手','松开方向','本次有后方向输入但位置未变化；角落、位置锁定等原因需看游戏场景'),
                movement('guard','先守住，准备应对接近','后 / 下后','防住后再按双方实际硬直选反击，不假设后退仍能获得空间')}
            reason='连续 12 个模拟帧观察到自由走动状态、后方向输入与位置不变；未编造舞台边界'
        end
    end
    if topic and options and #options>0 then
        local point=self:make(s,side,topic,title,options,reason,old);point.timing=timing;point.geometry=geometry
        if topic=='spacing'and self.spacing_cell then point.id=point.id..':cell:'..tostring(self.spacing_serial)end
        point.source_projectile_traits=U.copy(projectile_traits);return point
    end
end
return M
