-- Read-only episode evidence. Unknown actions/states/objects are never idle.
local Core=require('FootworkCoach/core')
local U=require('FootworkCoach/util')
local Contact=require('FootworkCoach/contact')
local M={};local O={};O.__index=O
local neutral_states={FOOTWORK=true,STAND=true,SIT=true,WALK=true,DUCK_WALK=true}
function M.free(p)
    return p and neutral_states[p.state_name]==true and p.hitstun==0 and p.blockstun==0
        and p.hitstop==0 and U.finite(p.y)and p.y<=0.08
end
function M.new()return setmetatable({},O)end
function O:reset()self.previous=nil;self.action_start={};self.link=nil end
function O:sample(s,side,point)
    local out={events={},neutral=false,sequence_open=true}
    if not Core.allowed(s and s.context)or type(s.players)~='table'or(side~=1 and side~=2)
        or type(s.players[side])~='table'or type(s.players[3-side])~='table'or not U.finite(s.frame)then self:reset();return out end
    if s.paused then return out end
    local old=self.previous
    if old and(s.segment_key~=old.segment_key or s.battle_instance~=old.battle_instance or s.frame~=old.frame+1)then
        if s.frame==old.frame and s.segment_key==old.segment_key then return out end
        old=nil;self:reset()
    end
    local me,other=s.players[side],s.players[3-side]
    if old then
        local before=old.players[side]
        local changed=me.action_id~=before.action_id or(U.finite(me.action_frame)and U.finite(before.action_frame)and me.action_frame<before.action_frame)
        if changed and not neutral_states[me.state_name]then
            out.events[#out.events+1]={kind='action',action=me.action_id}
        end
        local contact=Contact.classify(other,old.players[3-side])
        if contact then out.events[#out.events+1]={kind='contact',contact=contact}end
        local received=Contact.classify(me,before)
        if received=='block'then out.events[#out.events+1]={kind='contact',contact='block_received'}end
        if M.free(me)and M.free(before)and U.finite(other.x)and U.finite(me.x)and U.finite(before.x)
            and U.finite(old.players[3-side].x)
            and (other.x-me.x)*(old.players[3-side].x-before.x)>0 then
            local dx=(me.x-before.x)*(other.x>me.x and 1 or-1)
            local movement=math.abs(dx)<0.0001 and'stop'or dx>0 and'forward'or'back'
            out.events[#out.events+1]={kind='movement',movement=movement}
        end
        -- Follow-up windows come from a verified lesson plan. A guessed timeout
        -- or one idle frame is never sufficient to label a dropped link.
        if self.link and self.link.point~=point then self.link=nil end
        local f=type(point)=='table'and type(point.followup)=='table'and point.followup
        if f and f.verified==true and U.finite(f.latest)and f.latest>=1 and f.latest<=600 then
            if changed and type(f.starters)=='table'and f.starters[tostring(me.action_id)]then
                self.link={point=point,due=s.frame+f.latest,done=false}
            elseif self.link and changed and type(f.targets)=='table'and f.targets[tostring(me.action_id)]then self.link.done=true end
            if self.link and not self.link.done and s.frame>self.link.due then
                out.events[#out.events+1]={kind='miss'};self.link.done=true
            end
        end
    end
    out.neutral=M.free(me)==true and M.free(other)==true and s.objects~=nil and s.objects.known==true and s.objects.count==0
    out.sequence_open=not out.neutral or(self.link~=nil and not self.link.done)
    if not me.state_name or not other.state_name then out.boundary_reason='动作状态无法识别，本段不会凭计时强行结束'
    elseif not s.objects or not s.objects.known then out.boundary_reason='场上物件状态未知，暂不能确认本段结束'end
    -- Compact immutable snapshot: no native references or per-frame box copies.
    self.previous={frame=s.frame,segment_key=s.segment_key,battle_instance=s.battle_instance,players={}}
    for i,p in ipairs(s.players)do
        local copy={};for _,k in ipairs({'x','y','action_id','action_frame','state_name','hp','hitstun','blockstun','hitstop'})do copy[k]=p[k]end
        self.previous.players[i]=copy
    end
    return out
end
return M
