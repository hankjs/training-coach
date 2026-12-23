-- Render-only UI. Native pause, controller ownership and execution live in runtime.
local Icons=require('FootworkCoach/input_icons')
local U=require('FootworkCoach/util')
local Topics=require('FootworkCoach/lesson_adviser').topics
local TopicHelp=require('FootworkCoach/lesson_adviser').topic_help
local M={};local UI={};UI.__index=UI
local function wrapped(gui,value,width)
    for _,line in ipairs(U.wrap(tostring(value or''),width or 42))do gui.text(line)end
end
local function canonical(value)
    if type(value)~='table'then return type(value)..':'..tostring(value)end
    local keys={};for key in pairs(value)do keys[#keys+1]=key end
    table.sort(keys,function(a,b)return tostring(a)<tostring(b)end)
    local out={};for _,key in ipairs(keys)do out[#out+1]=canonical(key)..'='..canonical(value[key])end
    return '{'..table.concat(out,';')..'}'
end
local function step_key(step)
    return canonical({actions=step.actions,movement=step.movement,contact=step.contact,ignore_actions=step.ignore_actions})
end
local function condition_key(option)
    return canonical({condition=tostring(option.condition or''):gsub('%s+',' '),certainty=option.certainty,
        startup=option.startup,knowledge_only=option.knowledge_only,availability=option.availability,feasibility=option.feasibility})
end
local function labels(option)
    local command=tostring(option.command or option.title or option.id or'输入待核对')
    local out={};local separator=command:find(' → ',1,true)and' → 'or' > '
    local start=1
    while true do
        local at=command:find(separator,start,true)
        if not at then out[#out+1]=command:sub(start);break end
        out[#out+1]=command:sub(start,at-1);start=at+#separator
    end
    -- Modern labels must come from the actual display command, never from a
    -- classic source_notation. If the route cannot be split, retain its text.
    if #out~=#option.steps then return nil,command end
    return out,command
end
-- Presentation groups never replace, sort or edit the matcher's options.
function M.option_groups(point,progress)
    local groups,index={},{};local complete,excluded=0,0
    for i,option in ipairs(point.options or{})do
        local n=progress and progress[i]or 0;local steps=option.steps or{}
        if n<0 then excluded=excluded+1
        elseif n>=#steps then complete=complete+1
        else
            local parts,command=labels(option);local key,display
            if point.topic=='confirm'then
                key=step_key(steps[n+1]);display=parts and parts[n+1]or('第 '..(n+1)..' 步 · '..command)
            else
                local keys={};for _,step in ipairs(steps)do keys[#keys+1]=step_key(step)end
                key=canonical(keys)..condition_key(option)..':'..n;display=command
            end
            local group=index[key]
            if not group then
                group={labels={},label_set={},indices={},conditions={},count=0,progress=n,startup=option.startup,feasibility=option.feasibility}
                index[key]=group;groups[#groups+1]=group
            end
            if not group.label_set[display]then group.label_set[display]=true;group.labels[#group.labels+1]=display end
            group.conditions[condition_key(option)]=true;group.indices[#group.indices+1]=i;group.count=group.count+1
        end
    end
    for _,group in ipairs(groups)do
        group.label=table.concat(group.labels,' / ');group.condition_count=0
        for _ in pairs(group.conditions)do group.condition_count=group.condition_count+1 end
    end
    return groups,{complete=complete,excluded=excluded,total=#(point.options or{})}
end
function M.option_lines(point,progress,right)
    local groups,counts=M.option_groups(point,progress);local lines={};local current=''
    if point.topic=='confirm'then lines[#lines+1]='下一操作 · 按实际动作自动推进'end
    local compact=point.topic=='spacing'and #groups>=6
    if compact then lines[#lines+1]='指令 · 各段接触帧 · 实测分段伤害'end
    local function add(value)
        local joined=current==''and value or(current..'    '..value)
        if #U.wrap(joined,46)==1 then current=joined
        else
            if current~=''then lines[#lines+1]=current end
            local wrapped_lines=U.wrap(value,46)
            for i=1,#wrapped_lines-1 do lines[#lines+1]=wrapped_lines[i]end
            current=wrapped_lines[#wrapped_lines]
        end
    end
    for _,group in ipairs(groups)do
        local value=(group.progress>0 and'› 'or'· ')..Icons.command(group.label,right)
        if point.topic=='confirm'then
            value=value..'（'..group.count..'条'..(group.condition_count>1 and' / 条件'..group.condition_count..'种'or'')..'）'
        else
            local f=group.feasibility
            local measured=f and f.runtime_verified and f.travel_frames==0 and(
                (point.topic=='spacing'and f.window_basis=='none')or
                (point.topic=='whiff'and f.window_basis=='observed_back_walk'and f.observed_frames)or
                (point.topic=='punish'and f.window_basis=='passive_guard_control'and f.observed_frames))
            if measured and U.finite(f.needed_frames)then
                local timing=f.observed_frames and table.concat(f.observed_frames,'/')or f.needed_frames
                value=value..' '..timing..'F'
                if f.observed_hits then value=value..(compact and'  'or' · 实测 ')..table.concat(f.observed_hits,'+')end
                if f.window_basis=='passive_guard_control'and U.finite(f.window_frames)then
                    if f.delay_test then
                        add(value)
                        local t=f.delay_test
                        local label={guard='被防',miss='挥空'}
                        value='  晚 '..t[1]..'F · 对手按后'..label[t[2]]..' / 下后'..label[t[3]]
                    elseif f.delayed_guard then
                        add(value)
                        value='  对照恢复 '..string.format('%g',f.window_frames)..'F · 晚 '..f.delayed_guard..'F 被防'
                    else
                        value=value..' · 对照恢复 '..string.format('%g',f.window_frames)..'F'
                    end
                end
            elseif group.startup then value=value..' '..group.startup..'F'end
            if f and f.summary and not measured then value=value..' · '..f.summary end
            if group.count>1 then value=value..'（'..group.count..'项来源）'end
        end
        add(value)
    end
    if current~=''then lines[#lines+1]=current end
    if counts.complete>0 then lines[#lines+1]='已完成 '..counts.complete..' 条 · 本段继续，不暂停'end
    if #groups==0 and counts.complete==0 then
        lines[#lines+1]=counts.total==0 and'本点暂无已确认可执行方案'or'本次操作已离开来源路线 · 本段继续'
    end
    return lines
end
local phase_labels={neutral='可行动',startup='出招前段',active='有效段',recovery='收招段',
    airborne='空中',hitstun='受击硬直',guard='防御硬直',blockstun='防御硬直',hitstop='停帧',unknown='阶段待核对'}
-- Native distance is the horizontal difference between player origins, not a
-- hitbox gap or a centimetre measurement. Keep that unit visible in the HUD.
function M.situation_lines(point)
    local s=point and point.situation
    if type(s)~='table'then return{}end
    local out={}
    local distance=U.finite(s.distance_native)and string.format('间距 %.2f 游戏单位',s.distance_native)or'间距未读到'
    local own=s.own_can_act==true and'我方可行动'or('我方'..(phase_labels[s.own_phase]or'状态待核对'))
    if s.own_can_act~=true and U.finite(s.own_recovery_frames)then own=own..string.format('（动画余 %.0fF）',s.own_recovery_frames)end
    out[#out+1]=distance..' · '..own
    local opponent=s.opponent_can_act==true and'可行动'or phase_labels[s.opponent_phase]or'阶段待核对'
    local move=s.opponent_move
    out[#out+1]='对手 '..(type(move)=='string'and move~=''and(move..' · ')or'')..opponent
        ..(s.opponent_can_act~=true and U.finite(s.remaining_animation)and string.format('（动画余 %.0fF）',s.remaining_animation)or'')
    return out
end
function M.feasibility_lines(option)
    local f=option and option.feasibility
    if type(f)~='table'then return{}end
    local out={}
    if f.summary then out[#out+1]='本点条件：'..tostring(f.summary)end
    if f.reason then out[#out+1]=tostring(f.reason)end
    if U.finite(f.range_min)and U.finite(f.range_max)then
        out[#out+1]=string.format('测量距离区间 %.2f–%.2f 游戏单位；只用于匹配的对手状态',f.range_min,f.range_max)
    end
    if U.finite(f.needed_frames)then
        local budget=string.format('输入 / 移动 / 发生共 %.0fF',f.needed_frames)
        if U.finite(f.window_frames)then budget=budget..string.format('；本点窗口 %.0fF',f.window_frames)end
        if U.finite(f.slack_frames)then budget=budget..string.format('；余量 %.0fF',f.slack_frames)end
        out[#out+1]=budget
    end
    return out
end
function M.demo_lines(demo,status)
    demo=demo or{};local records=demo.records or{};local out={}
    if #records>0 then
        local received={}
        for _,r in ipairs(records)do
            local label=({hit='挨打',block='防住',hit_and_block='防住及挨打',damage_unknown='掉血待核对'})[r.received]
            if label then
                local amounts={}
                for _,loss in ipairs(r.own_hp_losses or{})do amounts[#amounts+1]=loss.amount end
                received[#received+1]=(r.command or r.title or '?')..' '..label..(#amounts>0 and ' -'..table.concat(amounts,'-')or'')
            end
        end
        if #received>0 and #records<=3 then out[#out+1]='我方试演 · '..table.concat(received,' / ')end
        local hit,block,both,none,unknown=0,0,0,0,0
        for _,record in ipairs(records)do
            if record.contact=='hit'then hit=hit+1 elseif record.contact=='block'then block=block+1
            elseif record.contact=='hit_and_block'then both=both+1 elseif record.contact=='none_observed'then none=none+1 else unknown=unknown+1 end
        end
        out[#out+1]='试演 '..#records..' 项：命中 '..hit..' / 被防 '..block..(both>0 and' / 两者 '..both or'')..' / 未见接触 '..none
            ..(unknown>0 and' / 未核对 '..unknown or'')
    end
    local active=demo.status=='waiting_resume'or demo.status=='running'or demo.status=='waiting_restore_pause'or demo.status=='restoring'
    if active and demo.option then
        local transition=demo.status=='waiting_restore_pause'or demo.status=='restoring'
        out[#out+1]=(transition and'恢复同点 · 'or'当前演示 · ')..tostring(demo.option.command or demo.option.title or demo.option.id)
    elseif #records>0 then
        local last=records[#records]
        out[#out+1]='最近：'..tostring(last.command or last.title or last.option_id)..' · '..U.contact_label(last.contact)
            ..(last.expected_route_observed and' / 已出招'or' / 未出预期招式')
    end
    if demo.status=='failed'or demo.status=='unavailable'or demo.status=='cancelled'then
        out[#out+1]=status or demo.notice or'演示已停止'
    end
    return out
end
function M.new(gui)return setmetatable({gui=gui,focus=1},UI)end
function UI:option_lines(lesson,right)
    local progress=canonical(lesson.progress or{})
    if self.icon_right~=right or self.option_point~=lesson.point or self.option_progress~=progress then
        self.option_point=lesson.point;self.option_progress=progress
        self.icon_right=right;self.option_cache=M.option_lines(lesson.point,lesson.progress,right)
    end
    return self.option_cache
end
function UI:font()
    if self.font_tried then return end;self.font_tried=true
    local ok,value=pcall(function()return self.gui.load_font('FootworkCoach-NotoSansCJKsc-Regular.otf',26,require('FootworkCoach/glyph_ranges'))end)
    if ok then self.font_handle=value end
    local g=self.gui
    if self.font_handle and g.same_line and g.get_cursor_pos and g.set_cursor_pos and g.text_colored then
        local loaded,font=pcall(g.load_font,'FootworkCoach-Inputs.ttf',26,{32,90,0})
        if loaded then self.icon_font=font end
    end
end
function UI:hud_text(value)
    local g=self.gui
    if not g.get_cursor_pos or not g.set_cursor_pos or not g.text_colored then g.text(value);return end
    local pos=g.get_cursor_pos();local x,y=pos.x or pos[1],pos.y or pos[2]
    for _,offset in ipairs({{-1,-1},{1,-1},{-1,1},{1,1}})do
        g.set_cursor_pos({x+offset[1],y+offset[2]});g.text_colored(value,0xff000000)
    end
    g.set_cursor_pos({x,y});g.text_colored(value,0xffffffff)
end
function UI:rows(model)
    local c=model.config;local rows={}
    local function add(id,label,fn)rows[#rows+1]={id=id,label=label,run=fn}end
    add('mode','模式：'..(c.mode=='coach'and'教练演示'or'自己练习'),function()c.mode=c.mode=='coach'and'practice'or'coach'end)
    add('side','代入：'..(c.side==0 and'自动识别英格丽德'or c.side..'P'),function()c.side=(c.side+1)%3 end)
    for _,v in ipairs(Topics)do local key,title=v[1],v[2]
        add(key,(c.topics[key]and'[✓] 'or'[  ] ')..title,function()c.topics[key]=not c.topics[key]end)
    end
    add('start',model.lesson.point and'应用（本段结束后生效）'or'开始',function()model:enqueue('start')end)
    add('stop','停止',function()model:enqueue('stop')end)
    if model.snapshot and model.snapshot.context.mode==24 and not model.snapshot.context.native_takeover_verified then
        add('takeover','进入游戏原生接管',function()model:enqueue('takeover')end)
    end
    add('close','收起面板',function()model:enqueue('close')end)
    return rows
end
function UI:focus_action(id,model)
    for i,row in ipairs(self:rows(model))do if row.id==id then self.focus=i;return true end end
    return false
end
function UI:command(command,model)
    local rows=self:rows(model);self.focus=math.max(1,math.min(#rows,self.focus))
    if command=='up'then self.focus=(self.focus-2)%#rows+1
    elseif command=='down'then self.focus=self.focus%#rows+1
    elseif command=='confirm'or command=='next'or command=='previous'then rows[self.focus].run()
    elseif command=='back'then model:enqueue('close')end
end
function UI:window(name,pos,size,flags,fn)
    local g=self.gui
    g.set_next_window_pos(pos,1);g.set_next_window_size(size,1)
    local begun=false
    local ok,why=pcall(function()
        local open=g.begin_window(name,true,flags);begun=true
        if open then fn()end
    end)
    if begun then g.end_window()end
    if not ok then error(why)end
end
function UI:draw(model)
    local g=self.gui;self:font();if self.font_handle then g.push_font(self.font_handle)end
    local ok,why=pcall(function()
        local size=g.get_display_size();local w,h=size.x or size[1],size.y or size[2]
        assert(w and h,'display size unavailable')
        local lesson=model.lesson
        local right
        if self.icon_font and lesson.point and model.snapshot and model.snapshot.players then
            local me=model.snapshot.players[lesson.point.side]
            if me then right=me.facing_right end
        end
        local hint=model.adviser and model.adviser.projection
        local s=model.snapshot
        local show=hint and s and not s.paused and model.config.enabled and lesson.phase=='observing'
            and lesson.topics.spacing and not lesson.panel and not lesson.point and not lesson.result
            and s.frame==hint.frame and s.segment_key==hint.segment_key and s.battle_instance==hint.battle_instance
        if lesson:hud_visible()or show then
            -- No decoration/background/mouse/navigation/focus. This window is
            -- independent of the control panel and never receives gamepad focus.
            local flags=1+2+4+8+16+32+128+256+512+4096+8192+65536+131072
            self:window('SF6 Coach Options',{w*.075,h*.155},{w*.46,h*.78},flags,function()
                local hud={text=function(value)self:hud_text(value)end}
                if lesson.point then
                    local p=lesson.point
                    wrapped(hud,(lesson.mode=='practice'and'练习 · 'or'教练 · ')..tostring(p.title or'训练机会'),42)
                    wrapped(hud,lesson.phase=='prompt'and((lesson.mode=='practice'or lesson.demo_finished)and'任意新操作开始练习 · 第一拍生效'or'任意新操作开始演示 · 完成后同点练习')or
                        lesson.phase=='needs_takeover'and'先进入原生接管，再由下一次机会出题'or'本段继续 · 连段期间不再暂停')
                    for _,line in ipairs(M.situation_lines(p))do wrapped(hud,line,46)end
                    for _,line in ipairs(self:option_lines(lesson,right))do
                        if right~=nil then Icons.paint(self,line)else hud.text(line)end
                    end
                    if p.knowledge_options and #p.knowledge_options>0 then
                        wrapped(hud,'另有 '..#p.knowledge_options..' 项未成立 / 待测 · 面板可看原因',46)
                    end
                    if lesson.mode=='coach'and #p.options>0 and (lesson.phase~='prompt'or lesson.demo_finished)then
                        for _,line in ipairs(M.demo_lines(model.demo,model.demo_status))do wrapped(hud,line,46)end
                    end
                    wrapped(hud,p.reason,46)
                elseif lesson.result then wrapped(hud,lesson.result.text,46)
                elseif show then wrapped(hud,hint.label,46);wrapped(hud,hint.detail,46)end
                -- The return-to-start notice belongs to the paused prompt.
                -- Once the player resumes, keep live miss/unknown notices but
                -- stop telling them to enter a practice that is already active.
                local notice=lesson.notice
                local completed_prompt=notice and notice.kind=='info'and lesson.demo_finished
                if notice and(not completed_prompt or lesson.phase=='prompt'or lesson.phase=='demonstrating')then
                    wrapped(hud,notice.text,46)
                end
            end)
        end
        if not lesson.panel then return end
        self:window('SF6 Training Coach 1.0.0',{math.max(20,w-600),h*.08},{560,h*.86},1+2+4+256,function()
            g.text('SF6 训练教练')
            wrapped(g,model.modifier_name..'+↑ 开关面板 · ↓ 停止',40)
            wrapped(g,'十字键移动 · A 切换 / 执行 · B 收起',40)
            local rows=self:rows(model);self.focus=math.min(self.focus,#rows)
            for i,row in ipairs(rows)do
                if i>=3 and i<=2+#Topics and(i-3)%2==1 then g.same_line()end
                if g.button((i==self.focus and'› 'or'  ')..row.label..'##'..row.id)then self.focus=i;row.run()end
            end
            local focused=rows[self.focus]
            if focused and TopicHelp[focused.id]then wrapped(g,TopicHelp[focused.id],40)end
            wrapped(g,model.message or'',40)
            if lesson.point and g.collapsing_header('本点全部路线与来源')then
                wrapped(g,lesson.point.reason,40)
                for _,line in ipairs(M.situation_lines(lesson.point))do wrapped(g,line,40)end
                if lesson.point.situation then
                    wrapped(g,'间距为双方根坐标的水平差；当前动画余量不等于不可取消窗口。',40)
                end
                wrapped(g,'来源配方与本次观察不等于已验证对策；按实际输入自动匹配，不需在此选择。',40)
                for i,option in ipairs(lesson.point.options)do
                    local cmd=tostring(option.command or option.title or option.id)
                    for _,line in ipairs(U.wrap(i..'. '..Icons.command(cmd,right),40))do
                        if right~=nil then Icons.paint(self,line)else g.text(line)end
                    end
                    if option.title and option.title~=option.command then wrapped(g,option.title,40)end
                    if option.condition then wrapped(g,option.condition,40)end
                    for _,line in ipairs(M.feasibility_lines(option))do wrapped(g,line,40)end
                    if option.source_input then wrapped(g,'来源原文：'..option.source_input,40)end
                    local source=option.source or(option.plan and option.plan.source)
                    if source then wrapped(g,'资料：'..tostring(source)..(option.source_revision and' / '..tostring(option.source_revision)or''),40)end
                end
                local knowledge=lesson.point.knowledge_options or{}
                if #knowledge>0 then
                    wrapped(g,'以下来源招式未进入本点可选方案，不参与动作匹配与演示。',40)
                    for _,option in ipairs(knowledge)do
                        wrapped(g,'· '..tostring(option.command or option.title or option.id),40)
                        for _,line in ipairs(M.feasibility_lines(option))do wrapped(g,line,40)end
                    end
                end
            end
            if g.collapsing_header('控制方式与资料状态')then
                for i=1,2 do local k='p'..i..'_style';local styles={'unknown','modern','classic'};local index=1
                    for j,v in ipairs(styles)do if model.config[k]==v then index=j end end
                    local changed,value=g.combo(i..'P 控制方式（读取不到时）',index,{'自动 / 未知','现代','经典'})
                    if changed then model.config[k]=styles[value]end
                end
                wrapped(g,model.input.status,40)
                wrapped(g,model.knowledge:summary(),40)
                wrapped(g,model.knowledge:update_text(),40)
                if model.profiles then wrapped(g,model.profiles.status,40)end
                wrapped(g,'招式参考覆盖不代表已验证对策。当前版本尚未完成游戏内验收。',40)
                if g.button('导出本次观察记录')then model:enqueue('export')end
                local binding=model.native_binding
                if binding and binding.active and model.modifier_name~='Func'and g.button('本次使用检测到的 Func')then model:enqueue('func')end
            end
        end)
    end)
    if self.font_handle then g.pop_font()end
    if not ok then error(why)end
end
return M
