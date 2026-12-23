package.path='./reframework/autorun/?.lua;'..package.path
local Chain=require('FootworkCoach/match_chain')
local Policy=require('FootworkCoach/match_policy')
local Runtime=require('FootworkCoach/match_runtime')
local Executor=require('FootworkCoach/executor')
for _,r in ipairs(require('FootworkCoach/match_chain_data'))do
    assert(r.plan and r.startup and Executor.validate(r.plan))
    for _,step in ipairs(r.plan.steps)do
        assert(Runtime.digital(step.relative_mask,true,r.style))
    end
end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local me={drive=30000,super=10000}
local free={damage=1400,drive=0,sa=0,startup=5}
local od={damage=1850,drive=20000,sa=0,startup=6}
local super={damage=2090,drive=0,sa=10000,startup=6}
local choices={od,free,super}
eq(Chain.best(choices,me,6000,true),free)
eq(Chain.best(choices,me,1000,true),super)
eq(Chain.best(choices,me,2090,true),super)
eq(Chain.best(choices,me,1000,false),free)
me.super=0;eq(Chain.best(choices,me,1800,true),od)
me.drive=20000;eq(Chain.best({od},me,6000,true),nil);eq(Chain.best({od},me,1850,true),od)
me.drive=19999;eq(Chain.best(choices,me,1800,true),free)
me.drive=60000;eq(Chain.best(choices,me,6000,true),od)
me.super=30000;eq(Chain.best(choices,me,6000,true),super)
eq(Chain.best({free,{damage=1400,drive=20000,sa=0,startup=4}},me,1400,true),free)
print('ok 1 - reserve scarce resources, prefer highest damage on KO, never overdraw')

local function setup(cid,style,d)
    local a={character=cid,style=style,x=0,y=0,state_name='STAND',hp=10000,drive=60000,super=30000,
        hitstun=0,hitstop=0,blockstun=1,action_id=1,action_frame=0,facing_right=true}
    local b={character=10,style='classic',x=d,y=0,state_name='ATCK',hp=10000,drive=60000,super=30000,
        hitstun=0,hitstop=0,blockstun=0,action_id=cid==32 and 606 or 637,action_frame=13,action_total=45,facing_right=false,
        boxes={complete=true,errors=0,hurt={{left=d-.3,right=d+.3,bottom=0,top=1.6}},strike={}}}
    local s={frame=1,context={mode=3,network_battle=false,cpu_level=7},players={a,b},objects={known=true,count=0},
        segment_key='r',battle_instance=10,round=1,build_label='steam-build:26450656'}
    local p=Policy.new()
    local topics={punish=true,whiff=true,confirm=true,resource=true}
    local point
    if cid==32 then
        point={side=1,frame=2,topic='whiff',options={},geometry={basis='all_source_active_frames_observed',
            overlap=false,contact_observed=false,active_samples=5},_binding={frame=2,battle_instance=10,
            segment_key='r',round=1,mode=3,build=s.build_label,own_character=32,own_style=style,
            opponent_character=10,opponent_style='classic',opponent_action=606,opponent_action_frame=14}}
    end
    local function tick()
        local r=p:decide(s,1,topics,point)
        eq(p:decide(s,1,topics,point),r)
        s.frame=s.frame+1
        return r.relative_mask
    end
    if cid==32 then
        a.blockstun=0
        s.frame=2
    else eq(tick(),10) end
    a.blockstun=0;b.action_frame=14
    return tick,a,b,s,topics,p
end
local function alex(style,change)
    local tick,a,b,s,topics,p=setup(31,style,.8)
    local mask=style=='modern' and 128 or 32
    eq(tick(),mask);eq(tick(),mask);eq(tick(),0)
    a.state_name='ATCK';a.action_id=604
    for i=0,5 do a.action_frame=i;eq(tick(),10)end
    a.action_frame=6;a.hitstop=11;b.hitstop=11;b.hp=9400;b.state_name='DAMAGE';b.hitstun=23
    if change then change(a,b,s,topics);eq(tick(),10);eq(p.chain,nil);return end
    eq(tick(),2);eq(tick(),6);eq(tick(),20);eq(tick(),20);eq(tick(),0)
end
alex('classic');alex('modern')
eq(Runtime.digital(20,true,'modern'),24)
print('ok 2 - Alex standing MP or Modern M confirms into a mirrored 236 light motion')
for _,change in ipairs({
    function(a,b)b.hp=10000 end,function(a,b)b.hitstun=0;b.blockstun=20 end,
    function(a,b)b.hp=0 end,function(a,b)a.hitstun=2 end,function(a,b)a.facing_right=false end,
    function(a,b,s)s.objects.count=1 end,function(a,b,s)s.frame=s.frame+1 end,
    function(a,b,s,t)t.confirm=false end,function(a,b)b.state_name='DEF'end,
    function(a,b)a.action_id=602 end,function(a,b)a.hitstop=3 end
})do alex('modern',change)end
print('ok 3 - contact, stun, input budget, scene and interruption guards')
for _,change in ipairs({
    function(a,b)b.action_total=20 end,function(a,b)b.boxes.strike={{}} end,
    function(a,b)b.boxes.hurt[1].left=3 end,function(a,b,s,t)t.punish=false end,
    function(a,b,s,t)t.confirm=false end,function(a,b)b.action_id=601 end
})do
    local tick,a,b,s,t,p=setup(31,'classic',.8)
    change(a,b,s,t);eq(tick(),10);eq(p.chain,nil)
end
print('ok 4 - a punish needs available time, reach, recovery and both topics')
for _,medium in ipairs({true,false})do
    local tick,a,b,s,t,p=setup(32,'modern',medium and 1.25 or .77)
    local mask=medium and 136 or 264
    eq(tick(),mask);eq(tick(),mask);eq(tick(),0)
    a.state_name='ATCK';a.action_id=medium and 670 or 674
    local f=medium and 8 or 13
    for i=0,15 do
        a.action_frame=math.min(f,i)
        if i>=f then
            a.hitstop=10;b.hitstop=10;b.state_name='DAMAGE';b.action_id=medium and 205 or 244
            b.hp=medium and 9300 or 9200;b.hitstun=medium and 25 or 0;b.x=.9
        end
        eq(tick(),i==15 and (medium and 128 or 256) or 10)
    end
    eq(tick(),medium and 128 or 256);eq(tick(),0)
end
print('ok 5 - both calibrated target chains issue their second input during hitstop')

local ken={character=10,style='classic',action_id=606,action_frame=14,action_total=52}
eq(Chain.window(ken,'punish'),-1)
eq(Chain.window(ken,'whiff'),14)
ken.action_id=601;eq(Chain.window(ken,'punish'),0)
ken.action_id=629;eq(Chain.window(ken,'punish'),0)
ken.action_id=612;eq(Chain.window(ken,'punish'),2)
ken.action_id=637;eq(Chain.window(ken,'punish'),7)
print('ok 6 - long transitions do not override official post-block caps')

local function ryu(hp,drive)
    local p=Policy.new()
    local s={frame=1,context={mode=3},round=1,segment_key='test',battle_instance=4,objects={known=true,count=0}}
    local a={character=1,style='classic',state_name='SIT',action_id=4,action_frame=1,x=0,y=0,facing_right=true,
        hp=10000,drive=30000,super=0,hitstun=0,blockstun=0,hitstop=0}
    local b={character=10,style='classic',state_name='ATCK',action_id=606,action_frame=14,action_total=55,x=1.45,y=0,
        facing_right=false,hp=10000,hitstun=0,blockstun=0,hitstop=0,boxes={complete=true,errors=0,
        hurt={{left=1.2,right=1.6,bottom=0,top=1.4}}}}
    s.players={a,b};b.hp=hp
    local point={side=1,frame=1,topic='whiff',geometry={basis='all_source_active_frames_observed',
        overlap=false,contact_observed=false,active_samples=5},_binding={frame=1,battle_instance=4,
        segment_key='test',round=1,mode=3,own_character=1,own_style='classic',
        opponent_character=10,opponent_style='classic',opponent_action=606,opponent_action_frame=14}}
    local topics={whiff=true,confirm=true,resource=true}
    eq(p:decide(s,1,topics,point).relative_mask,258)
    local initial=p.chain.route.follow
    for i=2,11 do
        s.frame=i
        if i>=4 then a.state_name='ATCK';a.action_id=640;a.action_frame=i-4 end
        if i==11 then
            b.hp=hp-600;b.hitstun=22;b.state_name='DAMAGE';a.drive=drive;a.hitstop=11;b.hitstop=11
        end
        p:decide(s,1,topics)
    end
    return initial,p.cached.command
end
local x,y=ryu(10000,30000);eq(x,'214HK');eq(y,'214HK')
x,y=ryu(10000,60000);eq(x,'214HK');eq(y,'623PP')
x,y=ryu(1700,20000);eq(x,'623PP');eq(y,'623PP')
x,y=ryu(1700,19999);eq(x,'623PP');eq(y,'214HK')
x,y=ryu(1850,20000);eq(x,'214HK');eq(y,'623PP')
print('ok 7 - actual Ryu route re-prices OD at contact, including changed lethal thresholds')

do
    local _,a,b,s,topics=setup(31,'classic',1.5)
    b.action_id=606;b.action_frame=30;b.action_total=55
    local point={side=1,frame=2,topic='whiff',options={},geometry={basis='all_source_active_frames_observed',
        overlap=false,contact_observed=false,active_samples=5},_binding={frame=2,battle_instance=10,
        segment_key='r',round=1,mode=3,build=s.build_label,own_character=31,own_style=a.style,
        opponent_character=10,opponent_style='classic',opponent_action=606,opponent_action_frame=30}}
    local p=Policy.new()
    eq(p:decide(s,1,topics,point).relative_mask,10);eq(p.chain,nil)
    b.action_id=9999
    eq(Chain.window(b,'whiff'),0);eq(Chain.window(b,'whiff',22),22)
end
print('ok 8 - a long animation cannot reopen an expired recovery window')
