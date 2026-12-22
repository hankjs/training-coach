package.path='./reframework/autorun/?.lua;'..package.path
local Policy = require('FootworkCoach/match_policy')
local Probe = dofile('tools/match_motion_diagnose.lua')
local function frame(t, facing)
    local dir = facing and 1 or -1
    local me = {character=32,style='modern',x=dir*.047*t,y=0,facing_right=facing,
        action_id=t>=-1 and 9 or 1,action_frame=t>=-1 and 1+t or 8,state_name=t>=-1 and 'WALK' or 'FOOTWORK',
        hitstun=0,blockstun=0,hitstop=0,hp=10000,drive=60000,super=30000,input_relative=t>=-1 and 4 or 0}
    local other = {character=10,style='classic',x=dir*1.98960068,y=0,facing_right=not facing,
        action_id=5,action_frame=4+t,state_name=t<0 and 'SITD' or 'SIT',
        hitstun=0,blockstun=0,hitstop=0,hp=10000,drive=60000,super=30000,input_relative=10}
    return {frame=10+t,source_frame=100+t,build_label='steam-build:26450656',round=1,battle_instance=10,
        segment_key='match:1',context={mode=3,cpu_level=7,network_battle=false},objects={known=true,count=0},
        players={me,other}}
end
local function equal_decisions(a,b)
    for _,k in ipairs({'relative_mask','command','reason','topic','motion_id','profile_id'}) do
        assert(a[k]==b[k],k..' changed by probe')
    end
end
local function run(change, facing, hint, skip_history)
    local probed, pristine = Policy.new(), Policy.new()
    local records = {}
    Probe.attach(probed,function(s,row)records[#records+1]=row end)
    if not skip_history then
        for t=-2,-1 do
            equal_decisions(probed:decide(frame(t,facing),1,nil,nil,hint),pristine:decide(frame(t,facing),1,nil,nil,hint))
        end
    end
    local s = frame(0,facing)
    if change then change(s,probed,pristine) end
    local row = probed:decide(s,1)
    equal_decisions(row,pristine:decide(s,1))
    assert(probed:decide(s,1)==row and #records==1,'Duplicate frame produced another trace')
    return records[1], row
end
for _,facing in ipairs({true,false})do
    local trace,row = run(nil,facing)
    assert(trace.reached and trace.entered and trace.motion_id=='ken-walk-heavy' and row.motion_id=='ken-walk-heavy')
    for _,group in ipairs({'gate','movement','own','opponent'})do
        for name,passed in pairs(trace[group])do assert(passed,group..'.'..name)end
    end
end
print('ok - both calibrated facings preserve the production response and trace exact passes')

local trace=run(function(s)s.players[2].x=s.players[2].x+.001 end,true)
assert(trace.reached and trace.entered and not trace.movement.discrete_distance and not trace.opponent.displacement)
assert(trace.motion_id==nil and trace.decision.motion_id==nil)
print('ok - entered movement with independently failing distance and displacement')

trace=run(function(s)s.players[2].action_frame=6 end,true)
assert(trace.reached and trace.entered and trace.movement.walking and not trace.movement.crouched)
assert(not trace.opponent.action_age and trace.opponent.prior_age and trace.movement.discrete_distance)
print('ok - wrong crouch phase distinguished from the outer gate')

trace=run(nil,true,true)
assert(trace.reached and not trace.entered and not trace.gate.queued_input and trace.motion_id=='ken-walk-heavy')
assert(trace.decision.motion_id==nil)
print('ok - hint history cannot satisfy the in-flight direction gate')

trace=run(function(s,p,q)p.retreat_until=12;q.retreat_until=12 end,true)
assert(not trace.reached and not trace.entered and trace.gate.queued_input and trace.motion_id=='ken-walk-heavy')
assert(trace.early_branch=='retreat' and trace.decision.relative_mask==8 and trace.decision.motion_id==nil)
print('ok - production retreat priority is traced before movement gate')

trace=run(function(s,p,q)
    p.pending={frame=s.frame-1,right=true,style='modern'}
    q.pending={frame=s.frame-1,right=true,style='modern'}
end,true)
assert(not trace.reached and not trace.entered and trace.early_branch=='pending_attack')
assert(trace.motion_id=='ken-walk-heavy' and trace.decision.motion_id==nil)
print('ok - awaiting attack readback returns before the motion gate')

trace=run(function(s)s.players[1].previous_x=-.047 end,true)
assert(trace.reached and trace.entered and not trace.movement.native_previous_complete and trace.movement.walking)
assert(trace.decision.motion_id==nil)
print('ok - partial native history is independently rejected')

trace=run(nil,true,false,true)
assert(trace.reached and not trace.entered and not trace.gate.queued_input and not trace.own.history and not trace.opponent.history)
assert(trace.decision.motion_id==nil)
print('ok - missing history never fabricated')
