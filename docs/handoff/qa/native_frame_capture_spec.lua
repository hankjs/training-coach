-- Run from the training-coach repository root: luajit docs/handoff/qa/native_frame_capture_spec.lua
package.path='reframework/autorun/?.lua;'..package.path
local module=dofile('docs/handoff/qa/native_frame_capture.lua')
local pre,post
local sdk_mock={
    find_type_definition=function(name)
        assert(name=='app.BattleFlow')
        return {get_method=function(_, method)
            assert(method=='UpdateFrameEnd()')
            return true
        end}
    end,
    hook=function(method,a,b)
        assert(method)
        pre=a
        post=b
    end
}
local capture=module.new(sdk_mock)
local function sample(raw,frame,paused)
    return {
        context={mode=2,training_verified=true,network_battle=false,network_checked=true},
        build_label='steam-build:26450656',paused=paused,battle_instance=1,segment_key='a',
        source_frame=raw,frame=frame,players={
            {character=32,style='modern',input_absolute=0},
            {character=10,style='classic',input_absolute=0}
        }
    }
end
local baseline=sample(100,10,true)
local current=baseline
local runtime={
    config={enabled=false},lesson={panel=false},
    adapter={snapshot=function()return current end}
}
pre()
capture:begin(runtime,baseline,3,2,function(s)s.flags=true end)
pre()
current=sample(100,10,false)
pre()
current=sample(101,11,false)
pre()
pre()
current=sample(102,12,false)
pre()
local status,err,diag=capture:status()
assert(status=='complete' and not err and diag.calls==5 and diag.duplicates==2)
assert(diag.samples==3 and diag.source==102)
local frames=capture:take()
assert(frames[1]==baseline and frames[2].flags and frames[3].flags)
assert(capture:status()=='idle' and post('unchanged')=='unchanged')

local function reject(candidate,side,expected)
    capture:begin(runtime,baseline,3,side)
    current=candidate
    pre()
    local status,err=capture:status()
    assert(status=='error' and err:find(expected,1,true),err)
    assert(not pcall(capture.take,capture))
    capture:cancel()
end
reject(sample(104,11,false),2,'native source delta 4')
local foreign_input=sample(101,11,false)
foreign_input.players[1].input_absolute=4
reject(foreign_input,1,'unexpected input')
local network=sample(101,11,false)
network.context.network_battle=true
reject(network,2,'local battle changed')
reject(sample(101,12,false),2,'native timeline changed')
local changed_actor=sample(101,11,false)
changed_actor.players[1].character=10
reject(changed_actor,2,'player changed')
local recording=sample(100,10,false)
recording.recording_playing=true
reject(recording,2,'native context changed')
local paused=sample(100,10,true)
paused.segment_key='b'
reject(paused,2,'native context changed')
print('native frame helper: 8 cases passed')
