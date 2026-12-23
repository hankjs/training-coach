-- Read-only REFramework adapter. Source references are in THIRD_PARTY_NOTICES.
-- Unsupported fields disable the affected capability; no guessed offsets.
local Core = require("FootworkCoach/core")
local Geometry = require("FootworkCoach/geometry")
local M = {}
local Adapter = {}
Adapter.__index = Adapter

local function n(v)
    if v == nil then return nil end
    local value = tonumber(tostring(v))
    if value then return value end
    local ok, x = pcall(function() return v:get_field("value__") end)
    return ok and tonumber(tostring(x)) or nil
end
local function field(obj, name)
    if obj == nil then error("nil object: " .. name) end
    local td = obj:get_type_definition()
    local descriptor = td and td:get_field(name)
    if not descriptor then error("unsupported field: " .. name) end
    return descriptor:get_data(obj)
end
local function optional(fn)
    local ok, value = pcall(fn)
    if ok then return value end
    return nil
end
local function fixed(value)
    return optional(function() return value.v / 65536 end)
        or optional(function() return tonumber(value:call("ToString()")) end)
        or n(value)
end
local function static(td, name)
    local f = td and td:get_field(name)
    if not f then error("unsupported gBattle." .. name) end
    return f:get_data(nil)
end

function M.new(sdk_api, config)
    return setmetatable({sdk = sdk_api, config = config, tick = 0, epoch = 0,
        capabilities = {}, diagnostics = {}, recent = {{}, {}}, cache_generation=0}, Adapter)
end

-- Native restore/restart can change collision/object state without advancing
-- the observed clock. Only pure Lua heavy data is cached; input is always live.
function Adapter:invalidate(reason)
    self.cache_generation=self.cache_generation+1;self.heavy_cache=nil
    self.diagnostics.cache_invalidated=reason or'native_state_changed'
end

-- Explicit diagnostic opt-in. Normal play performs no clock sampling or trace
-- allocations; cumulative hit/read counters remain available independently.
function Adapter:set_profile(enabled)
    if not enabled then
        if self.profile then self.profile.enabled=false end
        self.profile=nil;return
    end
    self.profile={enabled=true,full_reads=0,light_reads=0,context_reads=0,
        full_cpu_ms=0,light_cpu_ms=0,context_cpu_ms=0,geometry_cpu_ms=0,objects_cpu_ms=0,
        heavy_reads=0,heavy_cache_hits=0}
    self.diagnostics.profile=self.profile
end

function Adapter:context()
    local profile=self.profile;local started=profile and os.clock()
    local c = {network_checked = false, network_battle = true}
    self.battle_desc=nil;self.context_mode=nil
    local ok, err = pcall(function()
        local network = self.sdk.get_managed_singleton("app.network.NetworkManager")
        if not network then error("network manager unavailable") end
        local session = field(network, "<Session>k__BackingField")
        local fg = session and field(session, "<FGBattle>k__BackingField")
        if not fg then
            c.network_checked, c.network_battle = true, false
        else
            local rule = field(fg, "<BattleRule>k__BackingField")
            local mode = rule and n(field(rule, "GameMode"))
            if mode == nil then error("network rule unknown") end
            c.network_mode = mode
            c.network_checked, c.network_battle = true, mode ~= 0
        end
        -- Do not read players, actions or opponents while a battle is active.
        if c.network_battle then return end
        local gui = self.sdk.get_managed_singleton("app.GuiManager")
        local hud = field(gui, "<Hud>k__BackingField")
        local list = field(hud, "mHudManagerList")
        local battle_hud
        for _, entry in pairs(list:get_elements()) do
            if entry and entry:get_type_definition():get_full_name() == "app.BattleHudManager" then
                battle_hud = entry; break
            end
        end
        if not battle_hud then error("battle HUD not present") end
        local desc = field(battle_hud, "<BattleDesc>k__BackingField")
        self.battle_desc=desc
        local rule = field(desc, "Rule")
        c.mode = n(field(rule, "GameMode"))
        self.context_mode=c.mode
        if c.mode == 2 then
            local tm = self.sdk.get_managed_singleton("app.training.TrainingManager")
            c.training_verified = tm ~= nil and field(tm, "_tData") ~= nil
        elseif c.mode == 24 then
            c.replay_verified = true
            if self.replay then
                local side=self.replay:evidence(c)
                if side then c.native_takeover_verified=true;c.takeover_side=side end
            end
        end
    end)
    if not ok then c.error = tostring(err) end
    local allowed, reason = Core.allowed(c)
    c.allowed, c.reason = allowed, reason
    if profile then
        profile.context_reads=profile.context_reads+1
        profile.context_cpu_ms=profile.context_cpu_ms+(os.clock()-started)*1000
    end
    return c
end

local function player(p, sp, index, style)
    local action = p.mpActParam.ActionPart._Engine
    local out = {
        x = p.pos.x.v / 6553600.0, y = p.pos.y.v / 6553600.0,
        action_id = n(action:call("get_ActionID")),
        action_frame = fixed(action:call("get_ActionFrame")),
        action_total = fixed(action:call("get_ActionFrameNum")),
        action_margin = optional(function()return fixed(action:call("get_MarginFrame"))end),
        hp = optional(function() return n(p.vital_new) end),
        drive = optional(function() return n(p.focus_new) end),
        hitstun = optional(function() return n(p.damage_time) end),
        blockstun = optional(function() return n(p.guard_time) end),
        hitstop = optional(function() return n(p.hit_stop) end),
        raw_action_state = optional(function() return n(p.act_st) end),
        input_absolute = optional(function() return n(p.pl_input_new) end),
        input_relative = optional(function() return n(p.pl_sw_new) end),
        facing_right = optional(function() if type(p.rl_dir)=="boolean" then return p.rl_dir end end),
        style = style,
    }
    out.character = optional(function() return n(sp.mPlayerType[index].mValue) end)
        or optional(function() return n(p.CharaID) end)
        or optional(function() return n(p.chara_id) end)
    if not out.action_id then error("action ID unavailable") end
    return out
end

-- Resolve names from the installed game's own enum, not numeric constants from
-- a source dump. Missing metadata remains unknown and cannot end an episode.
function Adapter:state_names()
    if self.enum_states then return self.enum_states end
    self.enum_states={}
    optional(function()
        local td=self.sdk.find_type_definition('nBattle.ACT_ST.ID')
        for _,f in ipairs(td:get_fields())do
            if f:is_static()then local value=n(f:get_data(nil));if value then self.enum_states[value]=f:get_name()end end
        end
    end)
    return self.enum_states
end
function Adapter:decode_style(value)
    if type(value)=='number'then
        local td=self.sdk.find_type_definition('app.EConfigInputType')
        for name,style in pairs({NORMAL='classic',CASUAL='modern'})do
            local f=td and td:get_field(name)
            if f and n(f:get_data(nil))==value then return style end
        end
    elseif value~=nil then
        local label=type(value)=='string'and value or optional(function()return value:call('ToString')end)
        local name=type(label)=='string'and label:lower()or''
        if name=='classic'or name=='normal'then return'classic'
        elseif name=='modern'or name=='casual'then return'modern'end
    end
end
function Adapter:control_style(index,fallback,raw)
    local live=optional(function()
        local fighter=self.battle_desc and self.battle_desc:call('getPlayerFighterDesc',index)
        return fighter and self:decode_style(field(fighter,'CommandType'))
    end)
    if live then return live end
    -- Replays can omit both fighter descriptors. Never borrow training preferences.
    if self.context_mode==24 then
        return optional(function()
            if raw:call('IsInputExtra')~=false then return end
            local easy=raw:call('IsInputEasy')
            if easy==true then return 'modern' end
            if easy==false then return 'classic' end
        end) or 'unknown'
    end
    return optional(function()
        if self.context_mode~=2 then return end
        local tm=self.sdk.get_managed_singleton('app.training.TrainingManager')
        local data=field(field(field(tm,'_tData'),'SelectMenu'),'PlayerDatas')
        local value=field(data[index],'InputType')
        return self:decode_style(value)
    end)or fallback or'unknown'
end
function Adapter:objects(td)
    return optional(function()
        local rows=static(td,'Work').Global_work
        if not rows then return end
        local out={known=true,count=0,source='gBattle.Work.Global_work'};local count=0
        for _,object in pairs(rows)do
            count=count+1;if count>1024 then return end
            if object then
                local owner=object.owner_add
                if owner~=nil and tostring(owner)~='0'then
                    out.count=out.count+1
                end
            end
        end
        return out
    end)or{known=false}
end

local function native_identity(value)
    return optional(function()return tostring(value:get_address())end)
        or(type(value)=='table'and tostring(value)or'unknown')
end
local function heavy_key(self,context,raw_frame,round_no,battle_instance,paused,bits,raw_players,players,object_source)
    local parts={tostring(self.cache_generation),tostring(context.mode),tostring(context.takeover_side),
        tostring(raw_frame),tostring(round_no),tostring(battle_instance),tostring(paused),tostring(bits),
        tostring(self.config.live_lessons),native_identity(self.battle_desc),native_identity(object_source)}
    for i=1,2 do
        parts[#parts+1]=native_identity(raw_players[i])
        parts[#parts+1]=native_identity(optional(function()return raw_players[i].mpActParam.Collision.Infos._items end))
        -- A same-frame action/position/state change invalidates its geometry.
        -- Input masks deliberately stay out: pl_input_sub writes those during
        -- a frame, and a fresh light read must never reuse their old values.
        for _,key in ipairs({'character','style','x','y','action_id','action_frame','raw_action_state',
            'facing_right','hitstun','blockstun','hitstop','hp'})do
            parts[#parts+1]=tostring(players[i][key])
        end
    end
    return table.concat(parts,':')
end
function Adapter:heavy_data(td,key,raw_players)
    local profile=self.profile
    local old=self.heavy_cache
    if old and old.key==key then
        self.diagnostics.heavy_cache_hits=(self.diagnostics.heavy_cache_hits or 0)+1
        if profile then profile.heavy_cache_hits=profile.heavy_cache_hits+1 end
        return old.boxes,old.objects
    end
    self.diagnostics.heavy_reads=(self.diagnostics.heavy_reads or 0)+1
    if profile then profile.heavy_reads=profile.heavy_reads+1 end
    local started=profile and os.clock()
    local boxes={Geometry.read(raw_players[1]),Geometry.read(raw_players[2])}
    if profile then profile.geometry_cpu_ms=profile.geometry_cpu_ms+(os.clock()-started)*1000;started=os.clock()end
    local objects=self.config.live_lessons and self:objects(td)or nil
    if profile then profile.objects_cpu_ms=profile.objects_cpu_ms+(os.clock()-started)*1000 end
    self.heavy_cache={key=key,boxes=boxes,objects=objects}
    return boxes,objects
end
function Adapter:read_snapshot(heavy)
    local context = self:context()
    if not context.allowed then
        self.raw_frame, self.direction, self.last_key = nil, nil, nil
        self.recent = {{}, {}}
        self.heavy_cache=nil
        return {context = context, paused = true}, context.reason
    end
    local ok, result = pcall(function()
        local td = self.sdk.find_type_definition("gBattle")
        local game = static(td, "Game")
        local round = static(td, "Round")
        if n(game.fight_st) ~= 4 then error("round_not_active") end
        local raw_frame, round_no = n(game.stage_timer), n(round.RoundNo)
        if not raw_frame or not round_no then error("simulation_clock_unknown") end
        local sp = static(td, "Player")
        local battle_instance = optional(function()
            local timeline=self.sdk.get_managed_singleton("app.esports.BattleTimeLineManager")
            return field(timeline,"_BattleCore"):get_address()
        end)
        local raw_players={sp.mcPlayer[0],sp.mcPlayer[1]}
        local p1 = player(raw_players[1], sp, 0, self.config.p1_style or "modern")
        local p2 = player(raw_players[2], sp, 1, self.config.p2_style or "classic")
        if self.config.live_lessons then
            p1.style=self:control_style(0,self.config.p1_style,raw_players[1])
            p2.style=self:control_style(1,self.config.p2_style,raw_players[2])
            local names=self:state_names()
            p1.state_name=names[p1.raw_action_state];p2.state_name=names[p2.raw_action_state]
        end
        local team = optional(function() return static(td,"Team") end)
        if team then
            p1.super=optional(function() return n(team.mcTeam[0].mSuperGauge) end)
            p2.super=optional(function() return n(team.mcTeam[1].mSuperGauge) end)
        end
        local pm = self.sdk.get_managed_singleton("app.PauseManager")
        local bit = n(field(pm, "_CurrentPauseTypeBit"))
        if bit == nil then error("pause_state_unknown") end
        local paused = bit ~= 64 and bit ~= 2112
        if context.mode==24 then
            local replay_paused=optional(function()return require("FootworkCoach/replay").controller(self.sdk):call("get_IsPaused")end)
            paused=paused or replay_paused==true
        end
        local objects
        if heavy then
            -- The live match callback exposes both positions in one read.
            -- Keep missing axes unknown. Never treat speed as displacement.
            if context.match_verified==true then
                for i,out in ipairs({p1,p2})do
                    local previous=optional(function()return raw_players[i].pos_old end)
                    if previous then
                        out.previous_x=optional(function()return previous.x.v/6553600.0 end)
                        out.previous_y=optional(function()return previous.y.v/6553600.0 end)
                    end
                end
            end
            local boxes
            local object_source=self.config.live_lessons and optional(function()return static(td,'Work').Global_work end)
            boxes,objects=self:heavy_data(td,heavy_key(self,context,raw_frame,round_no,battle_instance,
                paused,bit,raw_players,{p1,p2},object_source),raw_players)
            p1.boxes,p2.boxes=boxes[1],boxes[2]
        end
        local stage=optional(function()
            local value=n(field(field(self.battle_desc,'Stage'),'StageId'))
            if value and value==value and value>=0 and value<math.huge and value%1==0 then return tostring(value)end
        end)
        local key = table.concat({context.mode, round_no, tostring(p1.character), tostring(p2.character),stage or'unknown_stage'}, ":")
        local delta = self.raw_frame and raw_frame - self.raw_frame or nil
        if key ~= self.last_key or (delta and delta ~= 0 and
            (math.abs(delta) ~= 1 or (self.direction and delta ~= self.direction))) then
            self.epoch = self.epoch + 1
            self.tick, self.direction = 0, nil
        elseif delta and math.abs(delta) == 1 then
            self.direction = self.direction or delta
        end
        if self.raw_frame == nil or delta ~= 0 or key ~= self.last_key then self.tick = self.tick + 1 end
        self.raw_frame, self.last_key = raw_frame, key
        local rec_state = optional(function()
            local tm = self.sdk.get_managed_singleton("app.training.TrainingManager")
            local rec = tm and tm:call("get_RecordFunc")
            local data = rec and field(rec, "_gData")
            return data and n(field(data, "State"))
        end)
        local side = self.config.side == 2 and 2 or 1
        if self.config.side~=1 and self.config.side~=2 and p2.character==32 and p1.character~=32 then side=2 end
        if context.native_takeover_verified then side=context.takeover_side end
        local selected, other = side == 1 and p1 or p2, side == 1 and p2 or p1
        local matchup_key = table.concat({tostring(selected.character), selected.style,
            tostring(other.character), other.style, self.config.build_label or "unverified"}, ":")
        if heavy then self.capabilities = {positions = true, actions = true,
            contacts = p1.hitstun ~= nil and p2.hitstun ~= nil and p1.blockstun ~= nil and p2.blockstun ~= nil,
            health = p1.hp ~= nil and p2.hp ~= nil,
            character_ids = p1.character ~= nil and p2.character ~= nil,
            action_frames = p1.action_frame ~= nil and p2.action_frame ~= nil,
            recording_state = rec_state ~= nil, battle_identity = battle_instance~=nil,
            native_takeover_verified = context.native_takeover_verified==true}
        self.capabilities.input_masks = p1.input_absolute~=nil and p2.input_absolute~=nil
        self.capabilities.facing = p1.facing_right~=nil and p2.facing_right~=nil
        self.capabilities.collision_boxes = p1.boxes~=nil and p2.boxes~=nil
        self.capabilities.stage = stage~=nil
        self.capabilities.control_styles = (p1.style=='classic'or p1.style=='modern')and(p2.style=='classic'or p2.style=='modern')
        end
        return {context = context, frame = self.tick, source_frame = raw_frame,
            clock_direction = self.direction,
            battle_instance = battle_instance, stage=stage,build_label=self.config.build_label,
            objects = objects,
            segment_key = key .. ":" .. self.epoch, round = round_no,
            paused = paused, players = {p1, p2}, matchup_key = matchup_key,
            recording_state = rec_state, recording_playing = rec_state == 5}
    end)
    if not ok then
        self.raw_frame, self.last_key = nil, nil
        self.heavy_cache=nil
        self.capabilities = {}
        self.diagnostics.last_error = tostring(result)
        return {context = context, paused = true}, tostring(result)
    end
    self.diagnostics.last_error = nil
    self.diagnostics.context_mode = context.mode
    self.diagnostics.clock = "gBattle.Game.stage_timer"
    return result
end

function Adapter:profiled_snapshot(heavy)
    local profile=self.profile
    if not profile then return self:read_snapshot(heavy)end
    local started=os.clock();local value,why=self:read_snapshot(heavy)
    local kind=heavy and'full'or'light'
    profile[kind..'_reads']=profile[kind..'_reads']+1
    profile[kind..'_cpu_ms']=profile[kind..'_cpu_ms']+(os.clock()-started)*1000
    return value,why
end
function Adapter:snapshot()return self:profiled_snapshot(true)end
-- Input hooks need fresh native fields, never collision/object traversal. Both
-- entry points share the same clock so light-first/full-next cannot double-step.
function Adapter:input_snapshot()return self:profiled_snapshot(false)end

M.number = n
return M
