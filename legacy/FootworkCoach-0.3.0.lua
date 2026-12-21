-- SF6 Training Coach 0.3.0 -- GPL-3.0. Local training/replay only.
-- See README for implemented capabilities and unverified native restore/takeover.
local Core = require("FootworkCoach/core")
local Executor = require("FootworkCoach/executor")
local Adapter = require("FootworkCoach/adapter")
local Config = require("FootworkCoach/config")
local Options = require("FootworkCoach/options")
local Coach = require("FootworkCoach/coach")
local Controls = require("FootworkCoach/controls")
local Native = require("FootworkCoach/native")
local Catalog = require("FootworkCoach/catalog")
local Knowledge = require("FootworkCoach/knowledge")
local knowledge = Knowledge.new(function(path)return json.load_file(path)end)
local Util = require("FootworkCoach/util")
local Pause = require("FootworkCoach/pause")
local NativeUI = require("FootworkCoach/native_ui")
local Restore = require("FootworkCoach/restore")
local Replay = require("FootworkCoach/replay")
local Comparison = require("FootworkCoach/comparison")
local ok, saved = pcall(json.load_file, "FootworkCoach/user_config.json")
local config = Config.load(ok and saved or nil)
local runtime_alive=true
local engine, adapter = Core.new(config), Adapter.new(sdk, config)
local coach = Coach.new(config)
local session = coach.session
local bridge = Native.new(sdk, adapter, config, coach.executor)
local pause = Pause.new(sdk,adapter)
local restorer = Restore.new(sdk,adapter,pause)
local replay = Replay.new(sdk,adapter,_G.thread,pause)
adapter.replay=replay;replay:install()
local takeover_request,takeover_ready_kind,takeover_kind
local comparison=Comparison.new()
local restore_request, restore_kind, anchor_request
local auto_resume_grace
local native_ui, pause_request, resume_request, launch_wait, last_auto_point, last_result
local menu_release_wait
local controls = Controls.new()
local actions, focus, pending_plan, catalog = {}, 1, nil, nil
local modifier, modifier_name, native_binding = 16384, "View", nil
local last_focus,last_tab,scroll_focus,export_serial
local tab_names = {"教练", "局面", "方案", "练习", "资料", "设置"}
bridge:install()
local snap, result, pause_event, last_paused, font, font_tried
local recent, recent_key, last_actions = {{}, {}}, nil, {}
local selected_move, selected_side, selected_kind = 1, 1, 1
local edit_name, edit_active_end, edit_startup = "", 0, 4
local edit_ground, edit_stationary, edit_uncancelable = false, false, false
local demo_index, demo_start = 1, 0
local message, reference, search = "", nil, ""
local module_keys = {"all", "spacing", "whiff_punish", "punish", "anti_air", "di", "check", "confirm", "resource", "corner"}
local module_names = {"综合观察", "距离与停步", "差合窗口", "防后确反条件", "对空", "返 DI", "截前冲", "命中确认路线", "Drive 警戒", "角落空间"}
local kinds = {"idle", "walk", "jump", "poke", "check", "anti_air", "di", "rush", "dash", "special", "confirm_starter", "unsafe_ender", "hit_ender"}
local kind_names = {"待机", "步行", "跳跃", "牵制", "检查小招", "对空", "DI", "绿冲", "前冲", "必杀", "确认起手", "被防危险收尾", "命中收尾"}

local function invalidate(reason)
    comparison:cancel(reason or "settings_changed")
    restorer:cancel(reason or "settings_changed");restore_request,takeover_request=nil,nil
    anchor_request=nil;restorer:forget_anchor()
    engine:clear_pending(reason or "settings_changed")
    coach:clear(reason or "settings_changed"); bridge:disarm(reason); pending_plan=nil
    config.revision = (config.revision or 0) + 1
    pause_event, result, session.topic = nil, nil, nil
end
local function clear_live(reason)
    comparison:cancel(reason)
    replay:reset(reason);takeover_request,takeover_ready_kind,takeover_kind=nil,nil,nil
    restorer:cancel(reason);restore_request=nil
    anchor_request=nil;restorer:forget_anchor()
    pause_request,resume_request,launch_wait=nil,nil,nil
    menu_release_wait=nil
    pause:release_all();if native_ui then native_ui:suspend() end
    coach:clear(reason); bridge:disarm(reason); controls:reset(); pending_plan=nil
    if snap or result then engine:clear_pending(reason) end
    snap, result, pause_event, last_paused = nil, nil, nil, nil
    recent, recent_key, last_actions = {{}, {}}, nil, {}
end
local function save()
    local success, value = pcall(json.dump_file, "FootworkCoach/user_config.json", config)
    message = success and value == true and "本地设置已保存" or "保存失败，请检查 reframework/data/FootworkCoach 目录"
end
local function load_font()
    if font_tried then return end
    font_tried = true
    local good, ranges = pcall(require, "FootworkCoach/glyph_ranges")
    if good then
        local loaded, handle = pcall(imgui.load_font, "FootworkCoach-NotoSansCJKsc-Regular.otf", 22, ranges)
        if loaded then font = handle end
    end
end
local function text(s) for _,line in ipairs(Util.wrap(s,session.open and 68 or 42)) do imgui.text(line) end end
local function combo(label, value, values, fn)
    local changed, new = imgui.combo(label, value, values)
    if changed then fn(new) end
end
local function checkbox(label, value, fn)
    local changed, new = imgui.checkbox(label, value)
    if changed then fn(new) end
end
local function index_of(list, value)
    for i, v in ipairs(list) do if v == value then return i end end
    return 1
end
local function observe(s)
    if not s.players then return end
    local key = table.concat({s.segment_key, config.p1_style, config.p2_style, config.build_label}, ":")
    if recent_key ~= key then recent, last_actions, recent_key = {{}, {}}, {}, key; selected_move = 1 end
    for side, p in ipairs(s.players) do
        local marker = tostring(p.action_id)
        if last_actions[side] ~= marker then
            local list = recent[side]
            table.insert(list, 1, {character = p.character, style = p.style, action_id = p.action_id,
                action_total = p.action_total, source_frame = s.source_frame})
            if #list > 24 then table.remove(list) end
            last_actions[side] = marker
        end
    end
end

local function settings()
    checkbox("启用本次训练", config.enabled, function(v) config.enabled = v; invalidate("enabled_changed") end)
    combo("代入玩家", config.side, {"1P", "2P"}, function(v) config.side = v; invalidate() end)
    combo("训练项目", index_of(module_keys, config.module), module_names,
        function(v) config.module = module_keys[v]; demo_index = 1; invalidate() end)
    combo("1P 控制方式", config.p1_style == "modern" and 1 or 2, {"现代", "经典"},
        function(v) config.p1_style = v == 1 and "modern" or "classic"; invalidate() end)
    combo("2P 控制方式", config.p2_style == "modern" and 1 or 2, {"现代", "经典"},
        function(v) config.p2_style = v == 1 and "modern" or "classic"; invalidate() end)
    checkbox("训练模式仅在假人录像播放时分析", config.recording_only,
        function(v) config.recording_only = v; invalidate() end)
    text("游戏回放不需要假人播放状态；对战模式始终关闭。")
    local changed, value = imgui.input_text("本机游戏版本标签", config.build_label)
    if changed then config.build_label = value; invalidate() end
    text("更新游戏后改此标签并重新核对动作、距离；unverified 禁用动作规则。")
    if imgui.button("保存设置") then save() end
    imgui.same_line()
    if imgui.button("清空本次统计") then
        for _,v in pairs(coach.engines) do v:reset_stats() end
        coach.events,coach.ids,coach.cue={}, {}, nil;pause_event=nil
    end
    if message ~= "" then text(message) end
end

local function calibration(s)
    if not s or not s.players then text("进入允许的训练场景并启用后，才能登记动作。"); return end
    text("先单独执行要登记的动作，暂停后从近期动作中选出它。")
    text("待机、步行和攻击可能产生多个 ID；请逐个核对，禁止凭名称猜映射。")
    combo("登记玩家", selected_side, {"1P", "2P"}, function(v) selected_side = v; selected_move = 1 end)
    local entries, labels = recent[selected_side], {}
    for _, p in ipairs(entries) do
        labels[#labels + 1] = string.format("动作 %s | 总帧 %s | 源帧 %s", tostring(p.action_id), tostring(p.action_total), tostring(p.source_frame))
    end
    if #labels > 0 then
        selected_move = math.min(selected_move, #labels)
        combo("近期动作", selected_move, labels, function(v) selected_move = v end)
        local changed, value = imgui.input_text("自定义招式名", edit_name)
        if changed then edit_name = value end
        combo("动作类别", selected_kind, kind_names, function(v) selected_kind = v end)
        checkbox("已核对为地面普通技", edit_ground, function(v) edit_ground = v end)
        checkbox("已核对出招时基本不位移", edit_stationary, function(v) edit_stationary = v end)
        local c, v = imgui.slider_int("有效攻击最后一帧（未核对填 0）", edit_active_end, 0, 200)
        if c then edit_active_end = v end
        checkbox("已核对该动作后段无法取消或派生", edit_uncancelable, function(v) edit_uncancelable = v end)
        text("有派生、多段转动作或飞道具的招式不要登记为地面普通技。")
        if imgui.button("确认此映射并登记") then
            local p = entries[selected_move]
            if config.build_label == "" or config.build_label == "unverified" or not p.character then
                message = "先填写游戏版本标签，并确认角色编号能读取。"
            else
                config.moves[Config.key(config, p)] = {name = edit_name ~= "" and edit_name or tostring(p.action_id),
                    kind = kinds[selected_kind], verified = true, style = p.style, build_label = config.build_label,
                    ground_normal = edit_ground, stationary = edit_stationary,
                    active_end = edit_active_end > 0 and edit_active_end or nil, uncancelable = edit_uncancelable}
                invalidate(); save()
            end
        end
        if imgui.button("删除所选动作映射") then config.moves[Config.key(config, entries[selected_move])] = nil; invalidate(); save() end
    end
    if imgui.collapsing_header("距离、资源与场地登记") then
        local a, b = s.players[config.side], s.players[3 - config.side]
        local d = math.abs(a.x - b.x)
        local range = config.ranges[s.matchup_key] or {own = 0, opponent = 0, band = 0.45, margin = 0.12}
        text(string.format("当前中心距离 %.4f；只记录本练习指定的双方普通技。", d))
        text("手动找到这招能接触的边界，再记录；站蹲状态、招式变了要重测。")
        text("先在上方选中对应玩家与招式；距离记录会绑定那个动作。")
        if imgui.button("记录我方指定招式距离") then
            local p = entries[selected_move]
            if p and selected_side == config.side then
                range.own, range.own_action_id, range.verified = d, p.action_id, false
                config.ranges[s.matchup_key] = range; invalidate()
            else message = "请先在上方选择我方的目标动作。" end
        end
        if imgui.button("记录对方指定招式距离") then
            local p = entries[selected_move]
            if p and selected_side == 3 - config.side then
                range.opponent, range.opponent_action_id, range.verified = d, p.action_id, false
                config.ranges[s.matchup_key] = range; invalidate()
            else message = "请先在上方选择对方的目标动作。" end
        end
        local both = range.own > 0 and range.opponent > 0
        if both then
            checkbox("确认双方距离已在当前录制题中复测", range.verified == true,
                function(v) range.verified = v; config.ranges[s.matchup_key] = range; invalidate() end)
        end
        text("校准距离只表示这道录制题的边界；不会推广为角色的所有招式射程。")
        local c, v = imgui.slider_int("我方指定响应招式发生帧", edit_startup, 1, 120)
        if c then edit_startup = v end
        if imgui.button("登记该响应招式发生（供窗口条件比较）") then
            local p = entries[selected_move]
            if p and selected_side == config.side then
                config.response_move = {startup = edit_startup, verified = true, character = a.character,
                    style = a.style, build_label = config.build_label, action_id = p.action_id}; invalidate()
            else message = "请先选中我方的响应动作。" end
        end
        if imgui.button("当前为满 Drive，记录最大值") then
            if a.drive and a.drive > 0 then config.drive_max[config.build_label .. ":" .. tostring(a.character)] = a.drive; invalidate() end
        end
        text("场地边界手动登记：先移动到对应墙边，再点按钮。换场地要重录。")
        if imgui.button("我方当前位置记为左边界") then
            config.stage_bounds = config.stage_bounds or {}; config.stage_bounds.left = a.x; invalidate()
        end
        if imgui.button("我方当前位置记为右边界") then
            config.stage_bounds = config.stage_bounds or {}; config.stage_bounds.right = a.x; invalidate()
        end
        if imgui.button("保存登记") then save() end
    end
end

local function reference_ui()
    text("参考数据：FAT — https://github.com/D4RKONION/FAT")
    text("32 个角色名称 / 2572 条记录；版本与游戏动作映射尚未验证。")
    if not reference then
        if imgui.button("载入本地招式参考") then
            local good, v = pcall(json.load_file, "FootworkCoach/move_reference.json")
            if good and type(v) == "table" and type(v.moves) == "table" then reference = v
            else message = "招式参考载入失败" end
        end
        return
    end
    local changed, value = imgui.input_text("搜索角色或招式（英文）", search)
    if changed then search = value end
    if #search < 2 then text("输入至少两个字符，最多显示 12 项。"); return end
    local count, needle = 0, string.lower(search)
    for _, row in ipairs(reference.moves) do
        if string.find(string.lower(row.character .. " " .. row.name .. " " .. tostring(row.raw.numCmd or "")), needle, 1, true) then
            local r = row.raw
            text(row.character .. " / " .. row.name .. " / " .. tostring(r.numCmd or ""))
            text(string.format("发生 %s | 持续 %s | 收招 %s | 被防 %s", tostring(r.startup or "?"), tostring(r.active or "?"), tostring(r.recovery or "?"), tostring(r.onBlock or "?")))
            text("Modern: " .. tostring(r.ezCmd or "未知") .. " | 状态：仅参考")
            count = count + 1; if count >= 12 then break end
        end
    end
    if count == 0 then text("本地快照没有匹配记录；不会补猜数据。") end
end

local function active_topic()
    if session.tab==4 and session.topic then return session.topic end
    if session.tab==3 and pause_event and pause_event.module then return pause_event.module end
    local point=session.points[session.selected]
    if session.tab==2 or session.tab==3 then return point and point.kind or (config.module=="all" and "spacing" or config.module) end
    return config.module=="all" and "spacing" or config.module
end
local function action(label,fn,help)
    actions[#actions+1]={label=label,fn=fn}
    local prefix=focus==#actions and "> " or "  "
    if imgui.button(prefix..label.."##coach"..#actions) then fn() end
    if focus==#actions and scroll_focus and imgui.set_scroll_here_y then imgui.set_scroll_here_y(0.5) end
    if help and focus==#actions then text(help) end
end
local function prepare(kind)
    if session.state=="restoring"then message="请等待原生恢复完成，再准备练习";return end
    comparison:cancel("new_preparation")
    session.builtin_only=nil
    if config.enabled and Core.allowed(adapter:context()) then snap=adapter:snapshot() end
    local topic=active_topic()
    pending_plan=nil;bridge:disarm("new_preparation")
    local good,reason=coach:prepare(kind,snap)
    if good then
        session.topic=topic;session.tab=4;focus=1
        if Executor.writable(snap.context)and re.on_pre_application_entry then anchor_request=Util.copy(snap)end
    else message=reason end
end
local function guide_text()
    if not config.enabled then return"下一步：启用教练，或选新手短退演示"end
    if session.state=="native_takeover"then return"下一步：请求原生接管，并选择代入玩家"end
    if session.state=="ready"then
        if anchor_request then return"正在保存练习起点，请稍候"end
        if session.control_confirmed~=config.side then return"下一步：确认实际控制 "..config.side.."P"end
        return"下一步：开始本次练习，然后松开全部按键"
    end
    if session.state=="result"then return"练习结束：查看结果，或返回起点重练"end
    if session.state=="restore_required"or session.state=="restoring"then return"正在核对恢复起点；失败说明见状态行"end
    return"下一步：在练习页准备演示或人工练习"
end
local function quick_demo()
    if not Core.allowed(adapter:context())then return end
    config.enabled=true;config.module="spacing";demo_index=1;invalidate("quick_demo")
    prepare("demo")
    if session.state=="ready"or session.state=="native_takeover"then session.builtin_only=true end
    message="已准备短退演示；先确认实际控制 "..config.side.."P，再开始并松键"
end
local function bookmark()
    if not snap then return end
    if coach:bookmark(snap)then
        if snap.paused and Executor.writable(snap.context) then anchor_request=Util.copy(snap)end
        message="已加入本地局面列表；训练快照最多保留最近 8 个起点"
    end
end
local function start_attempt()
    if not config.enabled then message="先启用本次教练";return end
    if anchor_request then message="正在保存训练起点，请稍候";return end
    snap=adapter:snapshot()
    if session.state~="ready"then message="先准备本次演示或人工练习";return end
    if session.control_confirmed~=config.side then message="先确认游戏当前实际控制所选玩家";return end
    if session.kind=="demo" then
        local plan=comparison:active()and comparison:current().plan or coach:plan(active_topic(),demo_index,session.builtin_only)
        if not plan then message="此方案只有说明，尚无经过本地核对的输入计划";return end
        if not bridge.hook_ready then message=bridge.diagnostic;return end
        if session:start(snap) then
            local automatic=pause.held and pause:acquire("practice_launch")
            pending_plan={plan=plan,side=config.side,token=session.token,automatic=automatic}
            if automatic and native_ui then native_ui:suspend() end
            message=automatic and "松开全部按键后自动开始演示" or "松开所有按键，再用游戏原生菜单继续";session.open=false
        end
    elseif session:start(snap) then
        if session.kind=="record" and not coach.recorder:arm(snap,config.side,config.build_label) then
            session:stop("record_unavailable");message="录制需要本机版本标签、角色和游戏输入字段";return
        end
        if pause.held and pause:acquire("practice_launch") then
            launch_wait=session.token;if native_ui then native_ui:suspend() end
            message="松开全部按键后自动开始练习"
        else message="用游戏原生菜单继续，观察接下来 120 帧；可提前结束" end
        session.open=false
    end
end
local function start_comparison()
    snap=adapter:snapshot()
    if not Core.allowed(snap.context)or not snap.players then return end
    if session.state~="ready"or session.control_confirmed~=config.side then
        prepare("demo");message="先在练习页确认实际控制方，再选择比较方案";return
    end
    local available,why=restorer:available(snap)
    if not available then message=Util.explain(why);return end
    local candidates={}
    for i,option in ipairs(Options.list(active_topic()))do
        local plan=coach:plan(active_topic(),i,session.builtin_only)
        if plan then candidates[#candidates+1]={option=i,name=option.name,plan=plan}end
    end
    local good,reason=comparison:begin(snap,config.side,candidates,session.control_confirmed)
    if not good then message=Util.explain(reason);return end
    demo_index=comparison:current().option;session.kind="demo";start_attempt()
    if session.state~="waiting_resume"then comparison:cancel("start_failed")end
end
local function end_menu_attempt()
    comparison:cancel("menu_closed");restorer:cancel("menu_closed");restore_request,takeover_request,takeover_ready_kind=nil,nil,nil
    bridge:disarm("menu_closed");coach.recorder:cancel("menu_closed");session:stop("menu_closed")
    pending_plan,launch_wait=nil,nil
end
local function command(cmd)
    if cmd=="toggle" then
        if native_ui and native_ui.ready and config.native_menu then
            if native_ui:is_open() then end_menu_attempt();native_ui:suspend();session.open=false;resume_request=true
            else session.open=true;local good,why=native_ui:open();if not good then message=Util.explain(why) end end
        else session.open=not session.open end
    elseif cmd=="stop" then
        comparison:cancel("user_stop")
        bridge:disarm("user_stop");coach.recorder:cancel("user_stop");session:stop("user_stop")
        restorer:cancel("user_stop");restore_request=nil
        pending_plan,launch_wait=nil,nil;resume_request=true;message="本次练习已停止"
        native_ui:suspend();session.open=false
    elseif cmd=="retry" then
        comparison:cancel("manual_retry")
        bridge:disarm("retry");coach.recorder:cancel("retry");pending_plan,launch_wait=nil,nil
        local point=session.points[session.selected];restore_request=session.tab==2 and point and point.snapshot or session.start_snapshot or (point and point.snapshot)
        if not restore_request then message="还没有可返回的起点；先标记局面或完成一次练习";return end
        restore_kind=session.kind or "human";session:retry();session.open=true;session.tab=4
    elseif cmd=="bookmark" and snap then bookmark()
    elseif not session.open then return
    elseif cmd=="tab_left" then session.tab=(session.tab-2)%#tab_names+1;focus=1
    elseif cmd=="tab_right" then session.tab=session.tab%#tab_names+1;focus=1
    elseif cmd=="up" then focus=math.max(1,focus-1)
    elseif cmd=="down" then focus=math.min(math.max(1,#actions),focus+1)
    elseif cmd=="previous" then
        if session.tab==2 then pause_event=nil end
        if session.tab==2 then session.selected=math.max(1,session.selected-1) else demo_index=math.max(1,demo_index-1) end
    elseif cmd=="next" then
        if session.tab==2 then pause_event=nil end
        if session.tab==2 then session.selected=math.min(#session.points,session.selected+1) else demo_index=math.min(#Options.list(active_topic()),demo_index+1) end
    elseif cmd=="demo" then prepare("demo")
    elseif cmd=="human" then prepare("human")
    elseif cmd=="confirm" and actions[focus] then actions[focus].fn()
    elseif cmd=="back" then
        comparison:cancel("back")
        if session.state~="observe" then bridge:disarm("back");coach.recorder:cancel("back");session:stop("back");pending_plan=nil else session.open=false end
    end
end
local function decision()
    text("暂停决策板：候选附带适用条件；不是必胜答案。")
    local point=session.points[session.selected]
    if point then text("观察："..point.label.." | "..point.side.."P | 源帧 "..tostring(point.snapshot.source_frame)) end
    local options=Options.list(active_topic())
    demo_index=math.max(1,math.min(demo_index,#options))
    local option=options[demo_index]
    if not option then text("此项暂未整理可展示方案");return end
    text(string.format("方案 %d/%d：%s",demo_index,#options,option.name));text(option.why);text(option.condition)
    action("上一个方案",function() demo_index=math.max(1,demo_index-1) end)
    action("下一个方案",function() demo_index=math.min(#options,demo_index+1) end)
    action("准备游戏内演示 [X]",function() prepare("demo") end,"先原生暂停；只执行已有输入计划的方案，不承诺命中")
    action("我来练习 [Y]",function() prepare("human") end)
    action("比较已有输入方案",start_comparison)
    if coach:plan(active_topic(),demo_index) then text("本方案有基本移动输入计划；执行与结果需要目标游戏验证。")
    else text("本方案目前只有说明，当前版本未实现此招式的游戏输入计划。") end
    if imgui.collapsing_header("动作顺序示意") then
        local x,label=Options.pose(option,os.clock()-demo_start)
        imgui.progress_bar(math.max(0,math.min(1,0.5+x*0.5)),{360,22},label)
        text("只表示顺序，不模拟命中或对手反应。")
    end
end
local state_names={observe="观察",native_takeover="等待原生接管",ready="核对准备",waiting_resume="等待原生继续",running="练习中",result="结果",restore_required="等待原生恢复",restoring="原生恢复中"}
local function practice()
    text("状态："..(state_names[session.state] or session.state))
    if session.reason then text(session.reason) end
    action("交给游戏原生菜单",function() session.open=false;controls:reset() end,"原生操作完成后，用当前修饰键+↑ 返回教练面板")
    if session.state=="ready" then
        text("代入分析 "..config.side.."P 不会更改原生控制方。")
        action("确认游戏当前控制 "..config.side.."P",function()
            if not session:confirm_control(config.side,snap) then message="当前起点已变化，请重新准备" end
        end)
        text("控制方核对："..(session.control_confirmed and "已确认" or "未确认"))
        action("开始本次练习",start_attempt,"准备后松开按键，再用游戏原生菜单继续")
        action("从当前起点比较方案",start_comparison)
    elseif session.state=="running" or session.state=="waiting_resume" then
        text("已观察 "..tostring(session.samples or 0).." / 120 帧")
        action("结束并看结果",function()
            bridge:disarm("finish");pending_plan=nil;session:finish("manual_finish")
            if coach.recorder.anchor then coach.recorder.anchor=nil;coach.recorder.status="captured" end
        end)
    elseif session.state=="result" then
        local r=session.result
        text(string.format("记录 %d 帧 | 接触 %s | 首次输入变化 %s",r.frames,r.contact,tostring(r.input_change_after_frames or "未观察到")))
        text(string.format("血量变化 %s | Drive 变化 %s | 双方距离变化 %.3f",tostring(r.hp_change),tostring(r.drive_change),r.distance_change))
        text("以上是观测结果，不是纯反应时间；未定义合格标准的题目不打通过分。")
        if comparison.state=="result"then text(comparison:summary())end
        if session.kind=="record" then
            action("保存本人录制为当前方案",function()
                if coach:save_recording(active_topic(),demo_index) then save();message="已保存本机输入方案；不代表已验证应对成功" else message="没有可用的连续输入录制" end
            end)
        end
        action("返回起点重练",function() command("retry") end)
    end
    action("准备演示",function() prepare("demo") end)
    action("准备人工练习",function() prepare("human") end)
    action("录制我方演示方案",function() prepare("record") end,"亲自操作 120 帧，结果页明确保存；按版本、角色和控制方式绑定")
    if session.state=="native_takeover" then action("请求原生接管所选玩家",function()takeover_request=config.side end)end
    action("停止本次练习",function() bridge:disarm("user_stop");coach.recorder:cancel("user_stop");session:stop("user_stop");pending_plan=nil end)
    text("教练可自动暂停；精确恢复与接管能力以当前原生接口的核对结果为准。")
end
local function export()
    local value=coach:export();value.adapter=adapter.capabilities
    value.comparison={state=comparison.state,rows=Util.copy(comparison.rows)}
    value.native={pause=pause.status,restore=restorer.status,replay=replay.status,replay_enum=Util.copy(replay.enum or{}),
        replay_side_actions=Util.copy(replay.actions),input_hook=bridge.diagnostic,
        ui_error=native_ui and native_ui.error,game_verified=false}
    -- Unique file name; never replace an earlier session.
    export_serial=(export_serial or 0)+1
    local stem="FootworkCoach/session-"..os.date("%Y%m%d-%H%M%S").."-"..tostring(math.floor(os.clock()*1000000)).."-"..export_serial..".json"
    local good,out=pcall(json.dump_file,stem,value)
    message=good and out==true and ("已导出 "..stem) or "导出失败"
end
local function home()
    text(guide_text())
    action("新手：准备短退演示",quick_demo,"不需要动作校准；准备后仍需确认实际控制方并点击开始")
    action(config.enabled and "关闭本次教练" or "启用本次教练",function() config.enabled=not config.enabled;invalidate("toggle_enabled") end)
    action("代入玩家："..config.side.."P",function() config.side=3-config.side;invalidate("side_changed") end)
    action("训练项目："..module_names[index_of(module_keys,config.module)],function()
        config.module=module_keys[index_of(module_keys,config.module)%#module_keys+1];invalidate("topic_changed")
    end)
    if not config.enabled then text("首次使用：到设置登记本机动作与距离；资料名称不会自动开启应对规则。");return end
    if not snap or not snap.players then text("等待训练状态："..tostring(adapter.diagnostics.last_error or "未知"));return end
    text(string.format("源帧 %s | 角色 %s / %s | %s",tostring(snap.source_frame),tostring(snap.players[1].character),tostring(snap.players[2].character),snap.paused and "原生暂停中" or "观察中"))
    if coach.cue then text("最近观察："..coach.cue.text) end
    if snap.context.mode==24 then text("回放中的响应属于原录像玩家，不作为当前用户反应成绩。") end
    if config.recording_only and snap.context.mode==2 and not snap.recording_playing then text("等待假人录像播放；可在设置关闭此限制") end
    action("标记当前局面",bookmark)
    action("查看方案",function()
        if coach.cue and (coach.cue.code=="retreat_stop" or coach.cue.code=="approach_brake" or coach.cue.code=="own_whiff") then demo_index=4 end
        session.tab=3;focus=1
    end)
    action("导出本地观察记录",export)
    if snap.paused then decision() end
end
local function points()
    if #session.points==0 then text("还没有局面书签；"..modifier_name.."+→ 标记当前位置。");return end
    session.selected=math.max(1,math.min(#session.points,session.selected))
    local p=session.points[session.selected]
    text(string.format("局面 %d/%d | %dP | 源帧 %s",session.selected,#session.points,p.side,tostring(p.snapshot.source_frame)));text(p.label)
    text("书签保存观测状态，不是完整存档；选中不会改变游戏位置。")
    action("上一个局面",function() pause_event=nil;session.selected=math.max(1,session.selected-1) end)
    action("下一个局面",function() pause_event=nil;session.selected=math.min(#session.points,session.selected+1) end)
    action("查看此局面方案",function() pause_event=nil;session.tab=3;focus=1 end)
    action("原生恢复到此处",function() command("retry");session.tab=4;focus=1 end)
    if #coach.events>0 then text("本次观察 "..#coach.events.." 条，练习 "..#session.attempts.." 次") end
end
local function data_ui()
    text(knowledge:summary())
    text(knowledge:times())
    text(knowledge:source_text())
    text(coach.universal:summary());text(coach.universal:details())
    local choices=knowledge:reference_choices()
    for _,role in ipairs({"own","opponent"})do
        local r=role
        combo(r=="own"and"我方资料角色"or"对方资料角色",(knowledge.reference_selection[r]or 0)+1,choices,function(v)knowledge:select_character(r,v)end)
    end
    text(knowledge:move_text(snap,config.side));text(knowledge:move_details(snap,config.side))
    action("上一条招式参考",function()knowledge:select_move(-1,snap,config.side)end)
    action("下一条招式参考",function()knowledge:select_move(1,snap,config.side)end)
    action("跟随当前对方动作",function()knowledge.follow_action=true end)
    text(knowledge:response_text(snap,config.side));text(knowledge:response_details())
    if snap and snap.players then
        local character=snap.players[config.side].character
        text(knowledge:text(character,active_topic()));text(knowledge:details(character,active_topic()))
        action("上一条路线参考",function()knowledge:select(-1,character,active_topic())end)
        action("下一条路线参考",function()knowledge:select(1,character,active_topic())end)
    end
    action("重新加载离线资料",function()knowledge:reload()end)
    if not catalog then local good,v=pcall(json.load_file,"FootworkCoach/command_candidates.json");if good then catalog=v end end
    text("动作指令候选：SF6_Tools / MIT；与 FAT 帧表分开保存。")
    if snap and snap.players then for i,p in ipairs(snap.players) do
        local row=Catalog.lookup(catalog,p.character,p.action_id,p.style)
        text(i.."P | 动作 "..tostring(p.action_id).." | "..(row and row.character.." "..row.command or "来源未覆盖"))
    end end
    text("来源候选未通过本机版本验证，不用它推导必定确反或自动攻击。")
    if coach.geometry then
        local g=coach.geometry.opponent
        text("当前对方攻击箱："..(g.known and g.reason or "未知"))
        if g.horizontal_gap then text(string.format("当前同高度矩形最小水平间隙 %.4f",g.horizontal_gap)) end
        text("矩形相交只是几何证据，不代表命中；无敌、护甲、飞道具另需判断。")
    end
    reference_ui()
end
local function controller_settings()
    action("手柄设备："..config.device,function() config.device=config.device%4+1;config.native_func_confirmation=nil;controls:reset() end)
    action("仅假人录像播放时分析："..tostring(config.recording_only),function() config.recording_only=not config.recording_only;invalidate() end)
    action("1P 控制方式："..config.p1_style,function() config.p1_style=config.p1_style=="modern" and "classic" or "modern";invalidate() end)
    action("2P 控制方式："..config.p2_style,function() config.p2_style=config.p2_style=="modern" and "classic" or "modern";invalidate() end)
    if native_binding then
        text("原生 Func 候选 HID 掩码 "..tostring(native_binding.mask))
        action("已在游戏设置核对此手柄的 Func",function()
            if config.build_label=="unverified" or config.build_label=="" then message="先填写本机版本标签";return end
            config.native_func_confirmation={build=config.build_label,device=config.device,mask=native_binding.mask};controls:reset()
        end)
    else text("原生 Func 无法完整读取，使用 View。") end
    action("保存设置",save)
    text(bridge.diagnostic)
    if imgui.collapsing_header("高级设置与校准") then settings();calibration(snap) end
end
local function panel()
    actions={}
    local view_tab=session.tab
    scroll_focus=focus~=last_focus or view_tab~=last_tab
    text("SF6 训练教练 0.3.0 | "..tab_names[session.tab].." | 本地训练与回放")
    text(modifier_name.."+↑ 打开/收起  ↓停止  ←重练  →书签 | LB/RB 换页")
    text("方向键选择 / A确认 / B返回 / X演示 / Y练习")
    if session.tab==1 then home() elseif session.tab==2 then points() elseif session.tab==3 then decision()
    elseif session.tab==4 then practice() elseif session.tab==5 then data_ui() else controller_settings() end
    focus=math.max(1,math.min(focus,math.max(1,#actions)))
    if message~="" then text(message) end
    last_focus,last_tab=focus,view_tab
end

local function stop_training()
    comparison:cancel("user_stop")
    restorer:cancel("user_stop");restore_request=nil
    bridge:disarm("user_stop");coach.recorder:cancel("user_stop");session:stop("user_stop")
    pending_plan,launch_wait,resume_request=nil,nil,nil
    resume_request=true;native_ui:suspend();session.open=false;message="本次练习已停止"
end
-- Controller calibration shares the same selected action and fields as the
-- detailed panel; it never promotes source catalog rows automatically.
local function mapping_entry()
    selected_move=math.max(1,math.min(selected_move,#recent[selected_side]))
    return recent[selected_side][selected_move]
end
local function mapping_snapshot()
    if not config.enabled then message="先启用本次教练，再回到游戏执行目标动作";return nil end
    local s=adapter:snapshot()
    if not Core.allowed(s.context)or not s.players or not s.paused then message="先在允许场景暂停，再登记";return nil end
    return s
end
local function mapping_store()
    invalidate("calibration_changed");save();message="校准已保存；只适用于当前档案与题目条件"
end
local calibration_model={kind_names=kind_names,
    profile_text=function()return "本地校准档案："..config.build_label.."（A 新建）"end,
    new_profile=function()
        config.build_label="local-"..os.date("%Y%m%d-%H%M%S").."-"..math.floor(os.clock()*1000000)
        config.native_func_confirmation=nil;mapping_store()
    end,
    get=function(k)return ({side=selected_side,kind=selected_kind,ground=edit_ground,stationary=edit_stationary,
        active=edit_active_end,uncancelable=edit_uncancelable,startup=edit_startup})[k]end,
    set=function(k,v)
        if k=="side"then selected_side=v;selected_move=1 elseif k=="kind"then selected_kind=v
        elseif k=="ground"then edit_ground=v elseif k=="stationary"then edit_stationary=v
        elseif k=="active"then edit_active_end=v elseif k=="uncancelable"then edit_uncancelable=v
        elseif k=="startup"then edit_startup=v end
    end,
    select=function(delta)selected_move=math.max(1,math.min(#recent[selected_side],selected_move+delta))end,
    action_text=function()
        local p=mapping_entry();if not p then return"暂无近期动作；继续游戏执行后再打开"end
        if not catalog then local good,v=pcall(json.load_file,"FootworkCoach/command_candidates.json");if good then catalog=v end end
        local row=Catalog.lookup(catalog,p.character,p.action_id,p.style)
        return selected_side.."P 动作 "..tostring(p.action_id).." / "..selected_move.." / 总帧 "..tostring(p.action_total)..(row and(" / 候选 "..row.command)or"")
    end,
    register=function()
        local s,p=mapping_snapshot(),mapping_entry();if not s or not p then return end
        if config.build_label=="unverified"or config.build_label==""or not p.character then message="先新建本地校准档案";return end
        config.moves[Config.key(config,p)]={name=tostring(p.action_id),kind=kinds[selected_kind],verified=true,style=p.style,
            build_label=config.build_label,ground_normal=edit_ground,stationary=edit_stationary,
            active_end=edit_active_end>0 and edit_active_end or nil,uncancelable=edit_uncancelable};mapping_store()
    end,
    range=function(own)
        local s,p=mapping_snapshot(),mapping_entry();if not s or not p then return end
        local expected=own and config.side or 3-config.side
        if selected_side~=expected then message="请先选择对应玩家的目标动作";return end
        local r=config.ranges[s.matchup_key]or{own=0,opponent=0,band=0.45,margin=0.12}
        local field=own and"own"or"opponent";r[field]=math.abs(s.players[1].x-s.players[2].x);r[field.."_action_id"]=p.action_id;r.verified=false
        config.ranges[s.matchup_key]=r;mapping_store()
    end,
    confirm_ranges=function()
        local s=mapping_snapshot();if not s then return end;local r=config.ranges[s.matchup_key]
        if not r or r.own<=0 or r.opponent<=0 then message="先分别测量并记录双方指定招式的边界";return end
        r.verified=true;mapping_store()
    end,
    response=function()
        local s,p=mapping_snapshot(),mapping_entry();if not s or not p then return end
        if selected_side~=config.side or config.build_label=="unverified"then message="先选择我方响应动作并新建校准档案";return end
        local a=s.players[config.side];config.response_move={startup=edit_startup,verified=true,character=a.character,style=a.style,
            build_label=config.build_label,action_id=p.action_id};mapping_store()
    end,
    drive=function()
        local s=mapping_snapshot();if not s then return end;local a=s.players[config.side]
        if a.drive and a.drive>0 then config.drive_max[config.build_label..":"..tostring(a.character)]=a.drive;mapping_store()end
    end,
    bound=function(edge)
        local s=mapping_snapshot();if not s then return end
        config.stage_bounds=config.stage_bounds or{};config.stage_bounds[edge]=s.players[config.side].x;mapping_store()
    end,
}
native_ui=NativeUI.new(sdk,_G.thread,adapter,pause,{
    config=config,session=session,module_keys=module_keys,module_names=module_names,
    guide_text=guide_text,quick_demo=quick_demo,
    message=function(v)message=v end,status=function()
        return (state_names[session.state] or session.state).." | "..config.side.."P | "..(message~="" and message or (coach.cue and coach.cue.text or "等待训练点"))
    end,
    configure=function(k,v) config[k]=v;if k=="device" then config.native_func_confirmation=nil;controls:reset() end;invalidate("setting_changed") end,
    bookmark=bookmark,
    resume=function()end_menu_attempt();pause:acquire("practice_launch");pause:acquire("menu_release");menu_release_wait=true;if native_ui then native_ui:suspend()end;session.open=false end,
    closing=function()end_menu_attempt();pause:acquire("menu_release");menu_release_wait=true end,
    closed=function()session.open=false;menu_release_wait=true end,
    export=export,save=save,prepare=prepare,start=start_attempt,stop=stop_training,calibration=calibration_model,
    compare=start_comparison,
    takeover=function()if session.state=="native_takeover"then takeover_request=config.side else message="先在游戏回放中准备演示或练习"end end,
    confirm_control=function()snap=adapter:snapshot();if not session:confirm_control(config.side,snap)then message="当前局面或实际控制方未核对"else message="已核对实际控制方"end end,
    finish=function()bridge:disarm("finish");pending_plan=nil;session:finish("manual_finish");pause_request="result" end,
    retry=function()command("retry");if restore_request then message=session.reason end end,
    select_point=function(delta)pause_event=nil;session.selected=math.max(1,math.min(#session.points,session.selected+delta))end,
    select_option=function(delta)demo_index=math.max(1,math.min(#Options.list(active_topic()),demo_index+delta))end,
    point_text=function()local p=session.points[session.selected];return p and (session.selected.."/"..#session.points.." | 源帧 "..tostring(p.snapshot.source_frame).." | "..p.label)or"还没有局面书签"end,
    option_text=function()local o=Options.list(active_topic())[demo_index];return o and (demo_index..". "..o.name)or"没有可用方案"end,
    option_reason=function()
        local o=Options.list(active_topic())[demo_index];if not o then return"没有可用方案"end
        return o.why.." "..o.condition..(coach:plan(active_topic(),demo_index)and" 已有可执行输入，可准备演示。"or" 尚未录制输入；可先本人演示并保存。")
    end,
    result_text=function()
        if comparison.state=="result"then return comparison:summary()end
        local r=session.result;return r and("帧 "..r.frames.." | "..Util.contact_label(r.contact).." | 输入变化 "..tostring(r.input_change_after_frames or"未观察到")..
            " | 自身血量 "..tostring(r.hp_change).." | 对方血量 "..tostring(r.opponent_hp_change).." | Drive "..tostring(r.drive_change).." | 距离 "..tostring(r.distance_change))or"尚无练习结果"
    end,
    save_plan=function()if coach:save_recording(active_topic(),demo_index)then save()else message="没有连续录制可保存"end end,
    data_text=function()return knowledge:summary()end,
    data_time=function()return knowledge:times()end,
    data_update=function()return knowledge:update_text()end,
    source_text=function()return knowledge:source_text()end,
    universal_text=function()return coach.universal:summary()end,
    universal_details=function()return coach.universal:details()end,
    reference_choices=function()return knowledge:reference_choices()end,
    reference_selected=function(role)return(knowledge.reference_selection[role]or 0)+1 end,
    reference_character=function(role,index)knowledge:select_character(role,index)end,
    move_text=function()return knowledge:move_text(snap,config.side)end,
    move_details=function()return knowledge:move_details(snap,config.side)end,
    select_move=function(delta)knowledge:select_move(delta,snap,config.side)end,
    follow_action=function()knowledge.follow_action=true end,
    response_text=function()return knowledge:response_text(snap,config.side)end,
    response_details=function()return knowledge:response_details()end,
    route_text=function()return knowledge:text(snap and snap.players and snap.players[config.side].character,active_topic())end,
    route_details=function()return knowledge:details(snap and snap.players and snap.players[config.side].character,active_topic())end,
    select_route=function(delta)knowledge:select(delta,snap and snap.players and snap.players[config.side].character,active_topic())end,
    reload_data=function()knowledge:reload();message=knowledge.status end,
    confirm_func=function()
        if native_binding and config.build_label~="unverified" and config.build_label~="" then
            config.native_func_confirmation={build=config.build_label,device=config.device,mask=native_binding.mask};controls:reset()
        else message="Func 或游戏版本未核对，继续使用 View"end
    end,
    fallback=function()config.native_menu=false;session.open=true;session.tab=6 end,
})
-- A quiet training session starts unobstructed. Only an explicit shortcut or
-- coaching event opens the native menu; ordinary buttons remain game input.
if native_ui.ready and config.native_menu then session.open=false end
-- Native UI/pause calls run on the game thread. Requests from rendering callbacks
-- only queue work; no battle timing is advanced to work around UI transitions.
if re.on_pre_application_entry then re.on_pre_application_entry("LateUpdateBehavior",function()
    if not runtime_alive then return end
    if not Core.allowed(adapter:context()) then restorer:cancel("mode_changed");pause:release_all();native_ui:suspend();native_ui:tick();return end
    if anchor_request then
        local target=anchor_request;anchor_request=nil
        local good,why=restorer:capture(target)
        if not good then message="训练起点保存失败："..Util.explain(why)end
    end
    if takeover_request then
        local side=takeover_request;takeover_request=nil;takeover_kind=session.kind or "human"
        bridge:disarm("native_takeover");pending_plan=nil
        native_ui:suspend();native_ui:tick();pause:release_all()
        local good,why=replay:takeover(side)
        if good then session.open=false
        else message=Util.explain(why)end
    end
    if replay.status=="waiting_native_takeover"then
        local status=replay:tick()
        if status=="takeover_observed"then pause_request="takeover_anchor";takeover_ready_kind=takeover_kind;session.tab=4
        elseif status~="waiting_native_takeover"then message=Util.explain(status);session.open=true;native_ui:open(4)end
    end
    if restore_request then
        local target=restore_request;restore_request=nil;pause_request,resume_request=nil,nil
        bridge:disarm("restoring");coach.recorder:cancel("restoring");pending_plan,launch_wait=nil,nil
        local good,why=restorer:request(target,adapter:snapshot())
        if good then session.state="restoring";native_ui:suspend();session.open=false
        else
            comparison:cancel(why);message="原生恢复不可用："..Util.explain(why);session.reason=message
            session.open=true;session.tab=4;native_ui:open(4)
        end
    end
    if session.state=="restoring" then
        local state=restorer:tick(adapter:snapshot())
        if state=="verified" then
            snap=restorer.result;coach:prepare(restore_kind,snap);session.open=true;session.tab=4
            session.restore_evidence="native_rewind_with_observed_readback"
            message="原生恢复已通过观测字段核对；确认实际控制方后开始"
            if comparison.state=="restoring"then
                if comparison:restored(snap)and session:confirm_control(comparison.side,snap)then
                    demo_index=comparison:current().option;start_attempt()
                else comparison:cancel("control_or_anchor_changed");native_ui:open(4)end
            else native_ui:open(4)end
        elseif state~="waiting_native" and state~="verifying_pause"and state~="verifying_snapshot" then
            comparison:cancel(state)
            session.state="restore_required";session.open=true;message=Util.explain(state);session.reason=message
            native_ui:open(4)
        end
    end
    if resume_request then
        if bridge:buttons_released()then
            resume_request=nil;menu_release_wait=nil
            if snap then auto_resume_grace={segment=snap.segment_key,until_frame=snap.frame+180} end
            pause:release_all()
        else pause:acquire("menu_release");menu_release_wait=true end
    end
    if pause_request then
        local reason=pause_request;pause_request=nil
        local good,why=pause:acquire(reason)
        if good then
            local paused=adapter:snapshot()
            if paused.paused and Executor.writable(paused.context) then restorer:capture(paused)end
            session.open=true
            if native_ui.ready and config.native_menu then native_ui:open(session.tab) end
        else message="自动暂停未完成："..Util.explain(why) end
    end
    pause:poll()
    if takeover_ready_kind and pause:confirmed()then
        local current=adapter:snapshot()
        if current.paused and current.players and current.context.native_takeover_verified then
            coach:prepare(takeover_ready_kind,current);restorer:capture(current);takeover_ready_kind=nil;session.open=true;session.tab=4
            message="已进入原生接管；确认实际控制方后开始";native_ui:open(4)
        end
    end
    native_ui:tick()
end)end

-- Prefer simulation frame-end observations; on_frame remains a deduplicated
-- fallback. Hook callbacks are invalidated on script reset.
local frame_hook_alive=true
local function collect()
    if not config.enabled then return end
    local s=adapter:snapshot()
    if not Core.allowed(s.context) then clear_live("context_changed");return end
    snap=s;observe(s);coach:update(s)
    if coach.executor.status=="completed" and session.kind=="demo" then bridge:disarm("completed") end
    if session.kind=="demo" and (coach.executor.status=="human_override" or coach.executor.status=="controller_unavailable") then
        session:finish(coach.executor.status);bridge:disarm(coach.executor.status)
    end
    if comparison.state=="running"and session.state=="result"then
        local state=comparison:complete(session.result)
        if state=="restore"then
            restore_request=comparison.anchor;restore_kind="demo";session.state="restore_required"
            message="已记录当前方案，正在请求恢复同一起点";return
        end
    elseif comparison.state=="running"and session.state=="observe"then comparison:cancel(session.reason or"interrupted")end
    if session.state=="result" then
        bridge:disarm("attempt_finished")
        if last_result~=session.result then
            last_result=session.result;message="本次练习已结束；查看结果或返回起点重练"
        end
        session.open=true;session.tab=4
        if not s.paused then pause_request="result" end
    elseif config.auto_pause and session.state=="observe" and coach.cue and (coach.cue.priority or 0)>=2 and not s.paused
        and not(auto_resume_grace and auto_resume_grace.segment==s.segment_key and s.frame<auto_resume_grace.until_frame)then
        local point=tostring(s.segment_key)..":"..tostring(coach.cue.coach_id)
        if point~=last_auto_point then
            last_auto_point=point;pause_event=coach.cue;message=coach.cue.text;session.tab=3
            if coach.cue.code=="retreat_stop"or coach.cue.code=="approach_brake"or coach.cue.code=="own_whiff"then demo_index=4 end
            pause_request="coaching_point"
        end
    end
end
local hook_ok=pcall(function()
    local td=sdk.find_type_definition("app.BattleFlow")
    local method=td and (td:get_method("UpdateFrameEnd()") or td:get_method("UpdateFrameEnd"))
    if not method then error("frame_end_unavailable") end
    sdk.hook(method,function() if frame_hook_alive then collect() end end,function(retval)return retval end)
end)
adapter.diagnostics.frame_end_hook=hook_ok
re.on_frame(function()
    if not runtime_alive then return end
    if not Core.allowed(adapter:context()) then clear_live("mode_disabled");return end
    knowledge:poll()
    if config.enabled then collect() elseif snap then clear_live("disabled") end
    if not Core.allowed(adapter:context()) then clear_live("context_changed");return end
    bridge.device=config.device-1
    local pad=bridge:pad();native_binding=bridge:func_binding()
    modifier,modifier_name=Controls.resolve(native_binding,config.native_func_confirmation,config.build_label,config.device)
    bridge.modifier=modifier
    if pad then for _,cmd in ipairs(controls:update(pad.mask,pad.device,modifier,session.open and not native_ui:is_open(),true)) do command(cmd) end
    else controls:reset();config.native_func_confirmation=nil end
    if pending_plan then
        if pending_plan.token~=session.token or not snap or not snap.paused then
            bridge:disarm("preparation_changed");pending_plan=nil;session:stop("preparation_changed")
        elseif pad and pad.mask==0 then
            local good,reason=bridge:arm(pending_plan.side,snap,session.control_confirmed==pending_plan.side,pending_plan.plan)
            if not good then message=reason;session:stop("arm_failed");session.open=true end
            if good and pending_plan.automatic then resume_request=true end
            pending_plan=nil
        end
    end
    if launch_wait then
        if launch_wait~=session.token then launch_wait=nil
        elseif pad and pad.mask==0 then launch_wait=nil;resume_request=true end
    end
    if menu_release_wait and bridge:buttons_released()then resume_request=true end
    if not Core.allowed(adapter:context()) then clear_live("context_changed");return end
    if native_ui.ready and config.native_menu then
        if native_ui:is_open() then return end -- the game owns focus
        -- Keep the running exercise unobstructed. A visible coaching cue is
        -- the only reason to retain a passive overlay outside the native menu.
        if session.state~="observe"or not coach.cue then return end
        load_font();if font then imgui.push_font(font)end
        imgui.set_next_window_size({560,150},4)
        imgui.begin_window("SF6 Training Coach Status",true,0)
        text(modifier_name.."+↑ 打开教练 | ↓停止 ←重练 →书签")
        text(message~="" and message or (coach.cue and coach.cue.text or "观察中"))
        imgui.end_window();if font then imgui.pop_font()end
        return
    end
    if not session.open and(session.state~="observe"or not coach.cue)then return end
    load_font();if font then imgui.push_font(font) end
    imgui.set_next_window_size(session.open and {740,560} or {560,150},4)
    local open=imgui.begin_window("SF6 Training Coach",true,0)
    local good,err=pcall(function()
        if not open then config.enabled=false;session.open=false;clear_live("closed")
        elseif session.open then panel()
        else
            text("SF6 教练 | "..modifier_name.."+↑ 打开")
            text(session.state~="observe" and (state_names[session.state] or session.state) or (coach.cue and coach.cue.text or "观察中"))
        end
    end)
    imgui.end_window();if font then imgui.pop_font() end
    if not good then message=tostring(err);config.enabled=false;clear_live("ui_error") end
end)
re.on_draw_ui(function()
    if not runtime_alive then return end
    local c=adapter:context()
    if Core.allowed(c) then
        if imgui.button("打开 SF6 训练教练") then
            session.open=true
            if native_ui.ready and config.native_menu then native_ui:open()end
        end
        imgui.text("SF6 Training Coach 0.3.0: local training/replay only.")
    else imgui.text("SF6 Training Coach: OFF ("..tostring(c.reason)..").") end
end)
re.on_config_save(save)
re.on_script_reset(function() runtime_alive=false;frame_hook_alive=false;bridge:shutdown();replay:shutdown();native_ui:shutdown();clear_live("script_reset") end)
