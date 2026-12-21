package.path = './reframework/autorun/?.lua;' .. package.path
local Core = require('FootworkCoach/core')
local Config = require('FootworkCoach/config')
local Options = require('FootworkCoach/options')
local passed = 0
local function test(name, fn)
    local ok, err = pcall(fn)
    if not ok then error(name .. ': ' .. tostring(err)) end
    passed = passed + 1; print('ok ' .. passed .. ' - ' .. name)
end
local function eq(a, b) assert(a == b, tostring(a) .. ' ~= ' .. tostring(b)) end
local function cfg(module)
    local c = Config.defaults(); c.build_label = 'test-build'; c.module = module or 'spacing'
    c.ranges.fixture = {verified = true, own = 2, opponent = 2, own_action_id = 2, opponent_action_id = 2, band = 0.45}
    for ch = 1, 2 do
        for id, kind in pairs({[0]='idle', [1]='walk', [2]='poke', [3]='jump', [4]='anti_air', [5]='di',
            [6]='dash', [7]='check', [8]='confirm_starter', [9]='unsafe_ender', [10]='hit_ender'}) do
            c.moves['test-build:' .. ch .. ':classic:' .. id] = {verified=true, build_label='test-build',
                style='classic', kind=kind, ground_normal=id==2, stationary=id==2, name=kind,
                active_end=3, uncancelable=id==2}
        end
    end
    return c
end
local function player(ch, x)
    return {character=ch, style='classic', x=x, y=0, action_id=0, action_frame=0, action_total=8,
        hp=10000, drive=6000, hitstun=0, blockstun=0, hitstop=0}
end
local function snap(frame)
    return {context={mode=2, network_checked=true, network_battle=false, training_verified=true},
        paused=false, frame=frame, source_frame=1000+frame, round=1, segment_key='fixture',
        matchup_key='fixture', players={player(1,0), player(2,3)}}
end
local function count(e, code) return e.stats[code] or 0 end

test('only positively verified training and replay modes are accepted', function()
    for mode=0,30 do
        eq(Core.allowed({mode=mode, network_checked=true, network_battle=false, training_verified=true, replay_verified=true}), mode==2 or mode==24)
    end
end)
test('missing, unknown and network contexts never enable', function()
    for _, c in ipairs({{}, {mode=2,training_verified=true}, {mode=24,network_checked=true},
        {mode=2,network_checked=true,network_battle=true,training_verified=true},
        {mode=2,network_checked=true,network_battle=false}}) do eq(Core.allowed(c),false) end
    eq(Core.allowed(nil),false)
end)
test('disabled modes clear pending response and cue', function()
    local e=Core.new(cfg('di')); e:update(snap(1)); local s=snap(2);s.players[2].action_id=5;e:update(s)
    assert(e.trial);s.context.mode=14;e:update(s);eq(e.trial,nil);eq(e.cue,nil)
end)
test('unmapped or wrong-version moves never become inferred attacks', function()
    local c=cfg('di');c.build_label='different';local e=Core.new(c)
    e:update(snap(1));local s=snap(2);s.players[2].action_id=5;e:update(s);eq(e.trial,nil)
end)
test('wrong control style does not reuse a mapping', function()
    local e=Core.new(cfg('di'));e:update(snap(1));local s=snap(2);s.players[2].style='modern';s.players[2].action_id=5;e:update(s);eq(e.trial,nil)
end)
test('zero hitstun during an attack is not treated as free to react', function()
    local e=Core.new(cfg('di'));local s=snap(1);s.players[1].action_id=2;e:update(s)
    s=Core.copy(s);s.frame=2;s.players[1].action_frame=4;s.players[2].action_id=5;e:update(s);eq(e.trial,nil)
end)
test('unknown idle mapping does not prove ability to act', function()
    local c=cfg('di');c.moves['test-build:1:classic:0']=nil;local e=Core.new(c);e:update(snap(1))
    local s=snap(2);s.players[2].action_id=5;e:update(s);eq(e.trial,nil)
end)
test('duplicate render frames do not count multiple reactions', function()
    local e=Core.new(cfg('di'));e:update(snap(1));local s=snap(2);s.players[2].action_id=5;e:update(s)
    for _=1,20 do e:update(s) end
    eq(count(e,'di_cue'),1);eq(e.trial.start,2)
end)
test('frame gaps reset pending trials', function()
    local e=Core.new(cfg('di'));e:update(snap(1));local s=snap(2);s.players[2].action_id=5;e:update(s)
    e:update(snap(7));eq(e.trial,nil)
end)
test('pausing and side changes reset pending trials', function()
    local c=cfg('di');local e=Core.new(c);e:update(snap(1));local s=snap(2);s.players[2].action_id=5;e:update(s)
    s.paused=true;e:update(s);eq(e.trial,nil)
    s.paused=false;s.frame=3;e:update(s);c.side=2;s.frame=4;e:update(s);eq(e.trial,nil)
end)
test('late or unknown pause state is not live analysis', function()
    local e=Core.new(cfg());local s=snap(1);s.paused=nil;eq(e:update(s).active,false)
end)
test('walking outside calibrated reach emits a drill cue', function()
    local e=Core.new(cfg());e:update(snap(1));local s=snap(2);s.players[1].action_id=1;s.players[1].x=-0.1;e:update(s)
    eq(count(e,'retreat_stop'),1);eq(e.events[1].source_frame,1002)
end)
test('attack movement and pushback do not count as walking', function()
    local e=Core.new(cfg());local a=snap(1);a.players[1].blockstun=1;e:update(a)
    local s=snap(2);s.players[1].action_id=1;s.players[1].x=-0.2;e:update(s);eq(count(e,'retreat_stop'),0)
end)
test('unverified distances never produce distance advice', function()
    local c=cfg();c.ranges.fixture.verified=false;local e=Core.new(c);e:update(snap(1))
    local s=snap(2);s.players[1].action_id=1;s.players[1].x=-1;e:update(s);eq(count(e,'retreat_stop'),0)
end)
test('1P and 2P are symmetric across screen sides', function()
    local c=cfg();c.side=2;local e=Core.new(c);local s=snap(1);s.players[2].x=-3;e:update(s)
    s=Core.copy(s);s.frame=2;s.players[2].x=-3.1;s.players[2].action_id=1;e:update(s);eq(count(e,'retreat_stop'),1)
end)
local function normal_sequence(e, outcome, early)
    local s=snap(1);e:update(s)
    for f=2,10 do
        s=Core.copy(s);s.frame=f;s.source_frame=1000+f
        if f==2 then s.players[2].action_id=2;s.players[2].action_frame=0
        elseif f<10 then s.players[2].action_frame=f-2
        else s.players[2].action_id=0;s.players[2].action_frame=0 end
        if f==4 and outcome=='block' then s.players[1].blockstun=2 end
        if f==4 and outcome=='hit' then s.players[1].hp=9500;s.players[1].hitstun=2 end
        if f==4 and outcome=='interrupted' then s.players[2].hitstun=2 end
        if f==6 then s.players[1].hitstun=0;s.players[1].blockstun=0;s.players[2].hitstun=0 end
        if early and f==5 then s.players[2].action_id=0;s.players[2].action_frame=0;e:update(s);return end
        e:update(s)
    end
end
test('a complete observed normal with no contact can be called a whiff', function()
    local e=Core.new(cfg());normal_sequence(e);eq(count(e,'opponent_whiff'),1)
end)
test('blocked normals are not whiffs', function()
    local e=Core.new(cfg());normal_sequence(e,'block');eq(count(e,'opponent_whiff'),0)
end)
test('normals that hit are not whiffs', function()
    local e=Core.new(cfg());normal_sequence(e,'hit');eq(count(e,'opponent_whiff'),0)
end)
test('interrupted normals are not whiffs', function()
    local e=Core.new(cfg());normal_sequence(e,'interrupted');eq(count(e,'opponent_whiff'),0)
end)
test('early cancellation is not mistaken for a whiff', function()
    local e=Core.new(cfg());normal_sequence(e,nil,true);eq(count(e,'opponent_whiff'),0)
end)
test('DI response is measured as action start interval without claiming success', function()
    local c=cfg('di');c.response_window=4;local e=Core.new(c);e:update(snap(1))
    local s=snap(2);s.players[2].action_id=5;e:update(s)
    s=Core.copy(s);s.frame=3;s.players[1].action_id=5;e:update(s)
    for f=4,6 do s=Core.copy(s);s.frame=f;e:update(s) end
    eq(count(e,'di_response'),1)
    local last=e.events[#e.events];eq(last.details.action_interval_frames,1);eq(last.details.outcome,'unknown');eq(last.score,'response_observed')
end)
test('anti-air cue requires mapped jump and free player', function()
    local e=Core.new(cfg('anti_air'));e:update(snap(1));local s=snap(2);s.players[2].y=0.2;s.players[2].action_id=3;e:update(s);assert(e.trial)
    local f=Core.new(cfg('anti_air'));f:update(snap(1));s.players[1].blockstun=4;f:update(s);eq(f.trial,nil)
end)
test('confirm route remembers initial block when later contacts occur', function()
    local e=Core.new(cfg('confirm'));e:update(snap(1));local s=snap(2);s.players[1].action_id=8;e:update(s)
    s=Core.copy(s);s.frame=3;s.players[2].blockstun=5;e:update(s)
    s=Core.copy(s);s.frame=4;s.players[1].action_id=9;s.players[2].hp=9000;e:update(s)
    eq(count(e,'blocked_unsafe_ender'),1);eq(count(e,'hit_confirm_route'),0)
end)
test('resource warning uses calibrated raw maximum', function()
    local c=cfg('resource');c.drive_max['test-build:1']=6000;local e=Core.new(c);e:update(snap(1))
    local s=snap(2);s.players[1].drive=1400;e:update(s);eq(count(e,'drive_low'),1)
end)
test('switching modules cannot reuse pending reaction', function()
    local c=cfg('di');local e=Core.new(c);e:update(snap(1));local s=snap(2);s.players[2].action_id=5;e:update(s)
    c.module='spacing';s.frame=3;e:update(s);eq(e.trial,nil)
end)
test('cancelable recovery never emits guaranteed punish advice', function()
    local c=cfg('whiff_punish');c.response_move={verified=true,startup=2,character=1,style='classic',build_label='test-build',action_id=2}
    c.moves['test-build:2:classic:2'].uncancelable=false
    local e=Core.new(c);normal_sequence(e);eq(count(e,'recovery_window'),0)
end)
test('calibrated recovery creates only a conditional window', function()
    local c=cfg('whiff_punish');c.response_move={verified=true,startup=2,character=1,style='classic',build_label='test-build',action_id=2}
    c.ranges.fixture.own=4;local e=Core.new(c);normal_sequence(e);eq(count(e,'recovery_window'),1)
    for _,v in ipairs(e.events) do if v.code=='recovery_window' then eq(v.details.guarantee,false) end end
end)
test('wrong-character response cannot be reused for a punish window', function()
    local c=cfg('whiff_punish');c.response_move={verified=true,startup=2,character=2,style='classic',build_label='test-build',action_id=2}
    c.ranges.fixture.own=4;local e=Core.new(c);normal_sequence(e);eq(count(e,'recovery_window'),0)
end)
test('being stuck in an attack prevents a new recovery-window cue', function()
    local c=cfg('whiff_punish');c.response_move={verified=true,startup=2,character=1,style='classic',build_label='test-build',action_id=2}
    c.ranges.fixture.own=4;local e=Core.new(c);local s=snap(1);s.players[1].action_id=2;e:update(s)
    for f=2,8 do
        s=Core.copy(s);s.frame=f;s.players[1].action_frame=f;s.players[2].action_id=2;s.players[2].action_frame=f-2;e:update(s)
    end
    eq(count(e,'recovery_window'),0)
end)
test('unknown demo modules have no invented candidates', function() eq(#Options.list('unknown'),0) end)
test('all implemented modules have bounded schematic animations', function()
    for _, key in ipairs({'spacing','whiff_punish','punish','anti_air','di','check','confirm','resource','corner'}) do
        assert(#Options.list(key)>0)
        for _, option in ipairs(Options.list(key)) do
            for _, t in ipairs({0,0.1,1,50}) do local x,label=Options.pose(option,t);assert(math.abs(x)<2 and type(label)=='string') end
        end
    end
end)
test('configuration never auto-enables after loading', function() local c=Config.defaults();c.enabled=true;eq(Config.load(c).enabled,false) end)
print('core: ' .. passed .. ' passed')
