-- Offline, deterministic coaching rules. No SDK calls, input writes or network.
local M = {}
local Contact=require("FootworkCoach/contact")
local Engine = {}
Engine.__index = Engine

local function number(x)
    return type(x) == "number" and x == x and math.abs(x) < math.huge
end
local function copy(t)
    if type(t) ~= "table" then return t end
    local out = {}
    for k, v in pairs(t) do out[k] = copy(v) end
    return out
end
local function sign(x) return x >= 0 and 1 or -1 end
local function has(list, x)
    for _, v in ipairs(list or {}) do if v == x then return true end end
    return false
end

-- Both render and analysis call this with freshly read context. Never infer
-- training from a cached singleton, a user override or an absent network mode.
function M.allowed(c)
    if type(c) ~= "table" then return false, "context_missing" end
    if c.network_checked ~= true then return false, "network_unknown" end
    if c.network_battle ~= false then return false, "network_battle" end
    if c.mode == 2 and c.training_verified == true then return true, "training" end
    if c.mode == 24 and c.replay_verified == true then return true, "replay" end
    return false, "mode_not_allowed"
end

-- Read-only recommendations do not grant access to training operations.
function M.can_advise(c)
    return M.allowed(c) or require('FootworkCoach/match_context').valid(c)
end

function M.new(config)
    return setmetatable({config = config or {}, events = {}, stats = {},
        serial = 0, segment = 0, status = "waiting", cooldown = {}}, Engine)
end
function Engine:clear_pending(reason)
    self.prev, self.moves, self.trial, self.confirm = nil, {}, nil, nil
    self.whiff, self.block, self.reclaim, self.cue = nil, nil, nil, nil
    self.cooldown = {}
    self.status = reason or "reset"
    self.segment = self.segment + 1
end
function Engine:reset_stats()
    self.events, self.stats, self.serial = {}, {}, 0
    self:clear_pending("reset")
end
function Engine:emit(code, text, frame, details, priority, score)
    local last = self.cooldown[code]
    if last and frame - last < (self.config.cooldown_frames or 45) then return end
    self.cooldown[code] = frame
    self.serial = self.serial + 1
    local e = {id = self.serial, code = code, text = text, frame = frame,
        segment = self.segment, side = self.config.side or 1, module = self.config.module,
        source_frame = self.source_frame, round = self.round, segment_key = self.source_segment,
        details = details or {}, priority = priority or 1, score = score or "observation"}
    self.events[#self.events + 1] = e
    if #self.events > (self.config.max_events or 500) then table.remove(self.events, 1) end
    self.stats[code] = (self.stats[code] or 0) + 1
    if not self.cue or self.cue.until_frame < frame or e.priority >= self.cue.priority then
        self.cue = {text = text, code = code, priority = e.priority,
            until_frame = frame + (self.config.cue_frames or 75), event = e}
    end
    return e
end

function Engine:profile(p)
    if not p or not p.character then return nil end
    local build = self.config.build_label
    if not build or build == "" or build == "unverified" then return nil end
    local key = table.concat({build, tostring(p.character), tostring(p.style), tostring(p.action_id)}, ":")
    local v = (self.config.moves or {})[key]
    if type(v) ~= "table" or v.verified ~= true then return nil end
    if v.build_label ~= build or v.style ~= p.style then return nil end
    return v
end
function Engine:range(s)
    local r = (self.config.ranges or {})[s.matchup_key or ""]
    if type(r) ~= "table" or r.verified ~= true then return nil end
    if not number(r.own) or not number(r.opponent) or r.own <= 0 or r.opponent <= 0 then return nil end
    return r
end
local function free(p)
    return p and p.hitstun == 0 and p.blockstun == 0 and p.hitstop == 0
        and p.y <= 0.08
end
function Engine:actionable(p)
    -- Zero hitstun is NOT proof that an attack's startup/recovery can act.
    -- This prototype only starts new response drills from calibrated idle/walk.
    local profile = self:profile(p)
    return free(p) and profile and has({"idle", "walk"}, profile.kind) or false
end
local contact=Contact.classify
local function attack(profile)
    return profile and has({"poke", "check", "anti_air", "special", "di", "throw", "sweep", "combo",
        "confirm_starter", "unsafe_ender", "hit_ender"}, profile.kind)
end
local function changed(p, old)
    if not old then return false end
    return p.action_id ~= old.action_id or
        (number(p.action_frame) and number(old.action_frame) and p.action_frame < old.action_frame)
end
local function recovery(p, profile)
    if not profile or profile.uncancelable ~= true or not number(profile.active_end) then return nil end
    if not number(p.action_frame) or not number(p.action_total) then return nil end
    if p.action_frame <= profile.active_end or p.action_frame >= p.action_total then return nil end
    return p.action_total - p.action_frame
end

function Engine:begin_trial(kind, frame, expected, window)
    if self.trial then return end
    self.trial = {kind = kind, start = frame, expected = expected, window = window,
        responded = false, own_contact = false, opponent_contact = false}
    local labels = {anti_air = "对方离地：准备对空", di = "DI 已启动：练习返 DI",
        rush = "对方前冲：准备截停", dash = "对方前冲：准备截停"}
    self:emit(kind .. "_cue", labels[kind] or kind, frame,
        {origin = "current_visible_action", metric = "action_start_interval"}, 3)
end
function Engine:end_trial(frame, reason)
    local t = self.trial
    if not t then return end
    local observed = t.own_contact and t.opponent_contact and "trade" or
        (t.own_contact and "was_hit" or (t.opponent_contact and "opponent_hit" or "unknown"))
    self:emit(t.kind .. "_result", t.responded and "已做出对应动作；查看命中结果" or "本次没有观察到对应动作",
        frame, {kind = t.kind, action_interval_frames = t.latency,
            response = t.responded and "observed" or "not_observed",
            outcome = observed, end_reason = reason,
            measurement = "从动作触发到角色响应动作开始，不等于人的纯反应时间"}, 1,
        t.responded and "response_observed" or "unanswered")
    self.trial = nil
end

function Engine:footwork(s, me, opp, oldme, oldopp, r, distance, frame)
    if not r or not free(me) or not free(opp) or not free(oldme) or not free(oldopp) then return end
    -- Only calibrated locomotion counts. Hit pushback / recoil / dash / moving
    -- attacks never become walking mistakes merely because X changed.
    local mp = self:profile(me)
    local op = self:profile(opp)
    local toward = (me.x - oldme.x) * sign(opp.x - me.x)
    local opp_toward = (opp.x - oldopp.x) * sign(me.x - opp.x)
    local band = r.band or 0.45
    if mp and mp.kind == "walk" and toward < -0.001 then
        if distance > r.opponent + band then
            self:emit("retreat_stop", "已退到这招射程外：练习停步，别继续让地", frame,
                {distance = distance, calibrated_reach = r.opponent}, 2)
        end
    end
    if mp and mp.kind == "walk" and toward > 0.001 then
        if distance <= r.opponent + (r.margin or 0.12) then
            self:emit("approach_brake", "接近记录招式的射程：先停一下，观察再按", frame,
                {distance = distance, calibrated_reach = r.opponent}, 2)
        end
    end
    if self.reclaim and frame <= self.reclaim.until_frame then
        if mp and mp.kind == "walk" and toward > 0.001 then
            self.reclaim.took_space = true
            self:emit("reclaim_space", "收回了一点空间；到位后再停住", frame,
                {distance = distance}, 1, "drill_target_observed")
        end
    end
    if op and op.kind == "walk" and opp_toward < -0.001 and mp and mp.kind == "walk" and toward > 0.001 then
        self:emit("follow_without_button", "对方后退：可以跟进，不必立刻出招", frame, {}, 1)
    end
end

function Engine:update(s)
    local allowed, ctx = M.allowed(s and s.context)
    if not allowed then self:clear_pending(ctx); return {active = false, reason = ctx} end
    if s.paused ~= false then self:clear_pending("paused_or_unknown"); return {active = false, reason = self.status} end
    local side = self.config.side == 2 and 2 or 1
    local me, opp = s.players and s.players[side], s.players and s.players[3 - side]
    if not number(s.frame) or not me or not opp or not number(me.x) or not number(opp.x)
        or not number(me.y) or not number(opp.y) then
        self:clear_pending("snapshot_incomplete"); return {active = false, reason = self.status}
    end
    local frame = s.frame
    local signature = table.concat({tostring(s.segment_key), tostring(side), tostring(me.character),
        tostring(opp.character), tostring(ctx), tostring(me.style), tostring(opp.style),
        tostring(self.config.module), tostring(self.config.build_label), tostring(self.config.revision)}, ":")
    if self.signature ~= signature then self:clear_pending("new_segment"); self.signature = signature end
    if self.prev and frame == self.prev.frame then return {active = true, duplicate = true, cue = self.cue} end
    if self.prev and frame ~= self.prev.frame + 1 then self:clear_pending("seek_or_frame_gap") end
    self.status = ctx
    self.source_frame, self.round, self.source_segment = s.source_frame, s.round, s.segment_key
    local old = self.prev
    local oldme = old and old.players[side]
    local oldopp = old and old.players[3 - side]
    local distance = math.abs(me.x - opp.x)
    local r = self:range(s)
    local module = self.config.module or "spacing"
    local mp, op = self:profile(me), self:profile(opp)
    local me_start, opp_start = changed(me, oldme), changed(opp, oldopp)
    local got = contact(me, oldme)
    local dealt = contact(opp, oldopp)
    local me_move, opp_move = self.moves and self.moves[side], self.moves and self.moves[3 - side]
    self.moves = self.moves or {}

    if old then
        -- A contact observed on the transition frame belongs to the action
        -- already in flight, not automatically to the new idle/hit animation.
        if me_move and dealt then me_move.contact = dealt end
        if opp_move and got then opp_move.contact = got end
        for _, index in ipairs({side, 3 - side}) do
            local p = s.players[index]
            local previous = old.players[index]
            local profile = self:profile(p)
            local started = changed(p, previous)
            local running = self.moves[index]
            if running and (p.hitstun ~= 0 or p.blockstun ~= 0) then running.interrupted = true end
            if started and running then
                local complete = number(previous.action_total) and number(previous.action_frame)
                    and previous.action_frame >= previous.action_total - 1
                local contact_known = number(me.hp) and number(opp.hp) and number(me.hitstun)
                    and number(opp.hitstun) and number(me.blockstun) and number(opp.blockstun)
                if (module == "spacing" or module == "whiff_punish") and complete and contact_known
                    and running.profile.ground_normal and running.profile.projectile ~= true
                    and running.profile.multi_action ~= true and not running.contact
                    and not running.interrupted
                    and running.observed_start and p.hitstun == 0
                    and previous.hitstun == 0 and p.blockstun == 0 and previous.blockstun == 0 then
                    local own = index == side
                    self:emit(own and "own_whiff" or "opponent_whiff",
                        own and "这招没有接触到对手：重新确认距离" or "对方这招没有接触：先停步，再看距离",
                        frame, {action_id = running.id, move = running.profile.name, distance = distance},
                        2)
                    if not own then self.reclaim = {until_frame = frame + 40} end
                end
                self.moves[index] = nil
            end
            if started and attack(profile) then
                self.moves[index] = {id = p.action_id, start = frame,
                    observed_start = number(p.action_frame) and p.action_frame <= 1,
                    profile = copy(profile)}
            end
        end

        if module == "spacing" then self:footwork(s, me, opp, oldme, oldopp, r, distance, frame) end
        if module == "spacing" and me_start and mp and mp.ground_normal and mp.stationary
            and mp.projectile ~= true and r and me.action_id == r.own_action_id
            and distance > r.own + (r.margin or 0.12) then
            self:emit("range_before_button", "出招时已在记录距离外；先确认距离再按", frame,
                {distance = distance, calibrated_reach = r.own, advisory = true}, 2)
        end

        if module == "anti_air" and opp.y > 0.12 and oldopp.y <= 0.12
            and op and op.kind == "jump" and self:actionable(me) and opp.hitstun == 0 then
            self:begin_trial("anti_air", frame, {"anti_air"}, self.config.response_window or 75)
        elseif module == "di" and opp_start and op and op.kind == "di" and self:actionable(me) then
            self:begin_trial("di", frame, {"di"}, self.config.response_window or 75)
        elseif module == "check" and opp_start and op and has({"rush", "dash"}, op.kind) and self:actionable(me) then
            self:begin_trial(op.kind, frame, {"check", "poke"}, self.config.response_window or 75)
        end
        if self.trial then
            local t = self.trial
            if got == "hit" then t.own_contact = true end
            if dealt == "hit" then t.opponent_contact = true end
            if me_start and mp and has(t.expected, mp.kind) and not t.responded then
                t.responded, t.latency = true, frame - t.start
                self:emit(t.kind .. "_response", "对应动作已启动", frame,
                    {action_interval_frames = t.latency, action_id = me.action_id}, 2, "response_observed")
            end
            if frame - t.start >= t.window then self:end_trial(frame, "window_end") end
        end

        if module == "whiff_punish" or module == "punish" then
            if opp_start then self.block = nil; if dealt ~= "hit" then self.whiff = nil end end
            if got == "block" then self.block = {start = frame, action_id = opp.action_id} end
            local remain = recovery(opp, op)
            local running = self.moves[3 - side]
            local no_contact = running and running.observed_start and running.contact == nil
                and free(me) and number(me.hp) and number(opp.hp)
            local eligible = (module == "whiff_punish" and no_contact) or
                (module == "punish" and self.block and self.block.action_id == opp.action_id and me.blockstun == 0)
            local poke = self.config.response_move
            if remain and eligible and self:actionable(me) and r and poke and poke.verified
                and poke.character == me.character and poke.style == me.style
                and poke.build_label == self.config.build_label and poke.action_id == r.own_action_id
                and number(poke.startup) and distance <= r.own
                and remain >= poke.startup then
                self:emit("recovery_window", "已知收招窗口：距离够时练习出手", frame,
                    {remaining_frames = remain, startup = poke.startup, distance = distance,
                        basis = "已校准的不可取消动作", guarantee = false}, 3)
                self.whiff = {until_frame = frame + remain, action_id = opp.action_id, type = module}
            end
            if self.whiff and frame <= self.whiff.until_frame and dealt == "hit" and mp and attack(mp) then
                self:emit("recovery_hit_observed", "窗口内观察到命中；查看这次出手", frame,
                    {type = self.whiff.type, attribution = "时间关联，非读取惩罚判定标志"}, 2, "hit_observed")
                self.whiff = nil
            end
        end

        if module == "confirm" then
            if me_start and mp and mp.kind == "confirm_starter" then
                self.confirm = {start = frame, result = nil}
            end
            if self.confirm and dealt and not self.confirm.result then self.confirm.result = dealt end
            if self.confirm and self.confirm.result == "block" and me_start and mp
                and mp.kind == "unsafe_ender" then
                self:emit("blocked_unsafe_ender", "起手被防后仍接了指定危险收尾", frame,
                    {action_id = me.action_id}, 3, "drill_error")
                self.confirm = nil
            elseif self.confirm and self.confirm.result == "hit" and me_start and mp and mp.kind == "hit_ender" then
                self:emit("hit_confirm_route", "命中后走了指定路线", frame, {}, 2, "drill_target_observed")
                self.confirm = nil
            elseif self.confirm and frame - self.confirm.start > (self.config.confirm_window or 90) then
                self.confirm = nil
            end
        end
        if module == "resource" and number(me.drive) and number(oldme.drive) then
            local ceiling = (self.config.drive_max or {})[tostring(self.config.build_label) .. ":" .. tostring(me.character)]
            if number(ceiling) and ceiling > 0 then
                local low = ceiling * (self.config.drive_warning_fraction or 0.25)
                if me.drive <= low and oldme.drive > low then
                    self:emit("drive_low", "Drive 已到设定警戒线：留意接下来的消耗", frame,
                        {raw = me.drive, maximum = ceiling}, 2)
                end
            end
        end
        if module == "corner" and self.config.stage_bounds and mp and mp.kind == "walk" and free(me) then
            local b = self.config.stage_bounds
            if number(b.left) and number(b.right) and b.left < b.right then
                local toward_edge = (me.x < (b.left + b.right) / 2 and me.x < oldme.x)
                    or (me.x >= (b.left + b.right) / 2 and me.x > oldme.x)
                if toward_edge and math.min(me.x - b.left, b.right - me.x) < (b.warning or 1) then
                    self:emit("corner_space", "退到设定的角落警戒区了", frame, {}, 2)
                end
            end
        end
    end
    self.prev = copy(s)
    if self.cue and self.cue.until_frame < frame then self.cue = nil end
    return {active = true, context = ctx, cue = self.cue, distance = distance,
        calibrated = r ~= nil, trial = self.trial, segment = self.segment}
end

function Engine:export()
    return {schema = 1, side = self.config.side or 1, module = self.config.module,
        status = self.status, events = copy(self.events), counts = copy(self.stats),
        timing_note = "动作启动间隔，非人的纯反应时间。无提示对照组另计；回放仅描述录像中的动作。"}
end
M.copy = copy
return M
