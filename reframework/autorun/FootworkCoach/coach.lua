-- Unified deterministic coach: nine topics, bookmarks, native preparation,
-- game input execution, human attempts and observable results. No model/service.
local Core=require("FootworkCoach/core")
local U=require("FootworkCoach/util")
local Session=require("FootworkCoach/session")
local Executor=require("FootworkCoach/executor")
local Options=require("FootworkCoach/options")
local Geometry=require("FootworkCoach/geometry")
local Recorder=require("FootworkCoach/recorder")
local Universal=require("FootworkCoach/universal")
local M={topics={"spacing","whiff_punish","punish","anti_air","di","check","confirm","resource","corner"}}
local C={};C.__index=C
function M.new(config)
    local self=setmetatable({config=config,session=Session.new(),executor=Executor.new(),recorder=Recorder.new(),engines={},events={},ids={},serial=0},C)
    self.universal=Universal.new(config)
    for _,key in ipairs(M.topics) do
        local view=setmetatable({module=key},{__index=config})
        self.engines[key]=Core.new(view)
    end
    return self
end
function C:clear(reason)
    for _,engine in pairs(self.engines) do engine:clear_pending(reason) end
    self.universal:clear(reason)
    self.executor:cancel(reason);self.recorder:cancel(reason);self.session:stop(reason);self.cue=nil;self.last=nil
end
function C:update(s)
    if not self.config.enabled or not Core.allowed(s and s.context) or not s.players then self:clear("disabled_or_unreadable");return end
    self.session:tick(s);self.session:sample(s)
    self.recorder:update(s)
    if self.session.state=="result" and self.recorder.anchor then self.recorder.anchor=nil;self.recorder.status="captured" end
    local own,other=s.players[self.config.side],s.players[3-self.config.side]
    self.geometry={own=Geometry.compare(own.boxes,other.boxes),opponent=Geometry.compare(other.boxes,own.boxes)}
    if self.last and self.last.segment_key~=s.segment_key then self.executor:cancel("segment_changed");self.cue=nil end
    if self.cue and s.frame-self.cue.frame>75 then self.cue=nil end
    self.last=s
    local observing=self.session.state=="observe"or self.session.state=="ready"or self.session.state=="result"
    if self.session.state=="restoring"or self.session.state=="restore_required"then self.universal:clear("restoring")
    elseif observing and s.context.mode==2 and self.config.recording_only and not s.recording_playing then self.universal:clear("recording_not_playing")
    else self.universal:update(s)end
    if self.session.state=="running" or self.session.state=="waiting_resume" or self.session.state=="restoring"or self.session.state=="restore_required" then return end
    if s.context.mode==2 and self.config.recording_only and not s.recording_playing then
        self.universal:clear("recording_not_playing")
        for _,engine in pairs(self.engines) do engine:clear_pending("recording_not_playing") end;return
    end
    -- Geometry stays in the current observation and selected bookmarks, not
    -- nine separate per-topic history copies every simulation frame.
    local rules={};for k,v in pairs(s) do rules[k]=v end;rules.players={}
    for i,p in ipairs(s.players) do rules.players[i]={};for k,v in pairs(p) do if k~="boxes" then rules.players[i][k]=v end end end
    for _,key in ipairs(M.topics) do
        if self.config.module=="all" or self.config.module==key then
            local engine=self.engines[key];engine:update(rules)
            for _,event in ipairs(engine.events) do
                if event.id>(self.ids[key] or 0) then
                    self.ids[key]=event.id;self.serial=self.serial+1
                    local e=U.copy(event);e.coach_id=self.serial;self.events[#self.events+1]=e
                    if #self.events>500 then table.remove(self.events,1) end
                    if not self.cue or (e.priority or 0)>=(self.cue.priority or 0) or s.frame-self.cue.frame>75 then self.cue=e end
                    local marker=table.concat({s.segment_key,tostring(s.source_frame),e.code,tostring(self.config.side)},":")
                    if self.config.auto_bookmark and (e.priority or 0)>=2 and marker~=self.last_bookmark then
                        self.session.side=self.config.side;self.session:bookmark(s,e);self.last_bookmark=marker
                    end
                end
            end
        end
    end
end
function C:bookmark(s)
    self.session.side=self.config.side
    return self.session:bookmark(s,self.cue)
end
function C:prepare(kind,s)
    self.executor:cancel("new_preparation")
    self.recorder:cancel("new_preparation")
    return self.session:prepare(kind,s,self.config.side)
end
function C:plan(topic,index,builtin_only)
    local player=self.last and self.last.players and self.last.players[self.config.side]
    if not builtin_only and player and self.config.build_label~="unverified" then
        local key=Recorder.key(self.config.build_label,player,topic,index)
        local recorded=(self.config.demo_plans or {})[key]
        if recorded and recorded.build==self.config.build_label and Executor.validate(recorded) then return U.copy(recorded) end
    end
    local option=Options.list(topic)[index]
    -- Only basic footwork has an executable built-in plan. Attack commands
    -- require a locally recorded/validated plan; source strings are not macros.
    if topic~="spacing" or not option then return nil end
    local directions={[1]={"back",12,"neutral",30},[2]={"forward",15,"neutral",30},[4]={"neutral",45,"neutral",1}}
    local d=directions[index];if not d then return nil end
    return {name=option.name,steps={{dir=d[1],frames=d[2],buttons=0},{dir=d[3],frames=d[4],buttons=0}}}
end
function C:save_recording(topic,index)
    local p=self.last and self.last.players and self.last.players[self.config.side]
    if not p then return false end
    local plan=self.recorder:finish()
    if not plan or not Executor.validate(plan) then return false end
    self.config.demo_plans=self.config.demo_plans or {}
    self.config.demo_plans[Recorder.key(self.config.build_label,p,topic,index)]=plan
    return true
end
function C:export()
    return {schema="footwork-coach.session.v2",runtime_version="0.3.0",side=self.config.side,
        build=self.config.build_label,events=U.copy(self.events),points=U.copy(self.session.points),
        attempts=U.copy(self.session.attempts),universal=self.universal:export(),local_only=true,model_required=false,
        notes={"Input/action intervals are not pure human reaction time.","Observed anchors do not prove complete native rollback restoration.",
            "Reference commands are not validated matchup counters."}}
end
return M
