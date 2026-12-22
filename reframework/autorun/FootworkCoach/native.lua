-- Small independent REFramework bridge. Never loads other Mods or scans conflicts.
-- HID/input hook signatures: MIT SF6_Tools; notices retain the fixed revision.
local Core=require("FootworkCoach/core")
local U=require("FootworkCoach/util")
local Controls=require("FootworkCoach/controls")
local Executor=require("FootworkCoach/executor")
local M={};local N={};N.__index=N
local function try(fn) local ok,v=pcall(fn);if ok then return v end end
function M.new(api,adapter,config,executor,thread_api)
    return setmetatable({sdk=api,adapter=adapter,config=config,executor=executor,device=0,
        diagnostic="未安装输入钩子",alive=true,hook_ready=false,armed=false,thread=thread_api or _G.thread},N)
end
function N:pad(match_adapter)
    if match_adapter then
        if not require('FootworkCoach/match_context').valid(match_adapter:context()) then return nil end
    elseif not Core.allowed(self.adapter:context()) then return nil end
    return try(function()
        local manager=self.sdk.get_native_singleton("via.hid.GamePad")
        local td=self.sdk.find_type_definition("via.hid.GamePad")
        local devices=self.sdk.call_native_func(manager,td,"get_ConnectingDevices")
        local count=devices:call("get_Count")
        if count<=self.device then return nil end
        local pad=devices:call("get_Item",self.device)
        self.pad_object=pad -- identity only; the lesson bridge installs its own HID handoff
        local mask=tonumber(tostring(pad:call("get_Button")))
        local normalized=Controls.normalize(mask);if normalized==nil then return nil end
        return {mask=normalized,raw_mask=mask,device=self.device+1}
    end)
end
function N:buttons_released()
    if not Core.allowed(self.adapter:context()) then return false end
    return try(function()
        local manager=self.sdk.get_native_singleton("via.hid.GamePad")
        local td=self.sdk.find_type_definition("via.hid.GamePad")
        local devices=self.sdk.call_native_func(manager,td,"get_ConnectingDevices")
        local count=devices:call("get_Count")
        if count<1 or count>8 then return false end
        for i=0,count-1 do
            local mask=tonumber(tostring(devices:call("get_Item",i):call("get_Button")))
            if not U.finite(mask)or mask~=0 then return false end
        end
        return true
    end)==true
end
function N:func_binding()
    if not Core.allowed(self.adapter:context()) then return nil end
    return try(function()
        -- Read only the game's native lists. Never swap or save its settings.
        local setting=self.sdk.get_managed_singleton("app.ShortcutSetting")
        local data=setting:call("get_SettingSaveData")
        local list=data:get_field("ItemDataList")
        local result
        for i=0,list:call("get_Count")-1 do
            local item=list:call("get_Item",i)
            if tonumber(tostring(item:get_field("ShortCutType")))==1 then
                if result then return nil end
                local mask=tonumber(tostring(item:get_field("Button")))
                if not U.single(mask) then return nil end
                result={mask=mask,active=item:get_field("IsActive")==true,source="native_shortcut_function_row"}
            end
        end
        return result
    end)
end
function N:disarm(reason) self.armed=false;self.executor:cancel(reason or "disarmed") end
function N:install()
    local good,err=pcall(function()
        local td=self.sdk.find_type_definition("nBattle.cPlayer")
        local method=td and td:get_method("pl_input_sub")
        if not method then error("nBattle.cPlayer.pl_input_sub 不可用") end
        local bridge=self
        -- REFramework hook storage is thread-local and survives nested invocations.
        local storage=self.thread and self.thread.get_hook_storage
        if type(storage)~="function" then error("缺少 thread-local hook storage；不安装写入钩子") end
        self.sdk.hook(method,function(args)
            local h=storage(); h.footwork_target=nil
            if not bridge.alive then return end
            local pad=bridge:pad()
            local chord=pad and U.has(pad.mask,bridge.modifier or 16384)and pad.mask%16~=0
            if chord then bridge.chord_consuming=true end
            if pad and pad.raw_mask==0 then bridge.chord_consuming=false end
            local consume=bridge.chord_consuming==true
            if not bridge.armed and not consume then return end
            if not Executor.writable(bridge.adapter:context()) then bridge:disarm("mode_disabled");return end
            local ok_target=pcall(function()
                local address=bridge.sdk.to_int64(args[2])
                local tdg=bridge.sdk.find_type_definition("gBattle")
                local players=tdg:get_field("Player"):get_data(nil)
                for i=0,1 do
                    local object=players.mcPlayer[i]
                    if object:get_address()==address then h.footwork_target={object=object,side=i+1,consume=consume};break end
                end
            end)
            if not ok_target then bridge:disarm("input_target_unavailable") end
        end,function(retval)
            local h=storage();local target=h.footwork_target;h.footwork_target=nil
            if not target or not bridge.alive or(not bridge.armed and not target.consume)then return retval end
            local good_write,write_error=pcall(function()
                if not Executor.writable(bridge.adapter:context()) then bridge:disarm("mode_disabled");return end
                if target.consume then
                    if bridge.armed then bridge:disarm("human_override")end
                    if Executor.writable(bridge.adapter:context())then
                        target.object:set_field("pl_input_new",0);target.object:set_field("pl_sw_new",0)
                    end
                    return
                end
                local s=bridge.adapter:snapshot()
                local pad=bridge:pad()
                -- Start requires all buttons released. Any subsequent physical input
                -- cancels the demonstration instead of fighting the player.
                if not pad then bridge:disarm("controller_unavailable");return end
                local a,b=bridge.executor:input(s,target.side,U.without(pad.raw_mask or pad.mask or 0,32768)~=0)
                if a==nil then return end
                -- Recheck immediately before the two owned, per-call writes.
                if not Executor.writable(bridge.adapter:context()) then bridge:disarm("mode_changed_before_write");return end
                target.object:set_field("pl_input_new",a)
                target.object:set_field("pl_sw_new",b)
            end)
            if not good_write then bridge.diagnostic=tostring(write_error);bridge:disarm("input_error") end
            return retval
        end)
        self.hook_ready=true;self.diagnostic="输入钩子已安装；仅开始演示时武装"
    end)
    if not good then self.diagnostic=tostring(err);self.hook_ready=false end
    return self.hook_ready
end
function N:arm(side,s,permission,plan)
    if not self.hook_ready or not Executor.writable(self.adapter:context()) then return false,"输入接口不可用" end
    local pad=self:pad()
    if not pad or pad.mask~=0 then return false,"先松开所有手柄按键，再点击开始" end
    local good,reason=self.executor:arm(plan,side,s,permission)
    self.armed=good;return good,reason
end
function N:shutdown() self.alive=false;self:disarm("script_reset") end
return M
