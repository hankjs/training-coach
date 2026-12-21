-- Local replay menu bridge. OnDecideItem signature and menu slots are public
-- interface facts documented by SF6-Plugin-Core; no upstream implementation copied.
-- Unknown enum names/getters remain unavailable rather than assuming a player slot.
local Core=require("FootworkCoach/core")
local M={};local R={};R.__index=R
local aliases={HIJACK1P=1,HIJACK2P=2,TAKEOVER1P=1,TAKEOVER2P=2,
    TAKEOVERPLAYER1=1,TAKEOVERPLAYER2=2,STARTBATTLE1P=1,STARTBATTLE2P=2}
local function normalized(s)return tostring(s):upper():gsub("[^A-Z0-9]","")end
local function ctrl(api)
    local gui=api.get_managed_singleton("app.GuiManager")
    local esports=gui:call("get_Esports")
    return esports and esports:call("GetReplayUICtrl")
end
function M.new(api,adapter,thread,pause)
    return setmetatable({sdk=api,adapter=adapter,thread=thread,pause=pause,alive=true,actions={},status="unavailable"},R)
end
function R:install()
    if self.pause then
        pcall(function()
            local td=self.sdk.find_type_definition("app.situation.BattleHijackController")
            local method=td and td:get_method("Update")
            if not method then return end
            self.sdk.hook(method,function(args)
                if not self.alive or not self.pause.held or not self.pause:confirmed()then return end
                local c=self.adapter:context()
                if c.mode~=24 or not Core.allowed(c)or not self:evidence(c)then return end
                local ok,yes=pcall(function()
                    local h=ctrl(self.sdk):call("get_HijackController")
                    return h:get_address()==self.sdk.to_int64(args[2])
                end)
                if ok and yes then return self.sdk.PreHookResult.SKIP_ORIGINAL end
            end,function(rv)return rv end)
            self.timer_pause_hook=true
        end)
    end
    -- Target TDB: the native hijack controller exposes its own player enum.
    -- This avoids treating a generic replay-menu option as a player selector.
    pcall(function()
        local td=self.sdk.find_type_definition("app.situation.BattleHijackController.EHijackType")
        local values={}
        for _,f in ipairs(td:get_fields())do if f:is_static()then
            local side=({Player_1=1,Player_2=2})[f:get_name()]
            if side then values[side]=tonumber(tostring(f:get_data(nil)))end
        end end
        if values[1]~=nil and values[2]~=nil and values[1]~=values[2]then self.hijack_actions=values end
    end)
    pcall(function()
        for _,spec in ipairs({{"app.esports.ReplayUICtrl.EActiveShortcutType","HIJACK","shortcut_action"},{"app.esports.ReplayUICtrl.EState","HIJACK","hijack_state"},{"app.esports.ReplayUICtrl.EState","DIALOG","dialog_state"}})do
            local td=self.sdk.find_type_definition(spec[1])
            for _,f in ipairs(td:get_fields())do if f:is_static()and f:get_name()==spec[2]then self[spec[3]]=tonumber(tostring(f:get_data(nil)))end end
        end
    end)
    local ok,why=pcall(function()
        local td=self.sdk.find_type_definition("app.esports.UIReplayPauseMenu.EReplayFuncType")
        if not td then error("native_replay_enum_unavailable") end
        self.enum={}
        for _,f in ipairs(td:get_fields())do if f:is_static()then
            local name=f:get_name();local good,v=pcall(f.get_data,f,nil);v=tonumber(tostring(v))
            if good and v then
                self.enum[#self.enum+1]={name=name,value=v}
                local side=aliases[normalized(name)]
                if side then
                    if self.actions[side] and self.actions[side].value~=v then error("ambiguous_native_takeover_enum")end
                    self.actions[side]={name=name,value=v}
                end
            end
        end end
        local comp=self.sdk.find_type_definition("app.UIReplayPauseMenuComp")
        local method=comp and comp:get_method("TryGetMenuData")
        if method then self.sdk.hook(method,function(args)
            if not self.alive or not Core.allowed(self.adapter:context()) then return end
            local mode=self.adapter:context().mode
            if mode~=24 then return end
            local good=pcall(function()
                local slot=self.sdk.to_int64(args[3])
                if slot==0 or slot==1 then
                    self.slot=slot;local object=ctrl(self.sdk)
                    self.controller_address=object and object:get_address()
                end
            end)
            if not good then self.slot,self.controller_address=nil,nil end
        end,function(rv)return rv end)end
        self.ready=true;self.status="native_replay_menu_ready"
    end)
    if not ok then self.ready=false;self.status=tostring(why)end
    return self.ready
end
function R:takeover(side)
    if not self.ready then return false,self.status end
    local c=self.adapter:context()
    if not self.alive or not Core.allowed(c) or c.mode~=24 then return false,"not_local_watch_replay" end
    if c.native_takeover_verified then return false,"already_in_native_takeover" end
    if self.hijack_actions and self.hijack_actions[side]~=nil then
        local ok,why=pcall(function()
            local object=ctrl(self.sdk)
            local hijack=object and object:call("get_HijackController")
            if not hijack or not self.shortcut_action or not self.hijack_state or not object:get_type_definition():get_method("openHijack")then error("native_hijack_controller_unavailable")end
            if not Core.allowed(self.adapter:context())then error("mode_changed")end
            -- The replay UI drives setup, countdown, input ownership and exit.
            -- Calling BattleHijackController.Hijack alone does not drive that flow.
            object:call("openHijack",self.shortcut_action)
            self.dialog_seen=nil;self.requested_side=side;self.request_address=object:get_address();self.hijack_address=hijack:get_address();self.ticks=0
            self.status="waiting_native_takeover"
        end)
        if not ok then self.status=tostring(why);return false,self.status end
        return true
    end
    local action=self.actions[side]
    if not action then return false,"native_side_specific_takeover_enum_not_found" end
    local ok,why=pcall(function()
        local object=ctrl(self.sdk)
        if not object then error("native_replay_controller_unavailable")end
        local td=object:get_type_definition()
        if not td:get_method("OnDecideItem")then error("native_replay_decide_unavailable")end
        if not Core.allowed(self.adapter:context())then error("mode_changed")end
        object:call("OnDecideItem",action.value,0,false)
        self.requested_side=side;self.request_address=object:get_address();self.ticks=0
        self.status="waiting_native_takeover"
    end)
    if not ok then self.status=tostring(why);return false,self.status end
    return true
end
function R:evidence(c)
    if not self.alive or not Core.allowed(c)or c.mode~=24 then return nil end
    if self.hijack_actions then
        local ok,side=pcall(function()
            local object=ctrl(self.sdk)
            if not object or object:call("get_IsHijackNow")~=true or not self.hijack_state
                or tonumber(tostring(object:get_field("_State")))~=self.hijack_state then return nil end
            if self.request_address and object:get_address()~=self.request_address then return nil end
            local hijack=object:call("get_HijackController")
            if not hijack or hijack:call("get_IsEnded")~=false then return nil end
            if self.hijack_address and hijack:get_address()~=self.hijack_address then return nil end
            if tonumber(tostring(hijack:call("get__CountDownFrame")))~=0 then return nil end
            local remaining=tonumber(tostring(hijack:call("get__TimeLimitFrame")))
            if not remaining or remaining<=0 or remaining>1800 then return nil end
            local id=tonumber(tostring(hijack:call("get_TargetPlayerId")))
            if id~=0 and id~=1 then return nil end
            if self.requested_side and id+1~=self.requested_side then return nil end
            return id+1
        end)
        return ok and side or nil
    end
    if self.slot~=1 or not self.requested_side then return nil end
    local ok,side=pcall(function()
        local object=ctrl(self.sdk)
        if not object or object:get_address()~=self.controller_address or object:get_address()~=self.request_address then return nil end
        local td=object:get_type_definition()
        -- These are capability probes, not assumed fields. Both live getters
        -- must exist and agree with the menu's Hijack slot and requested side.
        if not td:get_method("get_IsBattle")or not td:get_method("get_HijackPlayerId")then return nil end
        if object:call("get_IsBattle")~=true then return nil end
        local id=tonumber(tostring(object:call("get_HijackPlayerId")))
        if (id==0 or id==1)and id+1==self.requested_side then return id+1 end
    end)
    return ok and side or nil
end
function R:tick()
    if self.status~="waiting_native_takeover"then return self.status end
    local c=self.adapter:context()
    if not Core.allowed(c)then self:reset("mode_changed");return self.status end
    if self.hijack_actions and self.dialog_state then
        local ok,state=pcall(function()return tonumber(tostring(ctrl(self.sdk):get_field("_State")))end)
        if ok and state==self.dialog_state then self.dialog_seen=true;return self.status end
        if ok and self.dialog_seen and state~=self.hijack_state then self:reset("native_takeover_cancelled");return self.status end
    end
    self.ticks=self.ticks+1
    if c.mode==2 or self:evidence(c)then self.status="takeover_observed"
    elseif self.ticks>1200 then self:reset("native_takeover_not_verified")end
    return self.status
end
function R:reset(reason)self.requested_side,self.slot,self.request_address,self.controller_address,self.hijack_address=nil,nil,nil,nil,nil;self.dialog_seen=nil;self.status=reason or"idle"end
function R:shutdown()self.alive=false;self:reset("script_reset")end
M.controller=ctrl
return M
