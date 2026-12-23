package.path='./reframework/autorun/?.lua;'..package.path
local Policy=require('FootworkCoach/match_policy')
local Data=require('FootworkCoach/match_normal_data')
local Runtime=require('FootworkCoach/match_runtime')
local ids={1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,25,26,27,28,29,30,31}
local tests=0
local function check(name,fn)
    local ok,err=pcall(fn);assert(ok,name..': '..tostring(err));tests=tests+1;print('ok '..tests..' - '..name)
end
local function eq(a,b)assert(a==b,tostring(a)..' ~= '..tostring(b))end
local function player(id,style,x,right,state)
    return {character=id,style=style,x=x,y=0,facing_right=right,action_id=1,action_frame=7,action_total=30,
        state_name=state or 'STAND',hp=10000,drive=60000,super=30000,hitstun=0,blockstun=0,hitstop=0,
        boxes={complete=true,errors=0,hurt={{left=x-.3,right=x+.3,bottom=0,top=1.6}}}}
end
local function snap(id,style,side,right,stance,frame,d)
    local me=player(id,style,0,right,stance)
    local other=player(32,'classic',(right and 1 or -1)*(d or .65),not right)
    return {build_label=Data.build,frame=frame or 1,battle_instance=1,round=1,segment_key='roster:1',
        context={mode=3,network_battle=false,cpu_level=7},objects={known=true,count=0},
        players=side==1 and {me,other} or {other,me}}
end
check('future and missing build labels retain executable normals',function()
    for _,build in ipairs({'unverified','steam-build:99999999'})do
        local s=snap(1,'classic',1,true,'STAND');s.build_label=build
        assert(Policy.new():decide(s,1,{spacing=true}).relative_mask>=16)
    end
end)
local styles={'classic','modern'}
local stances={'STAND','SIT'}
local function mapped(id,style,mask)
    for _,r in ipairs(Data.characters[id])do
        if (style=='classic' and r[1] or r[4])==mask then return r end
    end
end
check('every purchased non-Ingrid character has twelve classic and six unique source-modern keys',function()
    local count=0
    for id,rows in pairs(Data.characters)do
        count=count+1;eq(#rows,12)
        local c,m={},{}
        for _,r in ipairs(rows)do
            assert(not c[r[1]] and r[2]>0 and r[3]>0 and #r[5]>0);c[r[1]]=true
            if r[4]~=0 then assert(not m[r[4]]);m[r[4]]=true end
        end
        for _,mask in ipairs({16,18,32,34,64,66,128,130,256,258,512,514})do assert(c[mask])end
        for _,mask in ipairs({16,18,128,130,256,258})do assert(m[mask])end
    end
    eq(count,#ids)
end)
check('Modern native geometry and startup are independent from Classic fallback',function()
    local normals=require('FootworkCoach/match_normals')
    local me,other=player(1,'modern',0,true),player(10,'classic',1,true)
    local r={16,600,4,16,{{0,.4,0,1}},{601,7,{{0,1,0,1}}},modern={16},classic={16},crouch=false}
    eq(normals.select({r},me,other,6),nil)
    local choice,startup=normals.select({r},me,other,7)
    eq(choice,r.modern);eq(startup,7)
    me.style='classic';eq(normals.select({r},me,other),nil)
    me.style='modern';r[6]=nil;eq(normals.select({r},me,other),nil)
end)
check('Ken Modern standing medium uses observed five-frame attack, not the eight-frame reference',function()
    local normals=require('FootworkCoach/match_normals')
    local r=mapped(10,'modern',128)
    eq(r[2],612);eq(r[3],8);eq(r[6][1],604);eq(r[6][2],5)
    local me,other=player(10,'modern',0,true),player(10,'classic',.85,false)
    local choice,startup=normals.select({r},me,other,5)
    eq(choice,r.modern);eq(startup,5)
    other=player(10,'classic',1.3,false)
    eq(normals.select({r},me,other),nil)
    me.style='classic';eq(normals.select({r},me,other),r.classic)
end)
check('all characters choose a mapped one-button response on both sides and facings, then release',function()
    for _,id in ipairs(ids)do for _,style in ipairs(styles)do for _,stance in ipairs(stances)do
        for side=1,2 do for _,right in ipairs({true,false})do
            local p=Policy.new();local s=snap(id,style,side,right,stance)
            local result=p:decide(s,side,{spacing=true})
            assert(mapped(id,style,result.relative_mask),'unmapped '..id..' '..style..' '..stance..' '..result.relative_mask)
            eq(result.topic,'spacing');eq(result.profile_id,nil);eq(result.motion_id,nil)
            eq(result.relative_mask%16,stance=='SIT' and 2 or 0)
            if style=='modern' then
                local measured=mapped(id,style,result.relative_mask)[6]
                assert(result.reason:find(measured and '现代训练映射' or '现代按键参考待实测',1,true))
            end
            assert(Runtime.digital(result.relative_mask,right,style)>0)
            eq(p:decide(s,side,{spacing=true}),result)
            s.frame=2;eq(p:decide(s,side,{spacing=true}).relative_mask,result.relative_mask)
            s.frame=3;eq(p:decide(s,side,{spacing=true}).relative_mask,0)
        end end
    end end end
end)
check('character-specific geometry gives different decisions at the same mid-range position',function()
    local ryu=snap(1,'classic',1,true,'STAND',1,2.5)
    local sim=snap(8,'classic',1,true,'STAND',1,2.5)
    eq(Policy.new():decide(ryu,1,{spacing=true}).relative_mask,4)
    local row=Policy.new():decide(sim,1,{spacing=true})
    assert(mapped(8,'classic',row.relative_mask));eq(row.topic,'spacing')
end)
check('separate hurt shapes, unknown collision data, objects and invalid characters are guarded',function()
    local changes={
        function(s)s.players[2].boxes=nil end,
        function(s)s.players[2].boxes.complete=false end,
        function(s)s.players[2].boxes.errors=1 end,
        function(s)s.players[2].boxes.hurt={}end,
        function(s)s.players[2].boxes.hurt={{left=.35,right=.95,bottom=2.5,top=3}}end,
        function(s)s.objects=nil end,
        function(s)s.objects.count=1 end,
        function(s)s.objects.known=false end,
        function(s)s.players[2].character=33 end,
        function(s)s.players[1].character=33 end,
        function(s)s.players[1].style='unknown'end,
        function(s)s.players[2].state_name='GETUP'end,
        function(s)s.players[2].state_name='ATCK'end,
        function(s)s.players[2].facing_right=true end,
        function(s)s.players[1].hitstun=4 end,
        function(s)s.players[1].blockstun=4 end,
    }
    for _,change in ipairs(changes)do
        local s=snap(1,'classic',1,true,'STAND');change(s);eq(Policy.new():decide(s,1,{spacing=true}).relative_mask,10)
    end
end)
check('a disabled topic, stun, facing change or frame discontinuity interrupts the one response',function()
    for _,change in ipairs({'topic','stun','face','gap'})do
        local p=Policy.new();local s=snap(10,'modern',1,true,'STAND');local topics={spacing=true}
        local start=p:decide(s,1,topics);assert(mapped(10,'modern',start.relative_mask))
        s.frame=2
        if change=='topic'then topics={}elseif change=='stun'then s.players[1].hitstun=2
        elseif change=='face'then s.players[1].facing_right=false else s.frame=4;topics={}end
        eq(p:decide(s,1,topics).relative_mask,10)
        eq(p.sequence,nil)
    end
end)
check('real observed hitstun and whiff separation provide only candidate response windows',function()
    local s=snap(10,'classic',1,true,'STAND')
    local b=s.players[2];b.state_name='DAMAGE';b.hitstun=3
    eq(Policy.new():decide(s,1,{pressure=true}).relative_mask,10)
    b.hitstun=14;assert(mapped(10,'classic',Policy.new():decide(s,1,{pressure=true}).relative_mask))
    b.hitstun=0;b.state_name='ATCK';b.action_id=609;b.action_frame=20;b.action_total=35
    local point={side=1,frame=1,topic='whiff',options={},geometry={basis='all_source_active_frames_observed',
        overlap=false,contact_observed=false,active_samples=4},_binding={frame=1,battle_instance=1,
        segment_key='roster:1',round=1,mode=3,build=Data.build,own_character=10,own_style='classic',
        opponent_character=32,opponent_style='classic',opponent_action=609,opponent_action_frame=20}}
    local r=Policy.new():decide(s,1,{whiff=true},point);eq(r.topic,'whiff');eq(r.profile_id,nil)
    for _,field in ipairs({'active_samples','contact_observed','basis'})do
        local previous=point.geometry[field]
        point.geometry[field]=nil
        eq(Policy.new():decide(s,1,{whiff=true},point).relative_mask,10)
        point.geometry[field]=previous
    end
    point.geometry.contact_observed=true
    eq(Policy.new():decide(s,1,{whiff=true},point).relative_mask,10)
    point.geometry.contact_observed=false
    point.geometry.overlap=true;eq(Policy.new():decide(s,1,{whiff=true},point).relative_mask,10)
    point.geometry.overlap=false;point.frame=2;eq(Policy.new():decide(s,1,{whiff=true},point).relative_mask,10)
end)
check('incomplete or conflicting evidence prevents starting or extending a normal',function()
    for _,change in ipairs({
        function(s)s.objects.count=1 end,
        function(s)s.players[2].facing_right=true end,
        function(s)s.players[2].boxes=nil end,
        function(s)s.players[2].boxes.hurt[1].left=nil end,
        function(s)s.players[2].hitstun=12;s.players[2].state_name=nil end,
        function(s)s.players[2].hitstun=12;s.players[2].blockstun=13;s.players[2].state_name='DAMAGE' end,
    })do
        local p,s=Policy.new(),snap(1,'modern',1,true,'STAND')
        assert(p:decide(s,1).relative_mask>=16)
        s.frame=2;change(s)
        eq(p:decide(s,1).relative_mask,10);eq(p.sequence,nil)
        eq(Policy.new():decide(s,1).relative_mask,10)
    end
    eq(Policy.new():decide(snap(33,'modern',1,true,'STAND',1,3),1).relative_mask,10)
end)
check('ranked priorities never bypass timing, geometry, input or scene filters',function()
    local normals=require('FootworkCoach/match_normals')
    local ranked=require('FootworkCoach/match_ranked_data')
    local old=ranked.characters[1]
    ranked.characters[1]={classic={ground={[32]=20,[64]=200},air={[16]=10}}}
    local s=snap(1,'classic',1,true,'STAND')
    local me,other=s.players[1],s.players[2]
    local function row(mask,startup)
        return {mask,600,startup,0,{{0,.5,0,1}},classic={mask},crouch=false}
    end
    local rows={row(16,4),row(32,4),row(64,5)}
    local function pick(scene,window)
        local c,_,_,changed=normals.select(rows,me,other,window,scene)
        return c and c[1],changed
    end
    local result,changed=pick('ground')
    eq(result,32);eq(changed,true);eq(pick('air'),16);eq(pick('confirm'),16)
    eq(pick(nil),16);eq(pick('ground',3),nil)
    rows[2][5][1][2]=.1;eq(pick('ground'),16)
    rows[2][5][1][2]=.5;rows[2].crouch=true;eq(pick('ground'),16)
    rows[2].crouch=false;rows[2][3]=5;eq(pick('ground'),16)
    rows[2][3]=4;ranked.characters[1].classic.ground[16]=20;eq(pick('ground'),16)
    me.style='modern';eq(pick('ground'),nil)
    ranked.characters[1]=old
end)
check('anti-air requires a continuous descent and reachable hurt boxes on either side',function()
    for side=1,2 do for _,style in ipairs(styles)do
        local function response(previous,frame,complete,distance)
            local p=Policy.new()
            local function tick(f,y)
                local s=snap(10,style,side,side==1,'STAND',f,distance)
                local other=s.players[3-side]
                other.state_name='JUMP';other.y=y
                other.boxes.complete=complete
                other.boxes.hurt[1].bottom=y;other.boxes.hurt[1].top=y+1.2
                return p:decide(s,side,{air=true})
            end
            assert(tick(1,previous).relative_mask<16)
            return tick(frame,.4)
        end
        local hit=response(.6,2,true,.65)
        eq(hit.topic,'air');assert(mapped(10,style,hit.relative_mask))
        assert(response(.3,2,true,.65).relative_mask<16)
        assert(response(.6,3,true,.65).relative_mask<16)
        assert(response(.6,2,false,.65).relative_mask<16)
        assert(response(.6,2,true,4).relative_mask<16)
    end end
end)
print(tests..' passed')
