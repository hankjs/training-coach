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
    eq(decide(modern,3,1.5).relative_mask,130)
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
test('unknown build and disabled topics retain basic defensive movement',function()
    local s=snap(1,1.5);s.build_label='other';eq(Policy.new():decide(s,1).relative_mask,10)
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
print(passed..' passed')
