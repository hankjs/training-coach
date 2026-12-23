package.path='./reframework/autorun/?.lua;'..package.path
local Chain=require('FootworkCoach/match_ingrid_chain')
local function pair(distance)
    return {character=32,style='modern',x=0,y=0,facing_right=distance>0,hp=10000,
            state_name='FOOTWORK',action_id=11,hitstop=0,hitstun=0,blockstun=0},
        {character=10,style='classic',x=distance,y=0,facing_right=distance<0,hp=10000,
            state_name='FOOTWORK',action_id=1,hitstop=0,hitstun=0,blockstun=0}
end
local me,other=pair(0.7793014526367188)
assert(#Chain.candidates(me,other,8)==0)
assert(#Chain.candidates(me,other,9)==1)
assert(#Chain.candidates(me,other,13)==1)
assert(#Chain.candidates(me,other,14)==2)
assert(#Chain.candidates(me,other,nil)==0)
other.state_name='ATCK'
other.action_id=606
assert(#Chain.candidates(me,other,14)==2)
other.action_id=637
assert(#Chain.candidates(me,other,14)==0)
for k,v in pairs({character=11,style='modern',state_name='SIT',y=1,x=2,facing_right=true,hp=0,
        hitstop=1,hitstun=1,blockstun=1}) do
    me,other=pair(.76)
    other[k]=v
    assert(#Chain.candidates(me,other,15)==0,k)
end
me,other=pair(.76)
me.style='classic'
assert(#Chain.candidates(me,other,15)==0)
print('ok 1 - Ingrid candidates require a standing opponent, time, reach and control bindings')

-- Local delay-16 trials, including the zero-stun reaction on 674.
local function check(medium,sign)
    me,other=pair(sign*(medium and 1.2963011169433594 or .7793014526367188))
    local route=Chain.candidates(me,other,14)[medium and 1 or 2]
    assert(route.mask==(medium and 136 or 264) and route.follow_mask==(medium and 128 or 256))
    assert(route.damage==(medium and 1500 or 1600) and route.sa==0 and route.drive==0)
    local hit=medium and 8 or 13
    local loss=medium and 700 or 800
    me.action_id=medium and 670 or 674
    me.state_name='ATCK'
    for i=0,15 do
        me.action_frame=math.min(i,hit)
        if i>=hit then
            other.x=sign*(medium and .90625244140625 or .9787287902832031)
            other.hp=10000-loss
            other.action_id=medium and 205 or 244
            other.state_name='DAMAGE'
            other.hitstun=medium and 25 or 0
            me.hitstop=(medium and 11 or 13)-(i-hit)
            other.hitstop=me.hitstop
        end
        assert(Chain.confirm(route,me,other,i,i>=hit and i-hit or nil,i>=hit and loss or nil)
            ==(i==15 and 'fire' or 'wait'))
    end
    assert(Chain.confirm(route,me,other,16,16-hit,loss)=='drop')
    assert(Chain.confirm(route,me,other,15,nil,loss)=='drop')
    assert(Chain.confirm(route,me,other,15,15-hit,0)=='drop')
    assert(Chain.confirm(route,me,other,15,15-hit,loss-1)=='drop')
    for k,v in pairs({state_name='DEF',action_id=1,hitstop=0,blockstun=3,x=sign*2,hp=0}) do
        local old=other[k];other[k]=v
        assert(Chain.confirm(route,me,other,15,15-hit,loss)=='drop',k)
        other[k]=old
    end
    me.hitstun=4
    assert(Chain.confirm(route,me,other,15,15-hit,loss)=='drop')
end
for _,sign in ipairs({1,-1}) do check(true,sign);check(false,sign)end
print('ok 2 - both Ingrid follow-ups require observed damage, reaction and exact cancel tick')
