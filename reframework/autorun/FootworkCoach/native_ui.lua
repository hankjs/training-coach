-- Native Option dialog owns D-pad/A/B focus. ImGui remains a diagnostics fallback.
local Core=require("FootworkCoach/core")
local U=require("FootworkCoach/util")
local M={};local N={};N.__index=N
function M.new(api,thread,adapter,pause,model)
    local self=setmetatable({sdk=api,model=model,adapter=adapter,ready=false,was_open=false,alive=true,pause=pause,fonts={},font_roots={}},N)
    local ok,value=pcall(function()
        return require("FootworkCoach/vendor/native_options")({sdk=api,thread=thread,pause=pause,
            allowed=function() return self.alive and model.config.native_menu and Core.allowed(adapter:context()) end,
            before_close=function()self:restore_fonts();if model.closing then model.closing()end end,
            error=function(why) self.error=tostring(why);model.message(U.explain(why)) end})
    end)
    if not ok then self.error=tostring(value);return self end
    self.opt=value;self.ready=true
    local titles={"教练","局面","方案","练习","资料","设置"}
    self.groups={}
    for i,title in ipairs(titles) do
        local group=value.group(title,"SF6 离线训练教练",{key="coach_"..i});self.groups[i]=group
        group:choice("page","页面","左右切换页面，A 确认，B 返回",titles,i,function(v)
            self:restore_fonts();group:set("page",i)
            model.session.tab=v;value.navigate("coach_"..v,true)
        end)
    end
    local function button(page,key,title,description,fn)
        return self.groups[page]:button(key,title,description,function()
            self:restore_fonts()
            local good,reason=pcall(fn)
            if not good then self.error=tostring(reason);model.message(U.explain(reason))
            elseif reason~=nil then return reason
            elseif self.pending_suspend or model.session.open==false then return"close"
            else return{open="coach_"..model.session.tab,rebuild=true}end
        end,true)
    end
    local c,s=model.config,model.session
    local function status()return model.status() end
    for i=1,6 do button(i,"status",status,"本行显示当前状态；查看方案和练习结果可切换页面",function()end) end
    if model.guide_text then
        button(1,"guide",model.guide_text,"页面在第一行左右切换；准备保存起点，确认控制方后，开始才会运行",function()end)
        button(4,"guide",model.guide_text,"准备、确认实际控制方、开始依次完成；松开全部按键后运行",function()end)
    end
    self.groups[1]:toggle("enabled","启用本次教练","仅本地训练和游戏回放生效",c.enabled,function(v)model.configure("enabled",v)end,{getter=function()return c.enabled end})
    self.groups[1]:choice("side","代入玩家","分析视角；实际接管方需要单独核对",{"1P","2P"},c.side,function(v)model.configure("side",v)end,{getter=function()return c.side end})
    self.groups[1]:choice("topic","训练项目","综合观察或单项练习",model.module_names,1,function(v)model.configure("module",model.module_keys[v])end,
        {getter=function()for i,v in ipairs(model.module_keys)do if v==c.module then return i end end;return 1 end})
    if model.quick_demo then button(1,"quick_demo","新手：准备短退演示","不需要动作校准；跳到练习页后确认实际控制方，再开始",model.quick_demo)end
    button(1,"bookmark","标记当前局面","当前源帧、双方动作、距离与资源",model.bookmark)
    button(1,"resume","继续观察","关闭教练菜单并释放教练持有的暂停",model.resume)
    button(1,"export","导出本地记录","仅写入本地 JSON",model.export)
    button(2,"point",function()return model.point_text()end,"书签保存观测字段，恢复结果需核对",function()end)
    button(2,"previous","上一个局面","选择较早的书签",function()model.select_point(-1)end)
    button(2,"next","下一个局面","选择较晚的书签",function()model.select_point(1)end)
    button(2,"restore","回到所选局面","请求游戏原生倒回，再核对实际恢复结果",model.retry)
    button(3,"option",function()return model.option_text()end,model.option_reason or"候选条件与依据；不承诺必定命中",function()end)
    if model.route_text then
        button(3,"route_reference",model.route_text,model.route_details,function()s.tab=5 end)
    end
    button(3,"previous","上一个方案","比较不同应对",function()model.select_option(-1)end)
    button(3,"next","下一个方案","比较不同应对",function()model.select_option(1)end)
    button(3,"demo","准备游戏内演示","演示已有输入计划，保留角色与版本绑定",function()model.prepare("demo")end)
    button(3,"human","我来练习","从暂停点人工操作",function()model.prepare("human")end)
    button(3,"compare","比较已有输入方案","从已确认起点依次演示，原生恢复未通过核对就停止",model.compare)
    button(4,"prepare_demo","准备演示","核对起点与实际控制方后开始",function()model.prepare("demo")end)
    button(4,"prepare_human","准备人工练习","观察 120 个连续模拟帧",function()model.prepare("human")end)
    button(4,"prepare_record","录制演示方案","亲自演示，结果页保存本机版本的输入序列",function()model.prepare("record")end)
    button(4,"takeover","请求原生回放接管所选玩家","调用本机可用的原生接管；不可用时请用游戏回放菜单",model.takeover)
    button(4,"confirm","确认当前实际控制所选玩家","以游戏原生控制方为准",model.confirm_control)
    button(4,"start","开始本次练习","松开全部按键后自动继续，任何人工输入可中止演示",model.start)
    button(4,"compare","从当前起点比较方案","依次观察 120 帧；每次恢复都须通过核对",model.compare)
    button(4,"finish","结束并看结果","记录实际接触、血量、资源及距离变化",model.finish)
    button(4,"result",function()return model.result_text()end,"首次输入变化不是纯反应时间",function()end)
    button(4,"save_plan","保存本次本人录制","只绑定本版本、角色、控制方式与当前方案",model.save_plan)
    button(4,"retry","返回起点重练","恢复后再次检查起点",model.retry)
    button(4,"stop","停止本次练习","取消输入计划、录像及准备状态",model.stop)
    button(5,"data",function()return model.data_text()end,"来源候选不能直接充当已验证确反表",function()end)
    if model.data_time then button(5,"data_time",model.data_time,"UTC 时间；完整同步窗口和历史保存在离线数据包与同步日志",function()end)end
    if model.data_update then button(5,"data_update",model.data_update,"游戏启动后台更新；失败仍可离线使用",function()end)end
    if model.source_text then button(5,"sources",model.source_text,"下载时间与上游更新时间不同；来源更新不等于匹配本机游戏版本",function()end)end
    if model.universal_text then button(5,"universal",model.universal_text,model.universal_details,function()end)end
    if model.reference_choices then
        local choices=model.reference_choices
        for _,role in ipairs({"own","opponent"})do
            local r=role
            self.groups[5]:choice("reference_"..r,r=="own"and"我方资料角色"or"对方资料角色",
                "只改变资料浏览，不改变游戏角色、代入玩家、动作映射或输入方案",choices,1,
                function(v)model.reference_character(r,v)end,{getter=function()return model.reference_selected(r)end})
        end
        button(5,"move",model.move_text,model.move_details,function()end)
        button(5,"move_previous","上一条招式参考","手动查看状态与变体，不自动认定是当前动作",function()model.select_move(-1)end)
        button(5,"move_next","下一条招式参考","来源帧数有条件时原样显示",function()model.select_move(1)end)
        button(5,"move_follow","跟随当前对方动作","多状态或变体存在歧义时，改为手动选择",model.follow_action)
        button(5,"responses",model.response_text,model.response_details,function()end)
    end
    if model.route_text then
        button(5,"route",model.route_text,model.route_details,function()end)
        button(5,"route_previous","上一条路线参考","按当前角色与训练项目查看公共资料",function()model.select_route(-1)end)
        button(5,"route_next","下一条路线参考","原文条件、资源与来源保留；需要本机复测",function()model.select_route(1)end)
        button(5,"reload_data","重新加载离线资料","成功后替换本次资料，失败继续使用已加载版本",model.reload_data)
    end
    self.groups[6]:toggle("auto_pause","发现训练点自动暂停","只在观察阶段触发；同一个提示不重复打断",c.auto_pause,function(v)c.auto_pause=v end,{getter=function()return c.auto_pause end})
    self.groups[6]:toggle("recording_only","只分析假人录像播放","游戏回放不受此限制",c.recording_only,function(v)model.configure("recording_only",v)end)
    self.groups[6]:choice("device","手柄设备","使用单个设备，不合并多个手柄输入",{"1","2","3","4"},c.device,function(v)model.configure("device",v)end)
    self.groups[6]:choice("p1_style","1P 控制方式","本机方案按控制方式分别保存",{"现代","经典"},c.p1_style=="modern" and 1 or 2,function(v)model.configure("p1_style",v==1 and "modern" or "classic")end)
    self.groups[6]:choice("p2_style","2P 控制方式","本机方案按控制方式分别保存",{"现代","经典"},c.p2_style=="modern" and 1 or 2,function(v)model.configure("p2_style",v==1 and "modern" or "classic")end)
    button(6,"func","核对并使用游戏 Func","无法可靠读取时仍使用 View",model.confirm_func)
    button(6,"save","保存设置","本地持久化；每次游戏需主动启用教练",model.save)
    if model.calibration then
        local m=model.calibration
        button(6,"profile",function()return m.profile_text()end,"这是本地校准档案标识；游戏更新后新建并重新核对",m.new_profile)
        self.groups[6]:choice("mapping_side","登记玩家","先在游戏中执行目标动作，再从近期动作中选择",{"1P","2P"},1,function(v)m.set("side",v)end,{getter=function()return m.get("side")end})
        button(6,"mapping_action",function()return m.action_text()end,"动作名称来自候选时仍需本人核对；不自动批准映射",function()end)
        button(6,"mapping_older","更早的动作","近期最多保留 24 个动作变化",function()m.select(1)end)
        button(6,"mapping_newer","更新的动作","选中实际想登记的动作",function()m.select(-1)end)
        self.groups[6]:choice("mapping_kind","动作类别","只有本人确认的动作才进入对应规则",m.kind_names,1,function(v)m.set("kind",v)end,{getter=function()return m.get("kind")end})
        self.groups[6]:toggle("mapping_ground","已核对为地面普通技","多段转动作、飞道具与派生招不能这样登记",false,function(v)m.set("ground",v)end,{getter=function()return m.get("ground")end})
        self.groups[6]:toggle("mapping_stationary","已核对出招时基本不位移","供指定普通技距离规则使用",false,function(v)m.set("stationary",v)end,{getter=function()return m.get("stationary")end})
        self.groups[6]:slider("mapping_active","有效攻击最后一帧","未知保持 0，不从总动作帧数猜有效帧",0,200,0,function(v)m.set("active",v)end,{getter=function()return m.get("active")end})
        self.groups[6]:toggle("mapping_uncancelable","已核对后段不能取消或派生","确反与差合的必要条件之一",false,function(v)m.set("uncancelable",v)end,{getter=function()return m.get("uncancelable")end})
        button(6,"mapping_save","确认并保存动作映射","以当前版本档案、角色与控制方式绑定",m.register)
        button(6,"range_own","记录我方指定招式距离","先手动测出接触边界，再选择我方对应动作",function()m.range(true)end)
        button(6,"range_other","记录对方指定招式距离","先手动测出接触边界，再选择对方对应动作",function()m.range(false)end)
        button(6,"range_confirm","确认双方距离已复测","只适用于这道题的招式、站蹲与录制条件",m.confirm_ranges)
        self.groups[6]:slider("mapping_startup","我方响应招式发生帧","选中我方响应动作后登记；不要使用未知数值",1,120,4,function(v)m.set("startup",v)end,{getter=function()return m.get("startup")end})
        button(6,"response_save","确认并保存响应发生","按选中的我方动作绑定",m.response)
        button(6,"drive_max","当前为满 Drive，登记最大值","需本人确认当前资源确实为满值",m.drive)
        self.groups[6]:slider("drive_warning","Drive 警戒线百分比","相对本人登记的满值；在跨过警戒线时提示",10,75,25,function(v)model.configure("drive_warning_fraction",v/100)end,
            {getter=function()return math.floor((c.drive_warning_fraction or 0.25)*100+0.5)end})
        button(6,"stage_left","当前位置记为左墙边界","换场地需重新记录",function()m.bound("left")end)
        button(6,"stage_right","当前位置记为右墙边界","换场地需重新记录",function()m.bound("right")end)
    end
    button(6,"diagnostics","切换到详细校准面板","动作、距离和版本标签可在详细面板登记",function()self:suspend();model.fallback()end)
    return self
end
function N:restore_fonts()
    for _,v in pairs(self.fonts)do pcall(function()
        local size=v.text:call("get_FontSize");size.w=v.w;size.h=v.h;v.text:call("set_FontSize",size)
    end)end
    self.fonts,self.font_roots={},{}
end
function N:enlarge_fonts()
    if not self.sdk.typeof or not self.opt.row_control then return end
    local text_type,control_type=self.sdk.typeof("via.gui.Text"),self.sdk.typeof("via.gui.Control")
    local function walk(control,depth,budget)
        if depth>5 or budget.count>=100 then return end
        budget.count=budget.count+1
        local texts=control:call("getChildren(System.Type)",text_type)
        for i=0,(texts and texts:call("get_Length")or 0)-1 do
            local text=texts:call("GetValue",i);local key=text:get_address()
            if not self.fonts[key]then
                local size=text:call("get_FontSize")
                if size and size.w>0 and size.h>0 then
                    self.fonts[key]={text=text,w=size.w,h=size.h}
                    size.w=size.w*1.25;size.h=size.h*1.25;text:call("set_FontSize",size)
                end
            end
        end
        local children=control:call("getChildren(System.Type)",control_type)
        for i=0,(children and children:call("get_Length")or 0)-1 do walk(children:call("GetValue",i),depth+1,budget)end
    end
    local group=self.groups[self.model.session.tab]
    for _,entry in ipairs(group and group.entries or{})do
        local control=self.opt.row_control(entry)
        if control and not self.font_roots[control:get_address()]then
            walk(control,0,{count=0});self.font_roots[control:get_address()]=true
        end
    end
end
function N:is_open()return self.ready and not self.pending_suspend and(self.pending_open~=nil or self.opt.is_open())or false end
function N:open(page)
    if not self.ready or not self.alive then return false,self.error end
    if not self.model.config.native_menu or not Core.allowed(self.adapter:context())then return false,"mode_disabled"end
    if self.pause:external() then
        self.model.message("请先关闭游戏原生暂停菜单，再打开教练")
        return false,"native_pause_menu_open"
    end
    self.model.session.tab=page or self.model.session.tab
    self.pending_open=self.model.session.tab;return true
end
function N:tick()
    if not self.ready then return end
    -- Dialog construction and teardown are game-thread work. Rendering callbacks
    -- and controller shortcuts only queue them here.
    local good,why=pcall(function()
        if self.pending_suspend then self.pending_suspend=nil;self:restore_fonts();self.opt.suspend()end
        if self.pending_open then
            local page=self.pending_open;self.pending_open=nil
            if self.alive and self.model.config.native_menu and Core.allowed(self.adapter:context())and not self.pause:external()then
                if not self.opt.ensure_built()then error("native_options_build_failed")end
                self.opt.open("coach_"..tostring(page))
            end
        end
        self.opt.tick()
        if self.opt.is_open()then pcall(self.enlarge_fonts,self)end
    end)
    if not good then self.error=tostring(why);pcall(self.opt.suspend);self.ready=false;self.model.message(U.explain(why));return end
    local opened=self:is_open()
    if self.was_open and not opened then
        self.model.session.open=false
        if self.model.closed then self.model.closed()end
    end
    self.was_open=opened
end
function N:close()self:suspend()end
function N:suspend()self.pending_open=nil;self.pending_suspend=true;self.was_open=false end
function N:shutdown()self:restore_fonts();self.alive=false;self.pending_open=nil;self.pending_suspend=nil;if self.ready then pcall(self.opt.shutdown)end end
return M
