-- Local training/replay runtime. No network, LLM, rollback writes or object edits.
local Core=require('FootworkCoach/core')
local Config=require('FootworkCoach/lesson_config')
local Adapter=require('FootworkCoach/adapter')
local Controls=require('FootworkCoach/controls')
local Lesson=require('FootworkCoach/lesson')
local Observer=require('FootworkCoach/lesson_observer')
local Adviser=require('FootworkCoach/lesson_adviser')
local Input=require('FootworkCoach/lesson_input')
local Pause=require('FootworkCoach/pause')
local Replay=require('FootworkCoach/replay')
local Knowledge=require('FootworkCoach/knowledge')
local Restore=require('FootworkCoach/restore')
local Demo=require('FootworkCoach/lesson_demo')
local Profiles=require('FootworkCoach/lesson_profiles')
local Routes=require('FootworkCoach/lesson_routes')
local UI=require('FootworkCoach/lesson_ui')
local U=require('FootworkCoach/util')
local M={version='1.0.0'};local R={};R.__index=R
function M.new(api)
    local ok,saved=pcall(api.json.load_file,'FootworkCoach/lesson_config.json')
    local config=Config.load(ok and saved)
    local env_ok,env=pcall(api.json.load_file,'FootworkCoach/install_environment.json')
    config.build_label=Config.environment(env_ok and env)or 'unverified'
    local self=setmetatable({api=api,config=config,lesson=Lesson.new(),observer=Observer.new(),controls=Controls.new(),
        queue={},alive=true,modifier=16384,modifier_name='View',message='选择模式与训练内容后开始'},R)
    self.adapter=Adapter.new(api.sdk,config)
    self.pause=Pause.new(api.sdk,self.adapter)
    self.replay=Replay.new(api.sdk,self.adapter,api.thread,self.pause);self.adapter.replay=self.replay
    self.input=Input.new(api.sdk,self.adapter,config,api.thread)
    self.calibration_clock=api.time or os.time
    local calibration_ok,calibration=pcall(api.json.load_file,'FootworkCoach/input_calibration.json')
    local loaded=self.input.load_calibration and self.input:load_calibration(calibration_ok and calibration)
    self.calibration_status=loaded and'loaded'or'no_matching_local_calibration'
    self.calibration_saved_generation=self.input.calibration_generation or 0
    self.calibration_checked_at=self.calibration_clock()
    self.restore=Restore.new(api.sdk,self.adapter,self.pause)
    self.demo=Demo.new{input=self.input,restore=self.restore,pause=self.pause,build_label=config.build_label}
    self.knowledge=Knowledge.new(api.json.load_file);self.knowledge:ensure()
    self.profiles=Profiles.new(api.json.load_file,config);self.profiles:reload()
    self:refresh_adviser()
    self.ui=UI.new(api.imgui)
    return self
end
function R:refresh_adviser()
    self.routes=Routes.new(self.knowledge.pack)
    self.adviser=Adviser.new(self.config,self.knowledge.pack,self.knowledge.pack and self.knowledge.pack.commands)
    if self.adviser.set_profiles then self.adviser:set_profiles(self.profiles)end
    if self.adviser.set_routes then self.adviser:set_routes(self.routes)end
end
function R:enqueue(action)
    if #self.queue<16 then self.queue[#self.queue+1]=action end
end
function R:side(s)
    if not s or not s.players then return end
    if s.context.native_takeover_verified then return s.context.takeover_side end
    if self.lesson.point then return self.lesson.side end
    if self.config.side==1 or self.config.side==2 then return self.config.side end
    local a,b=s.players[1].character==32,s.players[2].character==32
    if a~=b then return a and 1 or 2 end
    if a and b then return 1 end
end
function R:save()
    self:save_calibration(true)
    return pcall(self.api.json.dump_file,'FootworkCoach/lesson_config.json',self.config)
end
function R:save_calibration(force,now)
    local generation=self.input.calibration_generation
    if not U.finite(generation)or generation==self.calibration_saved_generation or not self.input.export_calibration then return false,'unchanged'end
    now=now or self.calibration_clock()
    if not force and now-self.calibration_checked_at<5 then return false,'throttled'end
    self.calibration_checked_at=now
    local ok,value=pcall(self.api.json.dump_file,'FootworkCoach/input_calibration.json',self.input:export_calibration())
    if ok and value==true then
        self.calibration_saved_generation=generation;self.calibration_status='saved';return true
    end
    self.calibration_status='save_failed';return false,'save_failed'
end
function R:close()
    self.lesson.panel=false;self.input.panel=false;self.release_panel=true
end
function R:stop(reason)
    if self.lesson.panel or(self.current_pad and self.current_pad.raw_mask~=0)then self.input.consume=true end
    self.config.enabled=false;self.lesson:stop(reason);self.observer:reset();self.adviser:reset()
    self.demo:cancel('stopped');self.restore:forget_anchor()
    self.input:cancel('stopped');self.resume_wait=nil;self.pause:release_all();self.release_panel=nil
    self.input.prompt=false
    if not reason or reason=='本次训练已停止'then self.lesson.notice=nil end
end
function R:open()
    if not Core.allowed(self.adapter:context())then return end
    if not self.input.ready or not self.input.mapped_ready then self.message='原生输入接口未就绪，请等待后重试';return end
    local ok,why=self.pause:acquire('panel')
    if not ok then self.message=U.explain(why);return end
    self.lesson.panel=true;self.input.panel=true;self.release_panel=nil
    self.ui:focus_action(self.config.enabled and'close'or'start',self)
end
function R:action(action,s)
    if action=='toggle'then if self.lesson.panel then self:close()else self:open()end
    elseif action=='close'then self:close()
    elseif action=='stop'then self:stop('本次训练已停止');self:save()
    elseif action=='start'then
        if not self:side(s)then self.message='当前未识别到英格丽德，请在代入中指定 1P 或 2P';return end
        if not self.input.ready or not self.input.mapped_ready then self.message='原生输入交接不可用，无法开始暂停练习';return end
        local ok,why=self.lesson:configure(self.config.mode,self.config.topics)
        if not ok then self.message=why;return end
        self.config.enabled=true;self:save();self:close()
        self.message=why=='next_episode'and'设置会在本段结束后生效'or'观察中：新机会出现时显示方案'
    elseif action=='takeover'then
        local side=self:side(s)
        if not side then self.message='先指定代入玩家';return end
        self:stop('等待游戏原生接管');local ok,why=self.replay:takeover(side)
        self.message=ok and'在游戏原生窗口选择玩家；接管后重新开始训练'or U.explain(why)
    elseif action=='func'then
        local b=self.native_binding
        if b and b.active and U.single(b.mask)then
            self.config.native_func_confirmation={mask=b.mask,build=self.config.build_label,device=self.config.device}
            -- A nonempty current build must already have been identified. View
            -- remains the fallback when binding provenance is incomplete.
            self.message=self.config.build_label=='unverified'and'版本未核对，继续使用 View'or'Func 仅在本次脚本会话生效'
        end
    elseif action=='export'then
        local report={schema='footwork-coach.lesson-observations.v1',version=M.version,game_runtime_verified=false,
            records=self.lesson.records,demos=self.demo.records,input=self.input.last_handoff,capabilities=self.adapter.capabilities,
            diagnostics=self.adapter.diagnostics,lesson_phase=self.lesson.phase}
        local ok,value=pcall(self.api.json.dump_file,'FootworkCoach/lesson_observations.json',report)
        self.message=ok and value==true and'观察记录已保存'or'导出失败'
    end
end
function R:resume(pad,s)
    local l=self.lesson
    if l.mode=='practice'or l.demo_finished then
        if not self.input:handoff(pad,s,l.side)then
            l.resume_pending=nil;self.message='首个输入交接未就绪，仍保持暂停'
            l.notice={kind='unknown',text=self.message};return
        end
        if self.demo.status=='completed'then self.demo:release_result()end
    else
        self.demo.build_label=self.config.build_label
        local ok,why=self.demo:begin(l.point,s,l.side)
        self.input.consume=true -- acknowledgement must not become a stray attack
        l.resume_pending=nil
        if ok then
            l.phase='demonstrating';self.demo_status=self.demo.notice;return
        end
        self.demo_status=self.demo.notice or U.explain(why)
        -- An unavailable demonstration leaves the visible options in place.
        -- The next fresh input can be the player's own attempt at this point.
        l.demo_finished=true;l.notice={kind='unknown',text=self.demo_status}
        if not self.pause:confirmed()then
            l:cancel(self.demo_status,'observing');self.pause:release('lesson')
        end
        return
    end
    self.pause.resume_replay=true
    if not self.pause:release('lesson')then self.input:cancel('resume_failed');l.resume_pending=nil;return end
    self.resume_wait=true
end
function R:confirm_lesson_pause(mask)
    local l=self.lesson
    if l.phase~='await_pause'or not self.pause:confirmed()then return end
    local point=l.point
    if point and(point.requires_revalidation or point.situation~=nil)then
        local fresh=self.adapter:snapshot();self.snapshot=fresh
        local ok,value=pcall(function()return self.adviser:revalidate(point,fresh)end)
        if not ok or not value or not l:refresh_paused(value,fresh)then
            l:cancel('暂停前局面已变化，继续观察下一次机会','observing')
            self.pause:release('lesson');self.observer:reset();self.adviser:reset();self.input.prompt=false
            return
        end
    end
    l:pause_confirmed(mask)
end
-- Save one small local record at the restored pause. No continuous input
-- history, replay content, names, account data or controller identifiers.
function R:archive_demo(s,side)
    if not Core.allowed(s.context)or s.context.mode~=2 or not s.paused then return end
    local me,other=s.players[side],s.players[3-side]
    local stamp=os.time()
    local path=string.format('FootworkCoach/sessions/demo-%d-%d.json',stamp,s.source_frame or 0)
    local report={schema='footwork-coach.demo.v1',version=M.version,build=s.build_label or self.config.build_label,
        recorded_at=stamp,side=side,own=me.character,style=me.style,facing_right=me.facing_right,
        opponent=other.character,opponent_style=other.style,topic=self.lesson.point and self.lesson.point.topic,
        source_frame=s.source_frame,records=self.demo.records,counter_verified=false}
    local ok,saved=pcall(self.api.json.dump_file,path,report)
    self.demo_archive=ok and saved==true and path or nil
end
function R:collect()
    if not self.alive or not self.config.enabled or not Core.allowed(self.adapter:context())then return end
    local s=self.adapter:snapshot();self.snapshot=s
    local side=self:side(s)
    if not side then return end
    if self.demo:is_active()then
        local status=self.demo:tick(s)
        self.demo_status=self.demo.notice
        if status=='completed'then
            self:archive_demo(s,side)
            local l=self.lesson
            l.phase='prompt';l.resume_pending=nil;l.demo_finished=true;l.key=nil;l.last_frame=nil
            l.episode_key=s.segment_key;l.episode_instance=s.battle_instance
            l.input_mask=self.current_pad and self.current_pad.native_mapped and self.current_pad.native_mapped.mask or 0
            l.notice={kind='info',text='演示已回到起点 · 任意新操作开始自己练习'}
            self.observer:reset()
            -- Seed the restored point before releasing its pause. The first
            -- player's move can be observed on the very first resumed frame.
            local baseline=U.copy(s);baseline.paused=false
            self.observer:sample(baseline,side,l.point)
            self.adviser:reset();self.input.prompt=true
        elseif not self.demo:is_active()then
            self.lesson:cancel(self.demo.notice,'observing');self.pause:release('lesson')
            self.observer:reset();self.adviser:reset()
        end
        return
    end
    if self.demo.status=='completed'then return end
    local evidence=self.observer:sample(s,side,self.lesson.point)
    if self.lesson.point and evidence.boundary_reason and not self.lesson.missed then
        self.lesson.notice={kind='unknown',text=evidence.boundary_reason}
    end
    local oldphase=self.lesson.phase
    self.lesson:observe(s,evidence)
    if self.lesson.phase~=oldphase and self.lesson.phase=='observing'then self.pause:release('lesson')end
    local point=self.adviser:update(s,side,self.lesson.topics,self.lesson.phase=='observing')
    if point and self.lesson:offer(point,s)then self.pending_pause=true end
end
function R:tick()
    if not self.alive then return end
    -- Native restart can still own a private snapshot after stop/cancel. This
    -- performs identity-checked cleanup even when training or the mode is off.
    self.restore:poll_cleanup()
    if not Core.allowed(self.adapter:context())then
        self:stop();self.lesson:cancel(nil,'blocked');self.snapshot=nil;self.controls:reset();self.queue={};return
    end
    self:save_calibration(false)
    local pad=self.input:read()
    self.current_pad=pad
    if not pad then
        self:stop('手柄断开，训练已停止');self.controls:reset();self.queue={};return
    end
    if not self.input.ready then self.input:install()end
    if(not self.input.ready or not self.input.mapped_ready)and self.config.enabled then self:stop('输入接口失效，训练已停止');return end
    if not self.binding_checked or os.time()-self.binding_checked>=5 then
        self.binding_checked=os.time();self.native_binding=self.input.reader:func_binding()
    end
    self.modifier,self.modifier_name=Controls.resolve(self.native_binding,self.config.native_func_confirmation,self.config.build_label,self.config.device)
    self.input.modifier=self.modifier
    if pad.raw_mask==0 and (not pad.native_mapped or pad.native_mapped.mask==0)then self.input.consume=false end
    local chord=U.has(pad.mask,self.modifier)and pad.mask%16~=0
    if chord then self.input.consume=true end
    local management=U.has(pad.mask,self.modifier)or U.has(pad.mask,32768)
        or U.has(pad.mask,4096)or U.has(pad.mask,8192)or self.input.consume==true or self.lesson.panel
    local battle_mask=pad.native_mapped and pad.native_mapped.mask or U.without(pad.mask%4096,self.modifier)
    local cmds=self.controls:update(pad.mask,pad.device,self.modifier,self.lesson.panel,true)
    for _,command in ipairs(cmds)do
        if command=='toggle'or command=='stop'then self:enqueue(command)
        elseif self.lesson.panel then self.ui:command(command,self)end
    end
    local s=(self.adapter.input_snapshot and self.adapter:input_snapshot()or self.adapter:snapshot());self.snapshot=s
    if self.input.bind_side then self.input:bind_side(self:side(s))end
    local queue=self.queue;self.queue={}
    for _,action in ipairs(queue)do
        if not Core.allowed(self.adapter:context())then self:stop();return end
        self:action(action,s)
    end
    if self.release_panel and pad.raw_mask==0 then self.pause:release('panel');self.release_panel=nil end
    self.input.panel=self.lesson.panel
    if self.pause.held then self.pause:poll()end
    if self.pending_pause then
        self.pending_pause=nil
        if self.lesson.phase=='needs_takeover'then
            self.message='录像观看只能看知识点；打开面板进入原生接管后练习'
        elseif self.lesson.phase=='await_pause'then
            local ok,why=self.pause:acquire('lesson')
            if not ok then self.lesson:cancel(U.explain(why),'observing')end
        end
    end
    self:confirm_lesson_pause(battle_mask)
    self.input.prompt=self.lesson.phase=='prompt'and not self.demo:is_active()
    local can_resume=self.pause:confirmed()and not self.lesson.panel and not self.release_panel and not self.input.management_draining
        and not self.demo:is_active()
        and(self.lesson.mode=='coach'or s.context.mode~=24 or s.context.native_takeover_verified==true)
    if self.lesson:physical(battle_mask,management,can_resume)then self:resume(pad,s)end
    if self.resume_wait then
        local now=self.adapter:snapshot()
        if now.players and not now.paused then self.lesson:resumed();self.input.prompt=false;self.resume_wait=nil end
    end
    if self.demo:is_active()and not self.input.consume and (pad.raw_mask~=0 or battle_mask~=0)and not management then
        self.demo:cancel('human_override');self.demo_status=self.demo.notice
        self.lesson:cancel(self.demo_status,'observing');self.pause:release('lesson')
        self.observer:reset();self.adviser:reset()
    end
    if self.replay.status=='waiting_native_takeover'then self.replay:tick()end
    -- The native end-of-simulation hook owns ordinary collection. Paused
    -- native restore/UI transitions still need the render/game-thread tick.
    if not self.native_collect or s.paused or self.demo:is_active()then self:collect()end
    -- Swap references only between episodes; never mutate the active prompt.
    if not self.lesson.point and self.knowledge:poll()then
        self:refresh_adviser()
    end
    if not self.lesson.point and(not self.profiles_checked or os.time()-self.profiles_checked>=5)then
        self.profiles_checked=os.time();self.profiles:reload()
    end
end
function R:shutdown()
    if not self.alive then return end
    self:save_calibration(true)
    if self.match then self.match:stop()end
    self.alive=false
    if self.restore.cancel_pending_reset then self.restore:cancel_pending_reset()end
    self.demo:cancel('shutdown');self.restore:forget_anchor()
    self.input:shutdown();self.replay:shutdown();self.pause:release_all();self.queue={}
end
function R:guard(fn)
    local ok,why=pcall(fn)
    if not ok then
        if self.match then self.match:stop()end
        self.message='训练已停止：'..tostring(why);self:stop(self.message)
        if self.api.log and self.api.log.error then self.api.log.error(self.message)end
    end
end
function M.start(api)
    local self=M.new(api);self.replay:install()
    require('FootworkCoach/match_runtime').attach(self)
    -- SDK mutations run on the established game-thread entry, not ImGui draw.
    if not api.re.on_pre_application_entry then self.message='游戏线程入口不可用；训练保持关闭';return self end
    api.re.on_pre_application_entry('LateUpdateBehavior',function()self:guard(function()self:tick();self.match:tick()end)end)
    pcall(function()
        local td=api.sdk.find_type_definition('app.BattleFlow')
        local method=td and(td:get_method('UpdateFrameEnd()')or td:get_method('UpdateFrameEnd'))
        if method then
            api.sdk.hook(method,function()self:guard(function()self:collect()end)end,function(rv)return rv end)
            self.native_collect=true
        end
    end)
    api.re.on_frame(function()
        if self.alive and Core.allowed(self.adapter:context())then self:guard(function()self.ui:draw(self)end)
        elseif self.alive then self:guard(function()self.match:draw()end)end
    end)
    api.re.on_draw_ui(function()
        if self.alive and Core.allowed(self.adapter:context())then
            if api.imgui.button('打开 SF6 训练教练')then self:enqueue('toggle')end
            api.imgui.text(self.message)
        end
    end)
    api.re.on_config_save(function()self:save()end)
    api.re.on_script_reset(function()self:shutdown()end)
    return self
end
return M
