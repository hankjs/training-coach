-- Per-simulation-frame match policy. The caller owns permission and input delivery.
local U=require('FootworkCoach/util')
local Observer=require('FootworkCoach/lesson_observer')
local Contact=require('FootworkCoach/contact')
local Executor=require('FootworkCoach/executor')
local Commands=require('FootworkCoach/lesson_commands')
local Normals=require('FootworkCoach/match_normals')
local Chain=require('FootworkCoach/match_chain')
local M={};local P={};P.__index=P
local build='steam-build:26450656'

-- Ingrid commands and conservative starting distances informed by the local
-- neutral-training archive. Match movement, timing and Classic transfer need
-- independent validation. These branches produce attempts with no hit guarantee.
local modern={light={18,'2+弱'},medium={130,'2+中'},heavy={256,'强'},
    long={260,'6+强'},anti={36,'6+SP'},shot={32,'SP'},impact={4096,'DI'},super={288,'SP+强'}}
local classic={light={130,'2LK'},medium={258,'2MK'},heavy={512,'HK'},
    long={68,'6HP'},anti={'236LK','236LK'},shot={'236LP','236LP'},impact={576,'DI'}}
local function enabled(topics,topic)return topics==nil or type(topics)=='table'and topics[topic]==true end
local function output(mask,topic,command,reason)
    return{relative_mask=mask,topic=topic,command=command,reason=reason}
end
local function guard(reason,standing)return output(standing and 8 or 10,'pressure',standing and '站防' or '蹲防',reason)end
local function remaining(p)
    if U.finite(p.action_total)and U.finite(p.action_frame)then return p.action_total-p.action_frame end
    return 0
end
local function snapshot(p)
    local copy={}
    for _,k in ipairs({'hp','drive','super','hitstun','blockstun','hitstop','input_relative','x','y','action_id','action_frame','state_name','facing_right'})do copy[k]=p[k]end
    return copy
end
function M.new()return setmetatable({},P)end
function P:reset()
    self.frame=nil;self.me=nil;self.other=nil;self.binding=nil;self.cached=nil;self.sequence=nil
    self.last_attack=nil;self.hit_frame=nil;self.last_shot=nil;self.last_retreat=nil;self.last_guard=nil
    self.last_impact=nil;self.last_cancel=nil;self.contact=nil;self.guard_until=nil;self.retreat_until=nil
    self.chain=nil;self.heavy_start=nil;self.pending=nil;self.forward_pending=nil;self.queued_mask=nil
end
function P:next_step(me,topics)
    local q=self.sequence
    if not q then return nil end
    if not enabled(topics,q.topic)or me.facing_right~=q.facing or me.hitstun~=0 or me.blockstun~=0 then
        self.sequence=nil;return nil
    end
    local step=q.plan.steps[q.index]
    if not step then self.sequence=nil;return nil end
    local _,relative=Executor.masks(step,me.facing_right)
    q.elapsed=q.elapsed+1
    if q.elapsed>=step.frames then q.index=q.index+1;q.elapsed=0 end
    if relative>=16 and not q.cancel then
        -- A button can still be travelling through BattleInputLayer after
        -- its release step. Do not start a second attack in that interval.
        self.pending={frame=self.frame,right=me.facing_right,style=me.style}
    end
    local row=output(relative,q.topic,q.command,q.reason)
    row.profile_id=q.profile_id
    return row
end
function P:start(plan,topic,command,reason,me,topics,profile_id)
    if not Executor.validate(plan)then return nil end
    local total=0
    for _,step in ipairs(plan.steps)do total=total+step.frames end
    if total>120 then return nil end
    self.chain=nil
    self.sequence={plan=plan,index=1,elapsed=0,topic=topic,command=command,reason=reason,facing=me.facing_right,
        profile_id=profile_id,cancel=not Observer.free(me)}
    self.last_attack=self.frame;self.contact=nil;self.hit_frame=nil
    return self:next_step(me,topics)
end
function P:attack(command,topic,reason,me,topics)
    if not command or not enabled(topics,topic)then return nil end
    local plan=type(command[1])=='number'and {steps={{relative_mask=command[1],frames=1},{relative_mask=0,frames=1}}}
        or Commands.classic(command[1])
    return self:start(plan,topic,command[2],reason,me,topics)
end
-- Measured on build 26450656 in offline 1v1 against the classic level-8 CPU.
-- Input sampled at T appears on the player at T+3. The training trace starts
-- at trigger+1, so only two additional frames count against its timing slack.
local function calibrated(s,side,me,other)
    local c=s.context
    return c and c.mode==3 and c.network_battle==false and c.cpu_level==7 and side==1
        and me.character==32 and me.style=='modern' and other.character==10 and other.style=='classic'
        and s.build_label==build
end
-- Discrete reach observations only (session-20261222-d2, dual-timing-review).
-- The second points are original CPU observations, not interpolated ranges.
-- The same T state produced hits and blocks. Never assign a verified profile.
local function moved(p,old,dx)
    return old and old.hitstun==0 and old.hitstop==0 and old.blockstun==0 and old.facing_right==p.facing_right and old.y==0 and p.y==0
        and (p.previous_x==nil or p.previous_x==old.x)
        and (p.previous_y==nil or p.previous_y==0)
        and math.abs((p.x-old.x)*(p.facing_right and 1 or -1)-dx)<.000001
end
local function crouched(p,old)
    return p.action_id==5 and p.state_name=='SIT' and p.action_frame==4
        and p.input_relative==10 and moved(p,old,0)
        and old.action_id==5 and old.state_name=='SITD' and old.action_frame==3 and old.input_relative==10
end
local function walking(p,old,frame)
    return p.action_id==9 and p.state_name=='WALK' and p.action_frame==frame
        and p.input_relative==4 and moved(p,old,.047)
        and old.action_id==9 and old.state_name=='WALK' and old.action_frame==frame-1 and old.input_relative==4
end
local function movement(me,other,old_me,old_other,d)
    if not Observer.free(other) or other.facing_right~=not me.facing_right then return end
    local native=me.previous_x~=nil or me.previous_y~=nil or other.previous_x~=nil or other.previous_y~=nil
    if native and (me.previous_x==nil or me.previous_y==nil or other.previous_x==nil or other.previous_y==nil) then return end
    if crouched(me,old_me) then
        if walking(other,old_other,2)
            and (math.abs(d-1.378551)<.000001 or math.abs(d-1.3728006)<.000001)then
            return modern.medium,'ken-walk-fwd'
        end
        if other.action_id==13 and other.state_name=='WALK' and other.action_frame==0
            and other.input_relative==8 and moved(other,old_other,-.008)
            and (old_other.action_id==1 or old_other.action_id==2) and old_other.state_name=='FOOTWORK'
            and old_other.input_relative==0 and math.abs(d-1.351301)<.000001 then
            return modern.medium,'ken-walk-back'
        end
    elseif walking(me,old_me,1) and crouched(other,old_other)
        and (math.abs(d-1.9896007)<.000001 or math.abs(d-1.9751149)<.000001)then
        return modern.heavy,'ken-walk-heavy'
    end
end
local function forward_safe(s,side,me,other,old_other,d)
    return calibrated(s,side,me,other) and d>2.5 and me.y==0 and other.y==0
        and other.facing_right==not me.facing_right
        and (Observer.free(other) and (other.state_name=='FOOTWORK' or other.state_name=='STAND' or other.state_name=='SIT')
            or other.action_id==5 and other.state_name=='SITD'
            and other.hitstop==0 and other.hitstun==0 and other.blockstun==0)
        and (other.input_relative==0 or other.input_relative==10)
        and (other.previous_x==nil or other.previous_x==other.x)
        and (other.previous_y==nil or other.previous_y==other.y)
        and (old_other and old_other.x==other.x and old_other.y==other.y
            and old_other.facing_right==other.facing_right or not old_other and other.previous_x==other.x)
        and s.objects and s.objects.known==true and s.objects.count==0
end
local function fits_window(f,s,side,me,other)
    if f.window_frames==nil then return true end
    return calibrated(s,side,me,other) and U.finite(f.slack_frames) and f.slack_frames>2
end
local function point_matches(s,side,point,me,other)
    local b=type(point)=='table'and point._binding
    return b and point.side==side and point.frame==s.frame and b.frame==s.frame
        and b.battle_instance==s.battle_instance and b.segment_key==s.segment_key and b.round==s.round
        and b.build==s.build_label and b.mode==(s.context and s.context.mode)
        and b.own_character==me.character and b.own_style==me.style
        and b.opponent_character==other.character and b.opponent_style==other.style
        and b.opponent_action==other.action_id and b.opponent_action_frame==other.action_frame
end
function P:verified(s,side,topics,point,me,other)
    if not point_matches(s,side,point,me,other)or not enabled(topics,point.topic)then return nil end
    if not Observer.free(me)and not(point.topic=='confirm'and point.cancel_source and me.hitstun==0 and me.blockstun==0)then return nil end
    if type(point.options)~='table'or #point.options~=1 then return nil end
    local option=point.options[1]
    if option then
        local f,p=option.feasibility,option.plan
        if f and f.applicable==true and f.runtime_verified==true and p and p.runtime_verified==true
            and p.build==s.build_label and p.character==me.character and p.style==me.style then
            if not fits_window(f,s,side,me,other) then
                point.reason=calibrated(s,side,me,other) and 'insufficient_input_slack' or 'uncalibrated_delay'
                return nil
            end
            local decision=self:start(p,point.topic,option.command or option.title or '本机方案','当前条件匹配本机输入方案',me,topics,f.profile_id)
            if decision then return decision end
        end
    end
end
-- Other roster members use basic ordinary-attack candidates. No special,
-- cancel or distance rule from Ingrid is applicable to these rows.
local function normal_scene(s,me,other)
    if me.y~=0 or other.facing_right~=not me.facing_right or not Normals.known(other.character)
        or (other.style~='modern' and other.style~='classic') or other.hitstop~=0
        or other.blockstun~=0 or not U.finite(other.hitstun) or other.hitstun<0
        or (other.hitstun>0 and other.state_name~='DAMAGE') or not other.state_name
        or not s.objects or s.objects.known~=true or s.objects.count~=0 then
        return false
    end
    return true
end
function P:roster_normal(s,side,topics,point,me,other,rows,descending,incoming)
    local airborne=other.y>0.08
    if not normal_scene(s,me,other) then return guard('当前场面证据不足，保持防守',airborne)end
    local topic,command,reason,ranked,unused,advance
    if airborne then
        local jumping=type(other.state_name)=='string' and other.state_name:match('^JUMP')
        if enabled(topics,'air') and descending and (jumping or other.state_name=='ATCK')
            and other.hitstun==0 and other.blockstun==0 then
            command,unused,advance,ranked=Normals.select(rows,me,other,8,'air')
            topic,reason='air','对手正在下降，普通技对空候选'
        end
    elseif U.finite(other.hitstun) and other.hitstun>0 then
        if self.hit_frame and s.frame-self.hit_frame<=45 and enabled(topics,'confirm')then topic='confirm'
        elseif enabled(topics,'pressure')then topic='pressure'end
        if topic then
            command,unused,advance,ranked=Normals.select(rows,me,other,other.hitstun-3,'confirm')
            reason='观察到对方受击硬直，后续普通技候选'
        end
    elseif incoming then
        local geometry=point and point.geometry
        if enabled(topics,'whiff') and point_matches(s,side,point,me,other) and point.topic=='whiff'
            and geometry and geometry.basis=='all_source_active_frames_observed' and geometry.overlap==false
            and geometry.contact_observed==false and U.finite(geometry.active_samples) and geometry.active_samples>0 then
            command=Normals.select(rows,me,other,Chain.window(other,'whiff',remaining(other)-3))
            topic,reason='whiff','有效帧已观察分离，普通技截收招候选'
        end
    elseif Observer.free(other)then
        local candidate,startup
        candidate,startup,advance,ranked=Normals.select(rows,me,other,nil,'ground')
        if candidate and enabled(topics,'pressure') and startup<=6 then
            command,topic,reason=candidate,'pressure','近身快速普通技候选'
        elseif candidate and enabled(topics,'spacing')then
            command,topic,reason=candidate,'spacing','当前受击框与普通技资料相交候选'
        elseif advance and (enabled(topics,'spacing') or enabled(topics,'dash'))then
            return output(4,enabled(topics,'spacing')and'spacing'or'dash','前走','缩短当前攻击距离')
        end
    end
    if not command then return guard('等待已启用的普通技条件',airborne)end
    reason=reason..(me.style=='classic' and '，经典训练映射' or command.measured and '，现代训练映射' or '，现代按键参考待实测')
    if ranked then reason=reason..'，同速按排位样本排序' end
    local first=self:start({steps={{relative_mask=command[1],frames=2},{relative_mask=0,frames=1}}},
        topic,command[2],reason,me,topics)
    if first then
        self.sequence.normal=true
        if not incoming and not airborne and other.hitstun==0 and enabled(topics,'confirm') then
            self.chain=Chain.attach(me,command[1],topic,s.frame,topics)
        end
    end
    return first
end
function P:choose(s,side,topics,point,me,other,old_me,old_other)
    local d=math.abs(other.x-me.x)
    local airborne=other.y>0.08
    local descending=old_other and other.y<old_other.y
    local incoming=other.state_name=='ATCK'or other.state_name=='SPECIAL'or other.state_name=='SUPER'
    local faced=other.x==me.x or me.facing_right==(other.x>me.x)
    local known=me.character==32
    local moves=known and (me.style=='modern'and modern or me.style=='classic'and classic)or nil
    local ready=Observer.free(me)
    local forward=self.forward_pending
    self.forward_pending=nil
    if me.state_name=='ATCK'and me.action_id==618 then
        if old_me and(old_me.action_id~=618 or old_me.state_name~='ATCK'
            or U.finite(old_me.action_frame)and U.finite(me.action_frame)and me.action_frame<old_me.action_frame)then
            self.heavy_start=s.frame
        end
    else self.heavy_start=nil end
    local contact=Contact.classify(other,old_other)
    local received=Contact.classify(me,old_me)
    -- Each facing was measured twice. Only enter on the first catch frame.
    if calibrated(s,side,me,other) and enabled(topics,'pressure') and old_other
        -- Catch entry looks identical after 635, but two +3/+4 presses
        -- failed after that startup. Require the preceding crouch guard.
        and old_me and old_me.action_id==5 and (old_me.state_name=='SITD' or old_me.state_name=='SIT')
        and old_me.input_relative==10 and old_me.hitstun==0 and old_me.blockstun==0 and old_me.hitstop==0
        and old_me.facing_right==me.facing_right and old_other.facing_right==other.facing_right
        and old_other.action_id==715 and old_other.action_frame==3
        and me.action_id==721 and me.state_name=='HOLD' and me.action_frame==0 and me.hitstop==6
        and other.action_id==720 and other.state_name=='CATCH' and other.action_frame==0 and other.hitstop==6
        and other.facing_right==not me.facing_right and me.hitstun==0 and me.blockstun==0
        and me.input_relative==10 then
        self.pending=nil
        local source=me.facing_right and 'throw-tech-3b9b78556eec-65df6bec74e8'
            or 'throw-tech-e282b922e360-cb6d65bef273'
        return self:start({steps={{relative_mask=144,frames=2},{relative_mask=0,frames=1}}},
            'pressure','弱 + 中','肯普通投已抓住，按实测时机拆投',me,topics,source)
    end
    if received=='hit'or me.hitstun~=0 or me.blockstun~=0 or not faced then
        self.chain=nil;self.pending=nil;self.sequence=nil;self.hit_frame=nil;return guard('受击、防御硬直或转向，保持防守',airborne)
    end
    local pending=self.pending
    if pending and (not ready or pending.right~=me.facing_right or pending.style~=me.style
        or s.frame-pending.frame>=(me.style=='modern' and 3 or 2))then self.pending=nil end
    if contact and self.last_attack and s.frame-self.last_attack<=120 and me.state_name=='ATCK'then
        self.contact=Contact.merge(self.contact,contact)
        if contact=='hit'then self.hit_frame=s.frame elseif contact~='hit'then self.hit_frame=nil end
    end
    if self.chain then
        local follow=Chain.tick(self,s,me,other,old_other,contact,topics)
        if follow then return follow end
    end
    if self.sequence and self.sequence.chain and not Chain.valid_step(self.sequence.chain,me,other,topics,s) then
        self.sequence=nil
        return guard('连段条件变化，停止续招',airborne)
    end
    -- A verified cancel can begin during hitstop, at the exact sampled frame.
    if point and point.cancel_source and not self.sequence then
        local exact=self:verified(s,side,topics,point,me,other)
        if exact then return exact end
    end
    if self.sequence and self.sequence.normal and self.sequence.index==1
        and (not normal_scene(s,me,other) or not Normals.gap(me,other))then
        self.sequence=nil;self.chain=nil
        return guard('当前场面证据不足，保持防守',airborne)
    end
    local step=self:next_step(me,topics)
    if step then return step end
    -- Modern's observed heavy-to-super input is a candidate in a match; the
    -- training cancel trace is much narrower. Require actual hitstun, a
    -- fresh observed action start, and meter, with a reserve when ahead.
    if moves==modern and self.heavy_start and s.frame-self.heavy_start==22
        and self.hit_frame and self.hit_frame>=self.heavy_start and self.contact=='hit'
        and U.finite(other.hitstun)and other.hitstun>0 and U.finite(me.super)and me.super>=10000
        and enabled(topics,'confirm')and enabled(topics,'resource')
        and U.finite(other.hp) and other.hp>0
        and (me.super>=20000 or other.hp<=1520
            or U.finite(me.hp)and me.hp<=2500)then
        return self:start({steps={{relative_mask=modern.super[1],frames=2},{relative_mask=0,frames=1}}},
            'confirm',modern.super[2],'站重击已观察到命中，按资源条件尝试取消',me,topics)
    end
    if not ready then
        -- In the measured match, a forward press after crouch guard is read
        -- back three frames later. Holding it through SITD 0/1 prevents the
        -- next two guard decisions from repeatedly restarting WALK frame 0.
        if forward and not received and not contact and not pending and not self.sequence and not(point and point.cancel_source)
            and forward.right==me.facing_right and enabled(topics,forward.topic)
            and s.frame-forward.frame<3 and me.action_id==5 and me.state_name=='SITD'
            and me.action_frame==s.frame-forward.frame-1 and me.input_relative==10 and me.hitstop==0
            and old_me and old_me.x==me.x and old_me.facing_right==me.facing_right
            and (me.previous_x==nil or me.previous_x==me.x) and (me.previous_y==nil or me.previous_y==me.y)
            and forward_safe(s,side,me,other,old_other,d) then
            self.forward_pending=forward
            return output(4,forward.topic,'前走','缩短当前攻击距离')
        end
        return guard('自身动作未结束，预备防守',airborne)
    end
    if self.pending then return guard('等待上次出招读回',airborne)end
    local exact=self:verified(s,side,topics,point,me,other)
    if exact then return exact end
    -- Require the same attack at guard release, or a complete observed miss.
    -- Subtract the input allowance before comparing the first active frames.
    if incoming and not airborne and other.hitstun==0 and normal_scene(s,me,other)
        and enabled(topics,'confirm') and other.state_name=='ATCK' then
        local topic
        local geometry=point and point.geometry
        if enabled(topics,'punish') and old_me and U.finite(old_me.blockstun) and old_me.blockstun>0
            and old_other and old_other.action_id==other.action_id and other.action_id~=715
            and U.finite(old_other.action_frame) and U.finite(other.action_frame)
            and old_other.action_frame<other.action_frame and other.boxes and other.boxes.complete
            and other.boxes.errors==0 and type(other.boxes.strike)=='table' and #other.boxes.strike==0 then
            topic='punish'
        elseif enabled(topics,'whiff') and point_matches(s,side,point,me,other) and point.topic=='whiff'
            and geometry and geometry.basis=='all_source_active_frames_observed'
            and geometry.overlap==false and geometry.contact_observed==false
            and U.finite(geometry.active_samples) and geometry.active_samples>0 then
            topic='whiff'
        end
        if topic then
            local q=Chain.pick(me,other,Chain.window(other,topic),topics,calibrated(s,side,me,other))
            if q then return Chain.begin(self,q,s,me,topics,topic) end
        end
    end
    local normals=Normals.rows(me,s.build_label)
    if normals then return self:roster_normal(s,side,topics,point,me,other,normals,descending,incoming) end
    local drive=me.drive
    if moves and enabled(topics,'impact')and other.action_id==855 and other.character==10
        and other.state_name=='SPECIAL'and U.finite(other.action_frame)and other.action_frame<=12 and d<2.5
        and U.finite(drive)and drive>=20000 and(not self.last_impact or s.frame-self.last_impact>60)then
        self.last_impact=s.frame
        return self:attack(moves.impact,'impact','观察到肯 DI 起手，保有至少两格斗气，尝试返 DI',me,topics)
    end
    if airborne then
        if moves and enabled(topics,'air')and other.state_name~='DAMAGE' and other.hitstun==0 and descending and d<=1.85 and other.y<1.7 then
            return self:attack(moves.anti,'air','对手正在近身下降，尝试对空',me,topics)
        end
        return guard('对手在空中，站防等待',true)
    end
    if s.objects and s.objects.known==true and U.finite(s.objects.count)and s.objects.count>0 and d>1.6 then
        return guard('场上有物件，谨慎防守')
    end
    if not moves then
        return guard('当前角色或控制方式缺少已核对的输入映射')
    end
    if self.hit_frame and s.frame-self.hit_frame<=45 and U.finite(other.hitstun)and other.hitstun>0 and enabled(topics,'confirm')then
        local follow=d<=1.1 and moves.light or d<=1.65 and moves.medium or d<=1.9 and moves.heavy
        local attempt=self:attack(follow,'confirm','观察到对手命中硬直，尝试后续普通技',me,topics)
        if attempt then return attempt end
    end
    -- When still under pressure, use a short light/medium response only if the
    -- remaining animation or observed stun allows a plausible opening. It is
    -- deliberately an attempt, because total animation is not recovery proof.
    local just_blocked=old_me and U.finite(old_me.blockstun)and old_me.blockstun>0
    if incoming and d<=2.5 then
        if d<=1.25 and just_blocked and Chain.window(other,'punish',remaining(other)-3)>=5 and enabled(topics,'punish')then
            -- CPU capture 1797934356373 R1 2603. Catch starts at T+2,
            -- before the measured modern response at T+3.
            if calibrated(s,side,me,other) and other.action_id==715 and other.state_name=='ATCK'
                and other.action_frame==4 and old_other and old_other.action_id==715 and old_other.action_frame==3
                and old_me.action_id==182 and old_me.state_name=='DEF' and old_me.blockstun==1
                and me.action_id==182 and me.state_name=='SIT' then
                return guard('对手已起投，不再反击')
            end
            return self:attack(moves.light,'punish','防御已结束，对手仍在动作中，尝试快速反击',me,topics)
        end
        -- Ken 982 is still approaching at frame 18. Animation length alone
        -- cannot establish that an attack has already missed.
        local geometry=point and point.geometry
        if other.state_name=='ATCK' and d<=1.65 and Chain.window(other,'whiff',remaining(other)-3)>=13
            and enabled(topics,'whiff') and point_matches(s,side,point,me,other)
            and point.topic=='whiff' and geometry and geometry.basis=='all_source_active_frames_observed'
            and geometry.overlap==false and geometry.contact_observed==false
            and U.finite(geometry.active_samples) and geometry.active_samples>0
            and s.objects and s.objects.known==true and s.objects.count==0 then
            return self:attack(moves.medium,'whiff','有效帧内未观察到接触，尝试截收招',me,topics)
        end
        return guard('对手正在出招，优先防守')
    end
    if U.finite(other.hitstun)and other.hitstun>0 and d<=1.9 and enabled(topics,'pressure')then
        return self:attack(d<=1.25 and moves.light or moves.medium,'pressure','对手仍在受击硬直，尝试续压',me,topics)
    end
    if d>1.98 and d<=2.4 and enabled(topics,'spacing') and Observer.free(other)then
        -- Alternate advancing and longer-range poke. Retreat when ahead;
        -- never retreat indefinitely at a wall or simply because distance is big.
        if U.finite(me.hp)and U.finite(other.hp)and me.hp-other.hp>500
            and (not self.last_retreat or s.frame-self.last_retreat>=90)then
            self.last_retreat=s.frame;self.retreat_until=s.frame+8
        end
        if self.retreat_until and s.frame<self.retreat_until then return output(8,'spacing','后走','短时保持生命领先下的间距')end
    end
    -- Two previously issued directions are already in transit at T. If
    -- unknown, use the ordinary policy immediately on the same tick.
    if self.queued_mask and self.queued_mask==me.input_relative and not contact and not received
        and calibrated(s,side,me,other) and enabled(topics,'spacing')
        and s.objects and s.objects.known==true and s.objects.count==0 then
        local command,id=movement(me,other,old_me,old_other,d)
        if command then
            local row=self:attack(command,'spacing','移动距离已实测，尝试普通技',me,topics)
            if row then row.motion_id=id;return row end
        end
    end
    -- Start the ordinary five-frame guard during knockdown, not on wake-up.
    local close=d<=1.2 and enabled(topics,'pressure')
    if close then
        if not self.last_guard or s.frame-self.last_guard>=75 then
            self.last_guard=s.frame;self.guard_until=s.frame+5
        end
        if s.frame<self.guard_until then return guard('近身短时防守，防止持续抢招')end
    end
    -- Observed Ken knockdowns go 238 -> 330 -> 340/344. Early normals
    -- whiffed. All 20 get-ups ended after frame 29; the earliest recorded
    -- contact-producing inputs were issued on 21 (heavy) and 24 (light).
    -- Keep verified responses and hitstun follow-ups above this fallback.
    if d<=1.98 and calibrated(s,side,me,other) and other.hitstun==0
        and other.hitstop==0 and other.blockstun==0 and U.finite(other.action_frame)
        and other.action_frame>=0 and (
            other.state_name=='DAMAGE' and (other.action_id==238 or other.action_id==330)
            or other.state_name=='GETUP' and (other.action_id==340 or other.action_id==344)
                and other.action_frame<(close and 24 or 21))then
        return guard('对手倒地，等待起身时机')
    end
    if close then
        return self:attack(moves.light,'pressure','近身轻攻击候选',me,topics)
    end
    if d<=1.7 and enabled(topics,'spacing')then
        return self:attack(moves.medium,'spacing','保守中距离普通技候选',me,topics)
    end
    if d<=1.98 and enabled(topics,'spacing')then
        return self:attack(moves.heavy,'spacing','站重攻击距离候选',me,topics)
    end
    if d<=2.4 and enabled(topics,'spacing')and Observer.free(other)then
        -- Against sustained forward walk, all 7 observed 663 starts transitioned
        -- to DAMAGE before contact. Never extend this to a retreat or an
        -- explicitly verified response. Use native displacement on entry.
        local before=other.previous_x or old_other and old_other.x
        if calibrated(s,side,me,other) and other.action_id==9 and other.state_name=='WALK'
            and other.facing_right==not me.facing_right and U.finite(before)
            and U.finite(other.action_frame) and other.action_frame>=1
            and math.abs((other.x-before)*(me.facing_right and 1 or -1)+.047)<.00001
            and (not old_other or old_other.action_id==9 and old_other.state_name=='WALK'
                and old_other.facing_right==other.facing_right) then
            return guard('对手正在接近，先防守')
        end
        return self:attack(moves.long,'spacing','较远距离前重攻击候选',me,topics)
    end
    if d>2.5 and enabled(topics,'projectile')and not incoming
        and(not self.last_shot or s.frame-self.last_shot>=105)then
        self.last_shot=s.frame
        return self:attack(moves.shot,'projectile','远距离尝试飞行道具',me,topics)
    end
    if enabled(topics,'spacing')or enabled(topics,'dash')then
        local topic=enabled(topics,'spacing')and'spacing'or'dash'
        if me.input_relative==10 and not received and not contact and forward_safe(s,side,me,other,old_other,d) then
            if forward and forward.right==me.facing_right and forward.topic==topic and s.frame-forward.frame<3 then
                self.forward_pending=forward
            elseif not forward and (not self.cached or self.cached.relative_mask~=4)then
                self.forward_pending={frame=s.frame,right=me.facing_right,topic=topic}
            end
        end
        return output(4,topic,'前走','缩短当前攻击距离')
    end
    return guard('等待已启用的攻击条件')
end
function P:decide(s,side,topics,point,hint_only)
    if type(s)~='table'or s.paused or not U.finite(s.frame)or(side~=1 and side~=2)or type(s.players)~='table'then self:reset();return nil end
    local me,other=s.players[side],s.players[3-side]
    if type(me)~='table'or type(other)~='table'or not U.finite(me.x)or not U.finite(other.x)or not U.finite(me.y)or not U.finite(other.y)
        or type(me.facing_right)~='boolean'then self:reset();return nil end
    local id=table.concat({tostring(s.battle_instance),tostring(s.segment_key),tostring(s.round),tostring(s.build_label),
        side,tostring(me.character),tostring(me.style),tostring(other.character),tostring(other.style)},':')
    if id==self.binding and self.frame==s.frame then return self.cached end
    if id~=self.binding or not self.frame or s.frame~=self.frame+1 then self:reset()end
    local old_me,old_other=self.me,self.other
    self.binding=id;self.frame=s.frame;self.me=snapshot(me);self.other=snapshot(other)
    local previous=self.cached
    self.cached=self:choose(s,side,topics,point,me,other,old_me,old_other)
    self.queued_mask=not hint_only and previous and self.cached and old_me and old_me.facing_right==me.facing_right
        and previous.relative_mask==self.cached.relative_mask and self.cached.relative_mask or nil
    return self.cached
end
return M
