-- Only the tested two-frame Modern input. The archive cannot supply arbitrary recipes.
local U=require('FootworkCoach/util')
local M={}
function M.validate(entries,array,integer,keys)
    if not array(entries,64)then return false end
    local seen={}
    for _,e in ipairs(entries)do
        if not keys(e,{build=true,frame=true,sources=true,trace=true,damage=true})
            or type(e.build)~='string'or not e.build:match('^steam%-build:%d+$')or #e.build>64
            or not integer(e.frame,24,120)or not array(e.sources,128)or #e.sources<3
            or not array(e.trace,24)or #e.trace~=24 or not array(e.damage,2)or #e.damage<1 then return false end
        for _,sha in ipairs(e.sources)do
            if type(sha)~='string'or #sha~=64 or not sha:match('^[0-9a-f]+$')or seen[sha]then return false end
            seen[sha]=true
        end
        local losses=0
        for i,r in ipairs(e.trace)do
            if not array(r,13)or #r~=13 then return false end
            for _,v in ipairs(r)do if not U.finite(v)then return false end end
            if r[1]~=(i==1 and 11 or 618)or r[12]<=0 or r[13]~=2
                or (r[6]~=4 and r[6]~=214 and r[6]~=265)then return false end
            if i>1 and e.trace[i-1][10]~=r[10]then
                losses=losses+1
                if not integer(e.damage[losses],1,20000)or e.damage[losses]~=e.trace[i-1][10]-r[10]then return false end
            end
        end
        local last=e.trace[24]
        if e.trace[1][6]~=4 or last[6]~=265 or last[9]<=0 or last[3]<=0 or last[8]<=0
            or losses~=#e.damage then return false end
    end
    return true
end
local function matches(e,s,i,side)
    if s.build_label~=e.build or s.context.mode~=2 or s.recording_playing~=false
        or not s.objects or s.objects.known~=true or s.objects.count~=0 then return false end
    local a,b=s.players[side],s.players[3-side]
    local r=e.trace[i]
    local mask=(i==2 or i==3)and 256 or 0
    return r and a.character==32 and a.style=='modern'and type(a.facing_right)=='boolean' and a.y==0
        and b.character==10 and b.style=='classic'and b.facing_right==(not a.facing_right) and b.y==0
        and a.super==30000 and a.hitstun==0 and a.blockstun==0 and b.blockstun==0
        and a.input_absolute==mask and a.input_relative==mask and b.input_relative==r[13]
        and a.action_id==r[1]and(i==1 or a.action_frame==r[2])and a.hitstop==r[3]and a.drive==r[4]
        and a.hp==r[5]and b.action_id==r[6]and(b.action_id==4 or b.action_frame==r[7])
        and b.hitstop==r[8]and b.hitstun==r[9]and b.hp==r[10]and b.drive==r[11]
        and U.finite(a.x)and U.finite(b.x)and math.abs((b.x-a.x)*(a.facing_right and 1 or -1)-r[12])<1e-10
end
function M.track(owner,s,side,enabled)
    local prev=owner.cancel_sample
    owner.cancel_sample=nil
    local pack=owner.profiles and owner.profiles.pack
    if not enabled or (side~=1 and side~=2) or not pack or not pack.cancels or not U.finite(s.source_frame)then return end
    local i,e
    if s.players[side].action_id==11 then
        i=1
        for _,candidate in ipairs(pack.cancels)do
            if matches(candidate,s,1,side)then
                if e then return end
                e=candidate
            end
        end
    elseif prev and prev.side==side and prev.right==s.players[side].facing_right and prev.pack==pack and s.source_frame==prev.source+1 and s.frame==prev.frame+1 then
        i=prev.i+1
        if matches(prev.entry,s,i,side)then e=prev.entry end
    end
    if not e then return end
    owner.cancel_sample={entry=e,side=side,right=s.players[side].facing_right,i=i,frame=s.frame,source=s.source_frame,pack=pack}
    return i
end
function M.option(owner,s,side)
    local x=owner.cancel_sample
    if not x or x.i~=24 or x.pack~=owner.profiles.pack or x.frame~=s.frame or x.source~=s.source_frame
        or side~=x.side or x.right~=s.players[side].facing_right or not matches(x.entry,s,24,side)then return end
    local e=x.entry
    return {id='observed_cancel',title='站重脚取消进超必杀',command='SP + 强',certainty='local_context_test',
        condition='只确认消耗一格并进入超必杀，不保证后续连段',steps={{actions={['1201']=true}}},
        feasibility={status='conditional',applicable=true,runtime_verified=true,counter_verified=false,
            profile_id=e.sources[1],summary='第 24 帧按两帧，第 '..e.frame..' 帧进入超必杀'},
        plan={source='local_observed_recipe',build=e.build,character=32,style='modern',runtime_verified=true,
            steps={{relative_mask=288,frames=2},{relative_mask=0,frames=1}}}}
end
return M
