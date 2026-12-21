-- Owned pause lease. Native signature is verified in MIT SF6_Tools NativeOptions.
-- Never release a pause that existed before this module acquired it.
local Core=require("FootworkCoach/core")
local U=require("FootworkCoach/util")
local M={};local P={};P.__index=P
function M.new(sdk,adapter)
    return setmetatable({sdk=sdk,adapter=adapter,owners={},status="idle"},P)
end
function P:manager()
    local pm=self.sdk.get_managed_singleton("app.PauseManager")
    if not pm then error("pause_manager_unavailable") end
    local bits=tonumber(tostring(pm:get_field("_CurrentPauseTypeBit")))
    if not U.finite(bits) then error("pause_bits_unknown") end
    return pm,bits
end
function P:replay_api()
    local object=require("FootworkCoach/replay").controller(self.sdk)
    if not object then error("replay_pause_unavailable")end
    local values={}
    local td=self.sdk.find_type_definition("app.esports.ReplayUICtrl.EActiveShortcutType")
    for _,f in ipairs(td:get_fields())do if f:is_static()then values[f:get_name()]=tonumber(tostring(f:get_data(nil)))end end
    if not values.PAUSE_ONLY or not values.PAUSE then error("replay_pause_enum_unavailable")end
    return object,values.PAUSE_ONLY,values.PAUSE
end
function P:replay_confirmed()
    if not self.replay_address then return false end
    local ok,yes=pcall(function()local object=self:replay_api();return object:get_address()==self.replay_address and object:call("get_IsPaused")==true end)
    return ok and yes or false
end
function P:acquire(owner)
    if not Core.allowed(self.adapter:context()) then return false,"mode_disabled" end
    if self.owners[owner] then
        if owner=="practice_launch"then self.resume_replay=true end
        return true
    end
    local ok,reason=pcall(function()
        local pm,bits=self:manager()
        if self.held then
            if pm:get_address()~=self.address or(not U.has(bits,256)and not self:replay_confirmed())then error("pause_lease_lost") end
        else
            if U.has(bits,256) then error("native_menu_already_paused") end
            if not Core.allowed(self.adapter:context()) then error("mode_changed") end
            if self.adapter:context().mode==24 then
                local object,action=self:replay_api()
                local was=object:call("get_IsPaused")
                if type(was)~="boolean"then error("replay_pause_unknown")end
                self.replay_address=object:get_address();self.replay_was_paused=was
                if not was then object:call("pauseOnly",action)end
            end
            pm:call("requestPause",true,8)
            self.held,self.pm,self.address,self.pm_owned=true,pm,pm:get_address(),true
        end
        self.owners[owner]=true
        if owner=="practice_launch"then self.resume_replay=true end
        self.status="requested"
    end)
    if not ok then
        if not self.held and self.replay_address then self:release_all()end
        self.status=tostring(reason);return false,self.status
    end
    return true
end
-- At the end of native takeover restart the game can still own its transition
-- pause. Hold only the replay timeline; never adopt or clear that native bit.
function P:acquire_replay(owner)
    local c=self.adapter:context()
    if not Core.allowed(c)or c.mode~=24 or c.native_takeover_verified~=true then return false,"not_native_takeover"end
    if self.held then return self:acquire(owner)end
    local ok,why=pcall(function()
        local pm=self:manager();local object,action=self:replay_api()
        if object:call("get_IsPauseMenuOpened")~=false or object:call("get_IsDialogOpend")~=false then error("native_pause_menu_open")end
        local was=object:call("get_IsPaused");if type(was)~="boolean"then error("replay_pause_unknown")end
        self.replay_address=object:get_address();self.replay_was_paused=was
        if not was then object:call("pauseOnly",action)end
        self.held,self.pm,self.address,self.pm_owned=true,pm,pm:get_address(),false
        self.owners[owner]=true;self.status="requested"
    end)
    if not ok then
        if not self.held and self.replay_address then self:release_all()end
        self.status=tostring(why);return false,self.status
    end
    return true
end
function P:confirmed()
    if not self.held then return false end
    local ok,yes=pcall(function()
        local pm,bits=self:manager()
        return self.address==pm:get_address() and(U.has(bits,256)or self:replay_confirmed())
    end)
    return ok and yes or false
end
-- The native Training load wrapper can resume battle work while our bit is
-- still set. Reissue only this module's existing kind-8 lease on the identical
-- manager; a true-only request is insufficient on the observed game build.
function P:rearm(owner)
    local dropped,reacquiring=false,false
    local ok,why=pcall(function()
        local c=self.adapter:context()
        if not Core.allowed(c)or c.mode~=2 then error('pause_rearm_mode_disabled')end
        if not self.held or not self.owners[owner]or self.pm_owned~=true then error('pause_rearm_not_owned')end
        local pm,bits=self:manager()
        if pm:get_address()~=self.address or not U.has(bits,256)then error('pause_lease_lost')end
        pm:call('requestPause',false,8);dropped=true;self.pm_owned=false
        -- No yield occurs between the two native requests, but still reject an
        -- object/context replaced by a synchronous native transition.
        c=self.adapter:context()
        local current=self.sdk.get_managed_singleton('app.PauseManager')
        if not Core.allowed(c)or c.mode~=2 or not current or current:get_address()~=self.address then error('pause_rearm_owner_changed')end
        self.pm_owned=true;reacquiring=true
        current:call('requestPause',true,8)
        self.status='rearmed'
    end)
    if not ok then
        if dropped and not reacquiring then self.held,self.pm,self.address,self.pm_owned=false,nil,nil,nil end
        self.status=tostring(why);return false,self.status
    end
    return true
end
function P:external()
    local ok,yes=pcall(function()
        local _,bits=self:manager()
        -- Running bits 64/2112 are not battle-menu ownership.
        return bits~=64 and bits~=2112 and not self:confirmed()
    end)
    return not ok or yes
end
function P:release(owner)
    self.owners[owner]=nil
    if next(self.owners) or not self.held then return true end
    return self:release_all()
end
function P:release_all()
    self.owners={}
    if not self.held and not self.replay_address then self.resume_replay=nil;return true end
    local ok=pcall(function()
        local pm=self.sdk.get_managed_singleton("app.PauseManager")
        -- Only undo this lease, on the same still-live singleton. Do not acquire
        -- a new pause during a mode transition or clear the manager's bitfield.
        if self.pm_owned~=false and pm and pm:get_address()==self.address then pm:call("requestPause",false,8) end
    end)
    if self.replay_address then
        pcall(function()
            local object,_,action=self:replay_api()
            if object:get_address()==self.replay_address and(not self.replay_was_paused or self.resume_replay)then object:call("resume",action)end
        end)
        self.replay_address,self.replay_was_paused,self.resume_replay=nil,nil,nil
    end
    self.held,self.pm,self.address,self.pm_owned=false,nil,nil,nil;self.status=ok and "released" or "release_failed"
    return ok
end
function P:poll()
    if not Core.allowed(self.adapter:context()) then self:release_all();return false end
    if self.held and self.replay_address and not self:replay_confirmed()then
        -- A replay UI transition may resume its timeline while our dialog
        -- still owns the lease. Reassert only on that same local controller.
        local ok=pcall(function()
            local object,action=self:replay_api()
            if object:get_address()~=self.replay_address then error("replay_pause_replaced")end
            object:call("pauseOnly",action)
        end)
        if not ok then self.status="pause_lease_lost";return false end
    end
    if self:confirmed() then self.status="paused";return true end
    return false
end
return M
