-- QA-only readback. Install this file temporarily as FootworkCoach/qa_native_frames.lua.
-- The production runtime also uses app.BattleFlow.UpdateFrameEnd() pre-hook.
-- Capture at that boundary only. Drain the result, save JSON and perform any
-- snapshot load/pause/input cleanup in LateUpdateBehavior.
local Core=require('FootworkCoach/core')
local Executor=require('FootworkCoach/executor')
local M={}
local Capture={}
Capture.__index=Capture

function M.new(sdk_api)
    local td=assert(sdk_api.find_type_definition('app.BattleFlow'),'BattleFlow unavailable')
    local method=assert(td:get_method('UpdateFrameEnd()') or td:get_method('UpdateFrameEnd'),'frame-end unavailable')
    local self=setmetatable({},Capture)
    sdk_api.hook(method,function()
        local run=self.run
        if not run or run.status~='running' then return end
        run.calls=run.calls+1
        local ok,error_message=pcall(self.sample,self,run)
        if not ok then
            run.error=tostring(error_message)
            run.status='error'
        end
    end,function(retval)return retval end)
    return self
end

function Capture:begin(runtime,baseline,count,passive,decorate,expected_build,expected_masks)
    assert(not self.run,'capture already active')
    assert(runtime and not runtime.config.enabled and not runtime.lesson.panel,'coach must be disabled')
    assert(baseline.context.mode==2 and Core.allowed(baseline.context)
        and type(expected_build)=='string' and expected_build:match('^steam%-build:[1-9]%d*$')
        and baseline.build_label==expected_build and baseline.paused
        and baseline.battle_instance and baseline.segment_key and baseline.players,'invalid local anchor')
    assert(type(count)=='number' and count%1==0 and count>1 and count<=1804,'invalid sample count')
    assert(passive==1 or passive==2,'invalid passive side')
    assert(type(expected_masks)=='table' and #expected_masks==count and expected_masks[1]==0,'invalid input evidence')
    self.run={
        runtime=runtime,baseline=baseline,frames={baseline},count=count,
        passive=passive,decorate=decorate,expected_masks=expected_masks,calls=0,duplicates=0,status='running'
    }
end

function Capture:sample(run)
    local runtime=run.runtime
    assert(not runtime.config.enabled and not runtime.lesson.panel,'coach enabled')
    local s=runtime.adapter:snapshot()
    local baseline=run.baseline
    assert(s.context and s.context.mode==2 and Core.allowed(s.context)
        and s.players and s.battle_instance==baseline.battle_instance
        and s.build_label==baseline.build_label,'local battle changed')
    for side=1,2 do
        assert(s.players[side].character==baseline.players[side].character
            and s.players[side].style==baseline.players[side].style,'player changed')
    end
    assert(s.segment_key==baseline.segment_key and not s.recording_playing,'native context changed')
    if s.paused then return end
    local previous=run.frames[#run.frames]
    if s.source_frame==previous.source_frame then
        run.duplicates=run.duplicates+1
        return
    end
    assert(s.source_frame==previous.source_frame+1,
        'native source delta '..tostring(s.source_frame-previous.source_frame)..' idx '..#run.frames)
    assert(s.frame==previous.frame+1,'native timeline changed')
    local active=s.players[3-run.passive]
    local passive=s.players[run.passive]
    local expected=run.expected_masks[#run.frames+1]
    assert(passive.input_absolute==0 and passive.input_relative==0,'unexpected passive input')
    local absolute=Executor.masks({relative_mask=expected},previous.players[3-run.passive].facing_right)
    assert(absolute~=nil and active.input_absolute==absolute and active.input_relative==expected,'unexpected active input')
    if run.decorate then run.decorate(s) end
    run.frames[#run.frames+1]=s
    if #run.frames==run.count then run.status='complete' end
end

-- Query and release only on the original game-thread QA state machine.
function Capture:status()
    local run=self.run
    if not run then return 'idle' end
    return run.status,run.error,{
        hook='app.BattleFlow.UpdateFrameEnd():pre',
        calls=run.calls,duplicates=run.duplicates,samples=#run.frames,
        source=run.frames[#run.frames].source_frame
    }
end

function Capture:take()
    assert(self.run and self.run.status=='complete','capture incomplete')
    local frames=self.run.frames
    self.run=nil
    return frames
end

function Capture:cancel()
    self.run=nil
end

return M
