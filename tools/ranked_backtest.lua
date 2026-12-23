-- Evaluate only the route choice conditional on the observed starter.
package.path='./reframework/autorun/?.lua;'..package.path
local Chain=require('FootworkCoach/match_chain')
local routes=require('FootworkCoach/match_chain_data')
for line in io.lines() do
    local cid,style,mask,action,drive,sa,hp=line:match('^(%d+) (%a+) (%d+) (%d+) (%d+) (%d+) (%d+)$')
    local me={character=assert(tonumber(cid)),style=style,drive=tonumber(drive),super=tonumber(sa)}
    mask,action,hp=tonumber(mask),tonumber(action),tonumber(hp)
    local q=Chain.attach(me,mask,'spacing',1,{resource=true})
    local best=q and Chain.best(q.candidates,me,hp,true)
    local maximum=0
    for _,r in ipairs(routes) do
        if r.character==me.character and r.style==style and r.mask==mask and r.action==action
            and r.drive<=me.drive and r.sa<=me.super
            and (r.drive==0 or r.drive<me.drive or r.damage>=hp) then
            maximum=math.max(maximum,r.damage)
        end
    end
    assert((best~=nil)==(maximum>0),line)
    if best then
        assert(best.action==action and best.mask==mask and best.style==style and best.character==me.character,line)
        assert(best.drive<=me.drive and best.sa<=me.super,line)
        assert(best.drive==0 or best.drive<me.drive or best.damage>=hp,line)
        assert(maximum<hp or best.damage==maximum,line)
        local cost=(best.drive+best.sa>0) and 'meter' or 'free'
        print((best.damage>=hp and 'estimated_ko_' or 'route_')..cost)
    else
        print('none')
    end
end
