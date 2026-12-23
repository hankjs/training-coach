package.path='./reframework/autorun/?.lua;'..package.path
local Policy=require('FootworkCoach/match_policy')
local passed=0
local function test(name,f)
    local ok,err=pcall(f);assert(ok,name..': '..tostring(err));passed=passed+1;print('ok '..passed..' - '..name)
end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function snap(frame,d,style,side)
    local me={character=32,style=style or 'modern',x=0,y=0,facing_right=true,
        action_id=1,action_frame=1,action_total=30,state_name='STAND',hitstun=0,blockstun=0,hitstop=0,
        hp=10000,drive=60000,super=30000}
    local other={character=10,style='classic',x=d or 1.5,y=0,facing_right=false,
        action_id=1,action_frame=1,action_total=30,state_name='STAND',hitstun=0,blockstun=0,hitstop=0,
        hp=10000,drive=60000,super=30000}
    return {frame=frame,build_label='steam-build:26450656',context={mode=0},round=1,battle_instance=10,
        segment_key='match:1',players=side==2 and {other,me}or{me,other}}
end
local function decide(p,frame,d,style,topics)
    return p:decide(snap(frame,d,style),1,topics)
end
test('modern and classic have distinct native masks and release',function()
    local modern,classic=Policy.new(),Policy.new()
    eq(decide(modern,1,1.5).relative_mask,130)
    eq(decide(classic,1,1.5,'classic').relative_mask,258)
    eq(decide(modern,1,1.5).relative_mask,130)
    eq(decide(modern,2,1.5).relative_mask,0)
    eq(decide(modern,3,1.5).relative_mask,10)
    eq(decide(modern,4,1.5).relative_mask,130)
end)
test('current side and facing remain relative',function()
    local p=Policy.new();local s=snap(1,2.2,'modern',2)
    s.players[2].x=2.2;s.players[1].x=0;s.players[2].facing_right=false;s.players[1].facing_right=true
    eq(p:decide(s,2).relative_mask,260)
    s.frame=2;s.players[2].facing_right=true
    eq(p:decide(s,2).relative_mask,10)
end)
test('short advancing and retreating depend on context',function()
    local p=Policy.new();eq(decide(p,1,3.2,'modern',{spacing=true}).relative_mask,4)
    local s=snap(2,2.2);s.players[1].hp=10000;s.players[2].hp=8000
    eq(p:decide(s,1,{spacing=true}).relative_mask,8)
    s.frame=3;eq(p:decide(s,1,{spacing=true}).relative_mask,8)
    p:reset();eq(decide(p,3,2.2).relative_mask,260)
end)
test('guards vs airborne and attacks only on observed descent',function()
    local p=Policy.new();local s=snap(1,1.5);s.players[2].y=1.2;s.players[2].state_name='JUMP_NORM'
    eq(p:decide(s,1).relative_mask,8)
    s.frame=2;s.players[2].y=1.0;eq(p:decide(s,1).relative_mask,36)
    p=Policy.new();s=snap(1,1.5,'classic');s.players[2].y=1.2;eq(p:decide(s,1).relative_mask,8)
    s.frame=2;s.players[2].y=1.0;eq(p:decide(s,1).relative_mask,2)
    s.frame=3;eq(p:decide(s,1).relative_mask,6)
    s.frame=4;eq(p:decide(s,1).relative_mask,132)
end)
test('drive impact requires early matching opponent action and meter',function()
    local function impact(drive,style)
        local s=snap(1,1.8,style);s.players[1].drive=drive
        local o=s.players[2];o.state_name='SPECIAL';o.action_id=855;o.action_frame=2
        return Policy.new():decide(s,1).relative_mask
    end
    eq(impact(60000),4096);eq(impact(60000,'classic'),576)
    eq(impact(10000),10);eq(impact(nil),10)
end)
test('hitstun or context changes interrupt multi-frame motions',function()
    local p=Policy.new();eq(decide(p,1,3.1,'classic').relative_mask,2)
    local s=snap(2,3.1,'classic');s.players[1].hitstun=8
    eq(p:decide(s,1).relative_mask,10)
    eq(decide(p,3,1.5,'classic').relative_mask,258)
    eq(decide(p,8,1.5,'classic').relative_mask,258)
    p:reset();eq(decide(p,8,1.5,'modern').relative_mask,130)
end)
test('Ingrid retains basic actions on updates while disabled topics still guard',function()
    local s=snap(1,1.5);s.build_label='unverified';eq(Policy.new():decide(s,1).relative_mask,130)
    eq(decide(Policy.new(),1,1.5,'modern',{}).relative_mask,10)
    s=snap(2,2.1);s.players[1].style='unknown';eq(Policy.new():decide(s,1).relative_mask,10)
    s.players[1].facing_right=nil;eq(Policy.new():decide(s,1),nil)
end)
test('exact adviser plan takes priority, stale or unverified plan does not',function()
    local s=snap(1,1.5);local b={battle_instance=s.battle_instance,segment_key=s.segment_key,round=s.round,
        mode=0,build=s.build_label,frame=s.frame,own_character=32,own_style='modern',opponent_character=10,
        opponent_style='classic',opponent_action=1,opponent_action_frame=1}
    local point={side=1,topic='spacing',frame=s.frame,_binding=b,options={{command='测试首响应',
        feasibility={runtime_verified=true,applicable=true},plan={runtime_verified=true,
        build=s.build_label,character=32,style='modern',steps={{relative_mask=256,frames=1}}}}}}
    eq(Policy.new():decide(s,1,nil,point).relative_mask,256)
    point.options[1].plan.runtime_verified=false
    eq(Policy.new():decide(s,1,nil,point).relative_mask,130)
    point.options[1].plan.runtime_verified=true;s.frame=2
    eq(Policy.new():decide(s,1,nil,point).relative_mask,130)
end)
test('modern super attempt requires an actual observed hit and sufficient gauge',function()
    local function play(hits,super)
        local p=Policy.new();local s=snap(1,1.9);eq(p:decide(s,1).relative_mask,256)
        local result
        for i=2,24 do
            s=snap(i,1.9);local a,b=s.players[1],s.players[2]
            a.action_id=618;a.state_name='ATCK';a.action_frame=i;a.super=super
            if i>=10 and hits then b.hp=9600;b.hitstun=20;b.state_name='DAMAGE'end
            result=p:decide(s,1)
        end
        return result.relative_mask
    end
    eq(play(true,20000),288);eq(play(false,30000),10);eq(play(true,10000),10)
end)
test('enemy pressure, damage and projectile observations are guarded',function()
    local p=Policy.new();local s=snap(1,1.4);s.players[2].state_name='ATCK'
    eq(p:decide(s,1).relative_mask,10)
    s.frame=2;s.players[2].state_name='STAND';s.players[1].hp=9000;s.players[1].hitstun=10
    eq(p:decide(s,1).relative_mask,10)
    s=snap(3,3.0);s.objects={known=true,count=1};eq(p:decide(s,1).relative_mask,10)
end)
test('Ken 982 approaching at frame 18 is not a whiff',function()
    local s=snap(218,1.086)
    s.context.mode=3
    local o=s.players[2]
    o.state_name='SPECIAL';o.action_id=982;o.action_frame=18;o.action_total=95;o.y=0.039
    eq(Policy.new():decide(s,1).relative_mask,10)
    o.y=0.25;o.action_frame=20
    eq(Policy.new():decide(s,1).relative_mask,8)
end)
test('normal recovery requires matching separation evidence for a whiff attempt',function()
    local s=snap(1,1.5)
    s.objects={known=true,count=0}
    local o=s.players[2];o.state_name='ATCK';o.action_id=606;o.action_frame=14;o.action_total=31
    local b={battle_instance=s.battle_instance,segment_key=s.segment_key,round=s.round,
        mode=0,build=s.build_label,frame=s.frame,own_character=32,own_style='modern',opponent_character=10,
        opponent_style='classic',opponent_action=606,opponent_action_frame=14}
    local point={side=1,topic='whiff',frame=s.frame,_binding=b,options={}}
    local function check(mask)eq(Policy.new():decide(s,1,nil,point).relative_mask,mask)end
    check(10)
    point.geometry={basis='all_source_active_frames_observed',contact_observed=false,overlap=false,active_samples=3}
    check(130);point.geometry.overlap=true;check(10)
    point.geometry.overlap=false;b.frame=2;check(10)
    b.frame=1;s.objects.count=1;check(10)
    s.objects.count=0;o.action_id=604;o.action_frame=20;o.action_total=40
    b.opponent_action=604;b.opponent_action_frame=20;check(10)
end)
test('a second move cannot supersede an in-flight modern attack',function()
    local p=Policy.new()
    eq(decide(p,1068,1.9).relative_mask,256)
    eq(decide(p,1069,1.5).relative_mask,0)
    eq(decide(p,1070,1.5).relative_mask,10)
    local s=snap(1071,1.5);s.players[1].state_name='ATCK';s.players[1].action_id=618
    eq(p:decide(s,1).relative_mask,10)
    eq(p.pending,nil)
end)
test('falling in hit reaction is not an incoming jump',function()
    local p=Policy.new();local s=snap(1,1.4)
    local o=s.players[2];o.y=1.3;o.action_id=238;o.state_name='DAMAGE'
    p:decide(s,1);s.frame=2;o.y=1
    eq(p:decide(s,1).relative_mask,8)
end)
test('counter timing includes measured extra live delay and excludes ties',function()
    local s=snap(1,1);s.context={mode=3,network_battle=false,cpu_level=7}
    local f={applicable=true,runtime_verified=true,window_frames=12,slack_frames=2,profile_id='block-test'}
    local point={side=1,frame=1,topic='punish',_binding={battle_instance=10,segment_key='match:1',
        round=1,mode=3,build=s.build_label,frame=1,own_character=32,own_style='modern',
        opponent_character=10,opponent_style='classic',opponent_action=1,opponent_action_frame=1},
        options={{feasibility=f,plan={runtime_verified=true,build=s.build_label,character=32,style='modern',
        steps={{relative_mask=16,frames=1}}}}}}
    local function id()return Policy.new():decide(s,1,nil,point).profile_id end
    eq(id(),nil);eq(point.reason,'insufficient_input_slack');f.slack_frames=3;eq(id(),'block-test')
    s.context.cpu_level=nil;eq(id(),nil);eq(point.reason,'uncalibrated_delay')
end)
test('measured throw tech binds both participants and only starts on catch entry',function()
    local function play(id,level,left,same,action,input)
        local p=Policy.new();local s=snap(1,1)
        s.context={mode=3,network_battle=false,cpu_level=level}
        local a,b=s.players[1],s.players[2]
        if left then a.x,b.x=b.x,a.x;a.facing_right=false;b.facing_right=true end
        if same then b.facing_right=a.facing_right end
        a.action_id=action or 5;a.state_name=action and 'ATCK' or 'SITD'
        a.input_relative=input or 10;b.action_id=id;b.action_frame=3;b.state_name='ATCK'
        p:decide(s,1)
        s.frame=2;a.input_relative=10;a.action_id=721;a.action_frame=0;a.state_name='HOLD';a.hitstop=6
        b.action_id=720;b.action_frame=0;b.state_name='CATCH';b.hitstop=6
        local d=p:decide(s,1)
        s.frame=3;a.hitstop=5;b.hitstop=5
        local second=p:decide(s,1)
        eq(second.relative_mask,d.relative_mask)
        return d.relative_mask,d.profile_id
    end
    local mask,source=play(715,7,true)
    eq(mask,144);eq(source,'throw-tech-e282b922e360-cb6d65bef273')
    eq(play(715,7,true,true),10)
    for _,left in ipairs({true,false})do
        eq(play(715,7,left,false,635,0),10)
        eq(play(715,7,left,false,635,10),10)
        eq(play(715,7,left,false,nil,0),10)
    end
    eq(play(715,7),144);eq(play(715,nil),10);eq(play(716,7),10)
end)
test('Ken walking in suppresses slow fallback 663 only in the measured matchup',function()
    local function run(left,approach,level,history,phase)
        local s=snap(1,2.2)
        s.context={mode=3,network_battle=false,cpu_level=level}
        local a,b=s.players[1],s.players[2]
        if left then a.x,b.x=b.x,a.x;a.facing_right=false;b.facing_right=true end
        b.action_id=9;b.state_name='WALK';b.action_frame=phase or 2
        local change=(left and -1 or 1)*approach
        local policy=Policy.new()
        if history then
            b.x=b.x+change;policy:decide(s,1,{spacing=false})
            s.frame=2;b.x=b.x-change
        else b.previous_x=b.x+change end
        return policy:decide(s,1).relative_mask
    end
    for _,left in ipairs({true,false})do
        eq(run(left,.047,7),10);eq(run(left,.047,7,true),10)
        eq(run(left,.01175,7,false,0),260);eq(run(left,.047,7,false,0),260)
        eq(run(left,-.032,7),260);eq(run(left,0,7),260);eq(run(left,.047,6),260)
    end
end)
local function forward_snap(frame,phase,left)
    local s=snap(frame,2.82)
    s.context={mode=3,network_battle=false,cpu_level=7}
    s.objects={known=true,count=0}
    local a,b=s.players[1],s.players[2]
    if left then a.x,b.x=b.x,a.x;a.facing_right=false;b.facing_right=true end
    a.input_relative=10;b.input_relative=10
    a.previous_x=a.x;b.previous_x=b.x
    if phase then
        a.action_id=5;a.state_name='SITD';a.action_frame=phase
        b.action_id=5;b.state_name='SITD';b.action_frame=phase
    end
    return s
end
test('three-frame forward readback continues across the measured crouch guard transition',function()
    for _,left in ipairs({true,false})do
        local p=Policy.new()
        local s=forward_snap(2312,nil,left)
        eq(p:decide(s,1,{spacing=true}).relative_mask,4)
        eq(p.forward_pending.frame,2312)
        for elapsed=1,2 do
            s=forward_snap(2312+elapsed,elapsed-1,left)
            local decision=p:decide(s,1,{spacing=true})
            eq(decision.relative_mask,4)
            eq(p:decide(s,1,{spacing=true}),decision)
            eq(p.forward_pending.frame,2312)
        end
        s=forward_snap(2315,nil,left)
        local a=s.players[1];a.action_id=9;a.state_name='WALK';a.action_frame=0;a.input_relative=4
        a.x=a.x+(left and -.0117 or .0117)
        eq(p:decide(s,1,{spacing=true}).relative_mask,4)
        eq(p.forward_pending,nil)
        s.frame=2316;a.action_frame=1;a.x=a.x+(left and -.047 or .047)
        eq(p:decide(s,1,{spacing=true}).relative_mask,4)
        s.frame=2317;a.x=s.players[2].x+(left and 1.6 or -1.6)
        eq(p:decide(s,1,{spacing=true}).relative_mask,130)
    end
end)
test('forward extension expires without readback and never starts from SITD',function()
    local p=Policy.new()
    eq(p:decide(forward_snap(1),1,{spacing=true}).relative_mask,4)
    eq(p:decide(forward_snap(2,0),1,{spacing=true}).relative_mask,4)
    eq(p:decide(forward_snap(3,1),1,{spacing=true}).relative_mask,4)
    eq(p:decide(forward_snap(4,2),1,{spacing=true}).relative_mask,10)
    eq(p.forward_pending,nil)
    eq(Policy.new():decide(forward_snap(2,0),1,{spacing=true}).relative_mask,10)
end)
test('forward readback continuation ends on a threat, interruption or changed context',function()
    local function stopped(change,topics)
        local p=Policy.new()
        eq(p:decide(forward_snap(1),1,{spacing=true}).relative_mask,4)
        local s=forward_snap(2,0)
        if change then change(s,s.players[1],s.players[2])end
        local result=p:decide(s,1,topics or {spacing=true})
        eq(result.relative_mask~=4,true)
        eq(p.forward_pending,nil)
        eq(p:decide(forward_snap(3,1),1,{spacing=true}).relative_mask,10)
    end
    stopped(function(_,a,b)b.state_name='ATCK';b.action_id=657 end)
    stopped(function(_,a,b)b.state_name='SPECIAL';b.action_id=982 end)
    stopped(function(_,a,b)b.y=.3 end)
    stopped(function(_,a,b)b.x=b.x-.047 end)
    stopped(function(_,a,b)b.state_name='WALK';b.action_id=9 end)
    stopped(function(_,a,b)b.x=2.5 end)
    stopped(function(_,a,b)b.input_relative=16 end)
    stopped(function(_,a,b)b.facing_right=true end)
    stopped(function(_,a,b)a.facing_right=false end)
    stopped(function(_,a,b)a.hitstop=1 end)
    stopped(function(_,a,b)a.hitstun=1 end)
    stopped(function(_,a,b)a.blockstun=1 end)
    stopped(function(_,a,b)a.hp=a.hp-20 end)
    stopped(function(_,a,b)a.previous_x=a.x-.047 end)
    stopped(function(_,a,b)a.previous_y=.1 end)
    stopped(function(_,a,b)a.action_id=721;a.state_name='HOLD' end)
    stopped(function(_,a,b)a.action_frame=2 end)
    stopped(function(_,a,b)a.input_relative=0 end)
    stopped(function(s)s.objects.count=1 end)
    stopped(function(s)s.objects.known=false end)
    stopped(function(s)s.context.cpu_level=6 end)
    stopped(function(s)s.context.mode=0 end)
    stopped(function(s)s.round=2 end)
    stopped(function(s)s.frame=4 end)
    stopped(nil,{spacing=false,dash=true})
end)
test('a current verified cancel can take precedence over the forward readback',function()
    local p=Policy.new()
    eq(p:decide(forward_snap(1),1,{spacing=true}).relative_mask,4)
    local s=forward_snap(2,0)
    local point={side=1,topic='confirm',frame=s.frame,cancel_source='verified-cancel',
        _binding={battle_instance=s.battle_instance,segment_key=s.segment_key,round=s.round,mode=3,build=s.build_label,
            frame=s.frame,own_character=32,own_style='modern',opponent_character=10,opponent_style='classic',
            opponent_action=5,opponent_action_frame=0},
        options={{feasibility={applicable=true,runtime_verified=true,profile_id='verified-cancel'},
            plan={runtime_verified=true,build=s.build_label,character=32,style='modern',steps={{relative_mask=288,frames=1}}}}}}
    local result=p:decide(s,1,{spacing=true,confirm=true},point)
    eq(result.relative_mask,288)
    eq(result.profile_id,'verified-cancel')
    eq(p.forward_pending,nil)
end)
local function ground_response(id,state,frame,change,distance)
    local s=snap(1,distance or 1.5)
    s.context={mode=3,cpu_level=7,network_battle=false}
    local other=s.players[2]
    other.action_id=id;other.action_frame=frame;other.state_name=state
    if change then change(s,other)end
    return Policy.new():decide(s,1,{spacing=true,pressure=true})
end
test('Ken landing and early get-up suppress blind normals, retaining late pressure',function()
    for _,id in ipairs({238,330})do
        eq(ground_response(id,'DAMAGE',id==238 and 13 or 0).relative_mask,10)
    end
    for _,id in ipairs({340,344})do
        for _,frame in ipairs({0,5,20})do
            eq(ground_response(id,'GETUP',frame).relative_mask,10)
        end
        eq(ground_response(id,'GETUP',21,nil,1.8).relative_mask,256)
        eq(ground_response(id,'GETUP',25).relative_mask,130)
    end
end)
test('get-up evidence does not override stun or generalize to other states and modes',function()
    eq(ground_response(238,'DAMAGE',13,function(_,o)o.hitstun=8 end).topic,'pressure')
    eq(ground_response(238,'DAMAGE',13,function(_,o)o.character=11 end).relative_mask,130)
    eq(ground_response(238,'DAMAGE',13,function(s)s.context.mode=0 end).relative_mask,130)
    eq(ground_response(238,'DAMAGE',13,function(s)s.context.network_battle=true end).relative_mask,130)
    eq(ground_response(238,'DAMAGE',13,nil,2.8).relative_mask,4)
    eq(ground_response(238,'GETUP',13).relative_mask,130)
    eq(ground_response(340,'DAMAGE',5).relative_mask,130)
    eq(ground_response(333,'GETUP',1).relative_mask,130)
end)
test('near guard clock runs during knockdown and preserves the observed frame 24 light',function()
    local p=Policy.new()
    for af=0,25 do
        local s=snap(af+1,.8129912)
        s.context={mode=3,cpu_level=7,network_battle=false}
        local other=s.players[2]
        other.action_id=344;other.action_frame=af;other.state_name='GETUP'
        eq(p:decide(s,1,{pressure=true}).relative_mask,af<24 and 10 or af==24 and 18 or 0)
    end
end)
local function movement_frame(kind,t,dir)
    local heavy=kind=='heavy'
    local approach=kind=='fwd'
    local d=heavy and 1.98960068 or approach and 1.37855103 or 1.35130112
    local s=snap(10+t,d)
    s.context={mode=3,cpu_level=7,network_battle=false}
    s.objects={known=true,count=0}
    local a,b=s.players[1],s.players[2]
    a.facing_right=dir==1;b.facing_right=dir==-1
    a.x=heavy and dir*.047*t or 0
    b.x=dir*(d+(approach and -.047*t or heavy and 0 or t<0 and -.008 or 0))
    local sit=heavy and b or a
    sit.state_name=t<0 and 'SITD' or 'SIT';sit.action_id=5;sit.action_frame=4+t;sit.input_relative=10
    local walk=heavy and a or b
    walk.state_name='WALK';walk.action_id=(approach or heavy) and 9 or 13
    walk.action_frame=(heavy and 1 or approach and 2 or 0)+t
    walk.input_relative=walk.action_id==9 and 4 or 8
    if walk.action_frame<0 then
        walk.state_name='FOOTWORK';walk.action_id=1;walk.action_frame=10+t;walk.input_relative=0
    end
    return s
end
test('movement selects one measured attempt at T on both facings, followed by release',function()
    for _,dir in ipairs({1,-1})do
        for _,kind in ipairs({'heavy','fwd','back'})do
            local p=Policy.new()
            for t=-2,-1 do
                eq(p:decide(movement_frame(kind,t,dir),1).relative_mask,kind=='heavy' and 4 or 10)
            end
            local s=movement_frame(kind,0,dir)
            if dir==1 then
                local old=movement_frame(kind,-1,dir)
                for i,v in ipairs(s.players)do v.previous_x=old.players[i].x;v.previous_y=0 end
            end
            local row=p:decide(s,1)
            eq(row.motion_id,'ken-walk-'..kind);eq(row.profile_id,nil)
            eq(row.relative_mask,kind=='heavy' and 256 or 130)
            eq(p:decide(s,1),row)
            local release=p:decide(movement_frame(kind,1,dir),1)
            eq(release.relative_mask,0);eq(release.motion_id,nil)
        end
    end
end)
test('unknown or inconsistent movement never delays the ordinary response',function()
    local function heavy(t)return movement_frame('heavy',t,1)end
    for _,case in ipairs({'new','gap','hint','distance','object','unknown','previous','mask','phase','stun','queue','build','mode','topic','prior','stopped','lead','retreat','partial'})do
        local p=Policy.new()
        if case~='new' then
            local first=heavy(-2)
            if case=='queue'then first.players[1].state_name='SITD' end
            p:decide(first,1,nil,nil,case=='hint')
            local last=heavy(-1)
            if case=='prior'then last.players[2].input_relative=18
            elseif case=='stopped'then last.players[2].hitstop=1 end
            p:decide(last,1,nil,nil,case=='hint')
        end
        local s=heavy(0);local a,b=s.players[1],s.players[2]
        if case=='partial'then a.previous_x=-.047
        elseif case=='lead'then b.hp=9000
        elseif case=='retreat'then p.retreat_until=12
        elseif case=='gap' then s.frame=s.frame+1
        elseif case=='distance'then b.x=b.x+.001
        elseif case=='object'then s.objects.count=1
        elseif case=='unknown'then s.objects=nil
        elseif case=='previous'then a.previous_x=0
        elseif case=='mask'then b.input_relative=2
        elseif case=='phase'then a.action_frame=2
        elseif case=='stun'then b.hitstop=2
        elseif case=='build'then s.build_label='unknown'
        elseif case=='mode'then s.context.cpu_level=6 end
        local row=p:decide(s,1,case=='topic' and {} or nil,nil,case=='hint')
        eq(row.motion_id,nil)
        if case=='lead' or case=='retreat' then eq(row.relative_mask,8) end
        if case=='new' or case=='gap' or case=='hint' or case=='queue' then eq(row.relative_mask,260)end
    end
end)
test('skip the late punish after guard at Ken throw startup only in the measured context',function()
    local function response(id,frame,mode)
        local p=Policy.new()
        local s=snap(1,.75859375)
        s.context={mode=mode,network_battle=false,cpu_level=7}
        local me,other=s.players[1],s.players[2]
        me.action_id,me.state_name,me.blockstun=182,'DEF',1
        other.action_id,other.state_name,other.action_frame=id,'ATCK',frame-1
        p:decide(s,1)
        s.frame,me.state_name,me.blockstun,other.action_frame=2,'SIT',0,frame
        return p:decide(s,1)
    end
    eq(response(715,4,3).relative_mask,10)
    eq(response(715,3,3).topic,'punish')
    eq(response(716,4,3).topic,'punish')
    eq(response(715,4,0).topic,'punish')
end)
print(passed..' passed')
