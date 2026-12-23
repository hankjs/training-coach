-- Private native snapshots in Training/takeover, native history in watch replay.
-- Historical origin/training paths were exercised on build 26450656. The
-- arbitrary takeover-point path is capability checked and still needs current
-- in-game acceptance, including VFX and replay input-history readback.
local Core=require("FootworkCoach/core")
local Executor=require("FootworkCoach/executor")
local Session=require("FootworkCoach/session")
local U=require("FootworkCoach/util")
local M={};local R={};R.__index=R
local function same_match(a,b)
    if type(a)~='table'or type(b)~='table'or type(a.context)~='table'or type(b.context)~='table'
        or type(a.players)~='table'or type(b.players)~='table'or a.round~=b.round or a.context.mode~=b.context.mode then return false end
    if a.battle_instance==nil or a.battle_instance~=b.battle_instance then return false end
    for i=1,2 do
        if type(a.players[i])~='table'or type(b.players[i])~='table'
            or a.players[i].character~=b.players[i].character or a.players[i].style~=b.players[i].style then return false end
    end
    return true
end
function M.new(sdk,adapter,pause)
    return setmetatable({sdk=sdk,adapter=adapter,pause=pause,status="idle",ticks=0,anchors={}},R)
end
function R:invalidate_snapshot(reason)
    if type(self.adapter.invalidate)=='function'then self.adapter:invalidate(reason)end
end
function R:training_snapshot_api(s)
    local c=self.adapter:context()
    if not Executor.writable(c)or not s or not Executor.writable(s.context)or c.mode~=s.context.mode then error("not_local_training")end
    local manager=self.sdk.get_managed_singleton("app.training.TrainingManager")
    local core=manager and manager:call("get_BattleCore")
    if not core or core:get_address()~=s.battle_instance then error("training_battle_changed")end
    local values=manager:get_field("_tfFuncs"):call("get_Values")
    local it=values:call("GetEnumerator")
    local found,count=nil,0
    while it:call("MoveNext")do
        count=count+1;if count>64 then error("training_functions_limit")end
        local v=it:call("get_Current")
        if v and v:get_type_definition():get_full_name()=="app.training.tf_OtherSetting"then found=v;break end
    end
    if not found then error("native_training_snapshot_unavailable")end
    return found
end
function R:forget_anchor()
    for _,old in ipairs(self.anchors)do if old.object and old.kind~="native_hijack_origin"and not old.native_owned then
        if self.slot_lease and self.slot_lease.object==old.object then self.slot_lease.dispose_after=true
        else pcall(function()old.object:call("Dispose")end)end
    end end
    self.anchors={};self.native_anchor=nil
end
-- Training owns the fourth slot through its managed LocalStorages array. The
-- first three slots keep their original objects/indices; the temporary slot is
-- not exposed by a custom menu. In particular, dropping Lua anchors or resetting
-- scripts must never Dispose an installed slot that native work may still use.
function R:training_slot(s,create)
    if not s or not s.context or s.context.mode~=2 then error('native_training_slot_wrong_mode')end
    local other=self:training_snapshot_api(s)
    local data=other:call('get_GameData')
    if not data then error('native_training_game_data_unavailable')end
    local array=data:get_field('LocalStorages')
    if not array then error('native_training_storages_unavailable')end
    local count=array:get_size()
    if count~=3 and count~=4 then error('native_training_storages_layout_changed')end
    local original={}
    for index=0,2 do
        local object=array[index]
        if not object then error('native_training_user_slot_unavailable')end
        original[index+1]=object:get_address()
    end
    local slot=count==4 and array[3]or nil
    if count==3 then
        if create~=true then error('native_training_temporary_slot_unavailable')end
        if type(self.sdk.create_managed_array)~='function'or type(self.sdk.create_instance)~='function'then
            error('native_training_temporary_slot_api_unavailable')
        end
        local expanded=self.sdk.create_managed_array('app.training.tf_OtherSetting.LocalSnapShot',4)
        if not expanded then error('native_training_temporary_array_allocation_failed')end
        expanded:add_ref()
        slot=self.sdk.create_instance('app.training.tf_OtherSetting.LocalSnapShot',true)
        if not slot then error('native_training_temporary_slot_allocation_failed')end
        slot:add_ref();slot:call('.ctor(System.Boolean)',true);slot:call('Init()')
        local work=slot:get_field('Work')
        if not work then error('native_snapshot_work_unavailable')end
        work:call('Setup()');slot:set_field('IsSetup',true)
        for index=0,2 do expanded[index]=array[index]end
        expanded[3]=slot
        -- This managed assignment establishes native ownership before any save
        -- or load. Native Training teardown, rather than a Lua stop callback,
        -- is responsible for the installed snapshot's lifetime.
        if not Core.allowed(self.adapter:context())then error('mode_changed')end
        data:set_field('LocalStorages',expanded)
        array=data:get_field('LocalStorages')
        if not array or array:get_size()~=4 then error('native_training_temporary_slot_not_installed')end
    end
    for index=0,2 do
        if not array[index]or array[index]:get_address()~=original[index+1]then error('native_training_user_slot_changed')end
    end
    if not slot or not array[3]or array[3]:get_address()~=slot:get_address()
        or slot:get_field('IsSetup')~=true or not slot:get_field('Work')then error('native_training_temporary_slot_invalid')end
    for _,address in ipairs(original)do if address==slot:get_address()then error('native_training_temporary_slot_aliases_user')end end
    return{other=other,data=data,array=array,object=slot,index=3,native_owned=true,
        battle_instance=s.battle_instance,data_address=data:get_address(),array_address=array:get_address(),
        original_addresses=original}
end
function R:training_slot_settings(pool)
    local funcs=pool.other:get_field('FuncList')
    local training=funcs and funcs:get_field('_tData')
    local settings=training and training:get_field('OtherSetting')
    if not settings then error('native_training_slot_settings_unavailable')end
    return settings
end
function R:borrow_training_slot(pool,field)
    if self.training_lease then error('native_training_slot_cleanup_pending')end
    local settings=self:training_slot_settings(pool)
    local original=settings:get_field(field)
    if not U.finite(original)or original%1~=0 or original<0 or original>2 then error('native_training_user_selection_unavailable')end
    local lease={pool=pool,field=field,settings=settings,settings_address=settings:get_address(),original=original}
    self.training_lease=lease
    settings:set_field(field,3)
    if settings:get_field(field)~=3 then error('native_training_temporary_slot_not_selected')end
    return lease
end
function R:training_slot_busy(pool)
    return pool.data:get_field('IsSnapShotLoad')==true or pool.data:get_field('IsSnapShotLoadNext')==true
end
-- The native load request's second boolean owns a loaded-point pause across
-- its asynchronous completion. A kind-8 request alone is overwritten by that
-- completion. Preserve the native pause until the complete loader has settled,
-- then use the public Training pause API to return it before rearming kind 8.
function R:request_training_loaded_pause(pool)
    if self.training_pause_lease then error('native_training_pause_cleanup_pending')end
    if self:training_slot_busy(pool)then error('native_training_loader_busy')end
    local funcs=pool.other:get_field('FuncList')
    if not funcs then error('native_training_pause_api_unavailable')end
    for _,field in ipairs({'IsPause','IsMenuPause','IsMenuOpend','IsMenuOpening'})do
        if pool.data:get_field(field)~=false then error('native_training_external_pause_or_unknown')end
    end
    local lease={pool=pool,funcs=funcs,funcs_address=funcs:get_address()}
    self.training_pause_lease=lease
    lease.started=true
    funcs:call('SnapShotLoad',true,true,false,nil)
    lease.returned=true
    if pool.data:get_field('IsSnapShotLoad')~=true or pool.data:get_field('IsSnapShotLoadedPause')~=true then
        error('native_training_loaded_pause_not_requested')
    end
end
function R:poll_training_pause_cleanup()
    local lease=self.training_pause_lease
    if not lease or not lease.cleanup_requested then return true end
    local function clear(reason)self.training_pause_lease=nil;self.training_pause_status=reason end
    local function pending(reason)
        self.cleanup_pending=true;self.training_pause_status=reason;return false,reason
    end
    local function invalid()
        if type(self.sdk.is_managed_object)~='function'then return false end
        for _,object in ipairs({lease.pool.data,lease.pool.object,lease.funcs})do
            local ok,valid=pcall(self.sdk.is_managed_object,object)
            if ok and valid==false then return true end
        end
        return false
    end
    local ok,c=pcall(self.adapter.context,self.adapter)
    if ok and type(c)=='table'and((c.network_checked==true and c.network_battle==true)or(U.finite(c.mode)and c.mode~=2))then
        clear('native_training_pause_owner_unavailable');return true
    end
    if not ok or not Core.allowed(c)then
        if invalid()then clear('native_training_pause_owner_invalid');return true end
        return pending('native_training_pause_context_unknown')
    end
    local good,result,reason=pcall(function()
        local current=type(self.adapter.input_snapshot)=='function'and self.adapter:input_snapshot()or self.adapter:snapshot()
        if type(current)~='table'or current.battle_instance==nil then return pending('native_training_pause_battle_unknown')end
        if current.battle_instance~=lease.pool.battle_instance then clear('native_training_pause_battle_changed');return true end
        local pool=self:training_slot(current,false);local funcs=pool.other:get_field('FuncList')
        if pool.data_address~=lease.pool.data_address or pool.array_address~=lease.pool.array_address
            or pool.object:get_address()~=lease.pool.object:get_address()or not funcs or funcs:get_address()~=lease.funcs_address then
            clear('native_training_pause_owner_replaced');return true
        end
        for index=1,3 do
            if pool.original_addresses[index]~=lease.pool.original_addresses[index]then clear('native_training_pause_user_slots_changed');return true end
        end
        if self:training_slot_busy(pool)then return pending('native_training_pause_waiting_completion')end
        if pool.data:get_field('IsMenuPause')~=false or pool.data:get_field('IsMenuOpend')~=false or pool.data:get_field('IsMenuOpening')~=false then
            return pending('native_training_pause_waiting_menu')
        end
        if lease.resume_owner then
            if self.pause.owners[lease.resume_owner]then
                if not self.pause:confirmed()then return pending('native_cancel_pause_pending')end
                self.pause:release(lease.resume_owner)
            end
            clear('native_training_cancel_returned')
            return true
        end
        if not lease.native_returned then
            funcs:call('SetPause',true,false,0,false,false)
            funcs:call('SetPause',false,false,0,false,false)
            lease.native_returned=true
            self:invalidate_snapshot('after_native_training_loaded_pause_return')
        end
        -- Cancellation may finish several frames later. Only rearm a panel
        -- still holding our own pause on this exact battle at cleanup time.
        local owner=lease.rearm_owner
        if not owner and self.pause.held and self.pause.pm_owned and self.pause.owners.panel then owner='panel'end
        if not owner and not self.pause.held and lease.returned then
            -- On 26450656 cancelling during LoadNext can leave simulation
            -- frozen with clear PM bits. Let one owned pause commit before
            -- releasing it. Never pulse a foreign pause or a replaced battle.
            local held,why=self.pause:acquire('training_cancel')
            if not held then return pending(why)end
            lease.resume_owner='training_cancel'
            return pending('native_cancel_pause_pending')
        end
        if owner then
            if type(self.pause.rearm)~='function'then error('native_training_pause_rearm_unavailable')end
            local held,why=self.pause:rearm(owner)
            if not held then error(why or'native_training_pause_rearm_failed')end
            self:invalidate_snapshot('after_native_training_pause_rearm')
        end
        self.training_pause_returned=true
        clear('native_training_loaded_pause_returned');return true
    end)
    if not good then
        if invalid()then clear('native_training_pause_owner_invalid');return true end
        return pending(tostring(result))
    end
    return result,reason
end
function R:poll_training_cleanup(ready)
    local lease=self.training_lease
    if not lease or(not ready and not lease.cleanup_requested)then return true end
    local function clear(reason)
        self.training_lease=nil;self.training_cleanup_status=reason
    end
    local function owner_invalid()
        if type(self.sdk.is_managed_object)~='function'then return false end
        for _,object in ipairs({lease.pool.data,lease.pool.object,lease.settings})do
            local good,valid=pcall(self.sdk.is_managed_object,object)
            if good and valid==false then return true end
        end
        return false
    end
    local function pending(reason)
        lease.cleanup_requested=true;self.cleanup_pending=true;self.training_cleanup_status=reason
        return false,reason
    end
    local ok,c=pcall(self.adapter.context,self.adapter)
    if ok and type(c)=='table'and((c.network_checked==true and c.network_battle==true)or(U.finite(c.mode)and c.mode~=2))then
        clear('native_training_owner_unavailable');return true
    end
    if not ok or not Core.allowed(c)then
        if owner_invalid()then clear('native_training_owner_invalid');return true end
        return pending('native_training_cleanup_context_unknown')
    end
    local good,done=pcall(function()
        local current=type(self.adapter.input_snapshot)=='function'and self.adapter:input_snapshot()or self.adapter:snapshot()
        if type(current)~='table'or current.battle_instance==nil then return pending('native_training_cleanup_battle_unknown')end
        if current.battle_instance~=lease.pool.battle_instance then clear('native_training_battle_changed');return true end
        local pool=self:training_slot(current,false)
        local settings=self:training_slot_settings(pool)
        if pool.data_address~=lease.pool.data_address or pool.array_address~=lease.pool.array_address
            or pool.object:get_address()~=lease.pool.object:get_address()or settings:get_address()~=lease.settings_address then
            clear('native_training_owner_replaced');return true
        end
        for index=1,3 do
            if pool.original_addresses[index]~=lease.pool.original_addresses[index]then clear('native_training_user_slots_changed');return true end
        end
        if settings:get_field(lease.field)~=3 then clear('native_training_selection_changed');return true end
        if lease.started and(not lease.returned or(not ready and self:training_slot_busy(pool)))then
            self.cleanup_pending=true;return false
        end
        settings:set_field(lease.field,lease.original)
        if settings:get_field(lease.field)~=lease.original then error('native_training_user_selection_not_returned')end
        clear('native_training_user_selection_returned');return true
    end)
    if not good then
        if owner_invalid()then clear('native_training_owner_invalid');return true end
        -- A transient read/set failure is not proof that the owner disappeared.
        -- Preserve the original selection for retry; never strand slot 3 merely
        -- because the first attempt to return the user's choice failed.
        return pending(tostring(done))
    end
    return done
end
function R:call_training_flow(pool,method,lease)
    local operation=method=='LoadSnapShot'and'restore'or'save'
    self:invalidate_snapshot('before_native_training_'..operation)
    lease.started=true
    local ok,why=pcall(pool.other.call,pool.other,method)
    lease.returned=true
    self:invalidate_snapshot('after_native_training_'..operation)
    if not ok then error(why)end
end
function R:capture_training_slot(s)
    local pool=self:training_slot(s,true)
    local lease=self:borrow_training_slot(pool,'SnapShot_Save_SlotID')
    local good,anchor=pcall(function()
        self:call_training_flow(pool,'SaveSnapShot',lease)
        local object=pool.object;local native_time=object:get_field('Time')
        if not U.finite(native_time)or native_time%1~=0 or object:get_field('IsEnable')~=true
            or self:stored_training_frame(object)~=s.source_frame
            or not Session.same_observed(s,self.adapter:snapshot())then error('native_snapshot_capture_changed')end
        return{kind='native_training_slot',native_owned=true,pool=pool,object=object,native_time=native_time,observed=U.copy(s)}
    end)
    lease.cleanup_requested=true
    local cleaned,why=self:poll_cleanup(true)
    if not cleaned then error(why or'native_training_user_selection_not_returned')end
    if not good then error(anchor)end
    self:append_anchor(anchor)
end
function R:find_anchor(s)
    for _,anchor in ipairs(self.anchors)do if Session.same_observed(anchor.observed,s)then return anchor end end
end
function R:hijack_api(s,anchor)
    local c=self.adapter:context()
    if not Executor.writable(c)or c.mode~=24 or not s or not same_match(s,self.adapter:snapshot())then error("not_native_takeover")end
    local controller=require("FootworkCoach/replay").controller(self.sdk)
    local hijack=controller and controller:call("get_HijackController")
    if not hijack or hijack:call("get_IsEnded")~=false or hijack:call("get_TargetPlayerId")+1~=c.takeover_side then error("native_takeover_changed")end
    local object=hijack:call("get__SnapShot")
    if not object or object:get_field("IsEnable")~=true then error("native_takeover_snapshot_unavailable")end
    if anchor then
        local expected,frame=anchor.object,anchor.observed.source_frame
        if anchor.kind=="native_hijack_private"and not(self.slot_lease and self.slot_lease.anchor==anchor)then
            expected,frame=anchor.original,anchor.original_time
        end
        if controller:get_address()~=anchor.controller or hijack:get_address()~=anchor.hijack
            or object:get_address()~=expected:get_address()or object:get_field("Time")~=frame
            or c.takeover_side~=anchor.side then error("native_takeover_origin_changed")end
    end
    return controller,hijack,object,c.takeover_side
end
function R:private_takeover_capability()
    local hijack=self.sdk.find_type_definition("app.situation.BattleHijackController")
    local snap=self.sdk.find_type_definition("app.training.tf_OtherSetting.LocalSnapShot")
    local other=self.sdk.find_type_definition("app.training.tf_OtherSetting")
    if not hijack or not hijack:get_method("set__SnapShot")or not hijack:get_method("HijackRestart")
        or not snap or not snap:get_method("InitReplayMode")or not other or not other:get_method("ToSaveSnapShot")
        or type(self.sdk.create_instance)~="function"then error("native_takeover_private_snapshot_api_unavailable")end
end
function R:stored_training_frame(object)
    local work=object:get_field('Work')
    local game=work and work:get_field('game')
    local frame=game and game:get_field('stage_timer')
    if not U.finite(frame)or frame<0 or frame%1~=0 then error('native_snapshot_stored_frame_unavailable')end
    return frame
end
function R:verify_training_anchor(anchor)
    -- Native Training saves preserve LocalSnapShot.Time (observed as zero)
    -- while StorageWork.game carries the actual battle stage_timer. They are
    -- distinct clocks: never stamp the battle timer into the native Time field.
    if anchor.object:get_field('Time')~=anchor.native_time
        or self:stored_training_frame(anchor.object)~=anchor.observed.source_frame then
        error('native_training_snapshot_changed')
    end
end
function R:create_snapshot(s,replay)
    local object
    local ok,why=pcall(function()
        local other=self:training_snapshot_api(s)
        if replay then self:private_takeover_capability()end
        object=self.sdk.create_instance("app.training.tf_OtherSetting.LocalSnapShot",true)
        if not object then error("native_snapshot_allocation_failed")end
        object:add_ref();object:call(".ctor(System.Boolean)",true);object:call("Init()")
        if replay then object:call("InitReplayMode()")end
        local work=object:get_field("Work");if not work then error("native_snapshot_work_unavailable")end
        work:call("Setup()")
        -- Metadata belongs to our newly allocated native snapshot. No live
        -- player fields, rollback storage fields or native user save slots change.
        object:set_field("IsSetup",true)
        if not U.finite(s.source_frame)or s.source_frame<0 or s.source_frame%1~=0 then error("source_frame_unknown")end
        -- Replay's private path has a different native contract and remains
        -- separately acceptance pending; do not infer its Time semantics from
        -- Training's observed zero Time.
        if replay then object:set_field("Time",s.source_frame)end
        if not Core.allowed(self.adapter:context())then error("mode_changed")end
        other:call("ToSaveSnapShot",object,true)
        local native_time=object:get_field('Time')
        if not U.finite(native_time)or native_time%1~=0 then error('native_snapshot_time_unavailable')end
        if object:get_field("IsEnable")~=true or(replay and native_time~=s.source_frame)
            or(not replay and self:stored_training_frame(object)~=s.source_frame)
            or not Session.same_observed(s,self.adapter:snapshot())then error("native_snapshot_capture_changed")end
    end)
    if not ok then if object then pcall(function()object:call("Dispose")end)end;error(why)end
    return object
end
function R:append_anchor(anchor)
    if anchor.native_owned then
        -- One native temporary slot represents one current saved point. A new
        -- save invalidates older metadata for that same slot without deleting
        -- or disposing the native object.
        for index=#self.anchors,1,-1 do
            local old=self.anchors[index]
            if old.object and old.object:get_address()==anchor.object:get_address()then table.remove(self.anchors,index)end
        end
    end
    self.native_anchor=anchor;self.anchors[#self.anchors+1]=anchor
    if #self.anchors>8 then
        local old=table.remove(self.anchors,1)
        if old.kind~="native_hijack_origin"and not old.native_owned then pcall(function()old.object:call("Dispose")end)end
    end
end
-- A takeover restart reads its snapshot asynchronously across native VFX,
-- storage and replay phases. Keep the private object alive until countdown (or
-- verified completion), then return only the exact original property we borrowed.
-- This can be called after cancel/scene changes, without enabling any training.
function R:poll_cleanup(ready)
    local training_good,training_reason=self:poll_training_cleanup(ready)
    local pause_good,pause_reason=self:poll_training_pause_cleanup()
    local lease=self.slot_lease
    if not lease then
        self.cleanup_pending=(self.training_lease and self.training_lease.cleanup_requested)
            or(self.training_pause_lease and self.training_pause_lease.cleanup_requested)or nil
        return training_good and pause_good,training_reason or pause_reason
    end
    local function clear(abandoned)
        self.slot_lease=nil;self.cleanup_pending=nil
        if abandoned then
            -- The engine may still own this object. Drop our metadata/references
            -- rather than Dispose memory still referenced by a native flow.
            for i=#self.anchors,1,-1 do if self.anchors[i].object==lease.object then table.remove(self.anchors,i)end end
            if self.native_anchor and self.native_anchor.object==lease.object then self.native_anchor=nil end
            self.cleanup_status="native_owner_unavailable_references_released"
        else
            if lease.dispose_after then pcall(function()lease.object:call("Dispose")end)end
            self.cleanup_status="native_original_snapshot_returned"
        end
    end
    local ok,c=pcall(self.adapter.context,self.adapter)
    if not ok or not Core.allowed(c)or c.mode~=24 then clear(true);return true end
    local good,result=pcall(function()
        local controller=require("FootworkCoach/replay").controller(self.sdk)
        local hijack=controller and controller:call("get_HijackController")
        if not hijack or controller:get_address()~=lease.controller or hijack:get_address()~=lease.hijack then clear(true);return true end
        local object=hijack:call("get__SnapShot")
        if not object or object:get_address()~=lease.object:get_address()then clear(false);return true end
        if lease.original:get_address()~=lease.original_address or lease.original:get_field("Time")~=lease.original_time then clear(true);return true end
        if not ready and lease.started and hijack:call("get_IsEnded")~=true and hijack:call("get__CountDownFrame")==0 then
            self.cleanup_pending=true;return false
        end
        hijack:call("set__SnapShot",lease.original)
        local original=hijack:call("get__SnapShot")
        if not original or original:get_address()~=lease.original_address then error("native_original_snapshot_not_returned")end
        clear(false);return true
    end)
    if not good then clear(true);self.cleanup_status=tostring(result);return false,tostring(result)end
    return result
end
function R:borrow_snapshot(hijack,anchor)
    self:private_takeover_capability()
    local original=hijack:call("get__SnapShot")
    if not original or original:get_address()~=anchor.original:get_address()or original:get_field("Time")~=anchor.original_time then error("native_takeover_origin_changed")end
    self.slot_lease={object=anchor.object,anchor=anchor,original=anchor.original,original_address=anchor.original:get_address(),
        original_time=anchor.original_time,controller=anchor.controller,hijack=anchor.hijack,started=false}
    hijack:call("set__SnapShot",anchor.object)
    if hijack:call("get__SnapShot"):get_address()~=anchor.object:get_address()then error("native_private_snapshot_not_assigned")end
end
function R:capture(s)
    if type(s)~='table'or type(s.context)~='table'or not s.paused or type(s.players)~='table'
        or type(s.players[1])~='table'or type(s.players[2])~='table'then return false,"pause_local_training_first"end
    if self.slot_lease or self.training_lease or self.training_pause_lease then
        self:poll_cleanup();if self.slot_lease or self.training_lease or self.training_pause_lease then return false,"native_restore_cleanup_pending"end
    end
    if self:find_anchor(s)then return true,"native_training_snapshot_captured"end
    if s.context.mode==24 then
        local ok,why=pcall(function()
            local controller,hijack,object,side=self:hijack_api(s)
            local anchor={kind="native_hijack_origin",object=object,observed=U.copy(s),controller=controller:get_address(),hijack=hijack:get_address(),side=side}
            if object:get_field("Time")~=s.source_frame then
                self:private_takeover_capability()
                anchor.kind="native_hijack_private";anchor.original=object;anchor.original_time=object:get_field("Time")
                anchor.object=self:create_snapshot(s,true)
                -- Capture must not change the game's selected takeover origin.
                local _,_,unchanged=self:hijack_api(s)
                if unchanged:get_address()~=object:get_address()then anchor.object:call("Dispose");error("native_takeover_origin_changed")end
            end
            self:append_anchor(anchor)
        end)
        return ok,ok and(self.native_anchor.kind=="native_hijack_private"and"native_takeover_private_point_captured"or"native_takeover_origin_captured")or tostring(why)
    end
    local ok,why=pcall(self.capture_training_slot,self,s)
    if not ok and self.training_lease then self.training_lease.cleanup_requested=true;self:poll_cleanup()end
    return ok,ok and"native_training_snapshot_captured"or tostring(why)
end
function R:available(s)
    if self:find_anchor(s)then return true end
    if s and Executor.writable(s.context)then return false,"training_anchor_not_saved"end
    local ok,why=pcall(self.manager,self,s);return ok,why
end
function R:manager(s)
    local td=self.sdk.find_type_definition("app.BattleReplayDataManager")
    if not td or not td:get_method("BackFrame(System.Action, System.Int32)") or not td:get_method("get_IsRewindNow") then error("native_rewind_api_unavailable") end
    local manager=self.sdk.get_managed_singleton("app.BattleReplayDataManager")
    if not manager or manager:call("get_IsActiveRewind")~=true then error("native_rewind_history_inactive") end
    if s then
        local core=manager:get_field("<BattleCore_>k__BackingField")
        if not core or core:get_address()~=s.battle_instance then error("rewind_battle_changed")end
    end
    return manager
end
function R:request(target,current)
    self:cancel("new_request")
    if self.slot_lease or self.training_lease or self.training_pause_lease then return false,"native_restore_cleanup_pending"end
    if not Core.allowed(self.adapter:context()) or not Core.allowed(target and target.context) or not same_match(target,current) then return false,"restore_context_mismatch" end
    if Session.same_observed(target,current) and current.paused then
        if self.pause.held then self.pause:acquire("restored_anchor") end
        self.result=U.copy(current);self.status="verified";return true
    end
    local anchor=self:find_anchor(target)
    if anchor then
        if anchor.kind=="native_hijack_origin"or anchor.kind=="native_hijack_private"then
            local ok,why=pcall(function()
                local _,hijack=self:hijack_api(current,anchor)
                self.target=U.copy(target);self.mode=24;self.ticks=0;self.native_hijack=true
                self.hijack_anchor=anchor;self.restart_countdown_seen=false
                -- Use the replay's own complete restart flow (storages, VFX,
                -- camera, player setup and countdown), never the Training UI loader.
                local held,reason=self.pause:acquire("practice_launch");if not held then error(reason)end
                if anchor.kind=="native_hijack_private"then self:borrow_snapshot(hijack,anchor);self.slot_lease.started=true end
                self:invalidate_snapshot('before_native_takeover_restart')
                hijack:call("HijackRestart")
                self:invalidate_snapshot('after_native_takeover_restart')
                self.status="waiting_native";self.pause:release_all()
            end)
            if not ok then self:cancel(tostring(why));return false,self.status end
            return true
        end
        local ok,why=pcall(function()
            if anchor.kind~='native_training_slot'or not anchor.native_owned then error('native_training_slot_anchor_required')end
            local pool=self:training_slot(current,false)
            if pool.data_address~=anchor.pool.data_address or pool.array_address~=anchor.pool.array_address
                or pool.object:get_address()~=anchor.object:get_address()then error('native_training_slot_replaced')end
            for index=1,3 do
                if pool.original_addresses[index]~=anchor.pool.original_addresses[index]then error('native_training_user_slots_changed')end
            end
            self:verify_training_anchor(anchor)
            local held,reason=self.pause:acquire("restored_anchor");if not held then error(reason)end
            if not Core.allowed(self.adapter:context())then error("mode_changed")end
            self.target=U.copy(target);self.mode=current.context.mode;self.ticks=0
            self.native_restore=true;self.training_restore_pool=pool
            local lease=self:borrow_training_slot(pool,'SnapShot_Load_SlotID')
            self:request_training_loaded_pause(pool)
            self:call_training_flow(pool,'LoadSnapShot',lease)
            -- The complete native wrapper selects NextStorage before loading.
            -- Its native reference survives script reset; after this readback
            -- the shortcut selector is no longer needed by the pending flow.
            local next_storage=pool.data:get_field('NextStorage')
            if not next_storage or next_storage:get_address()~=pool.object:get_address()then error('native_training_slot_not_accepted')end
            self.training_pause_lease.accepted_frame=target.source_frame
            lease.cleanup_requested=true
            local cleaned,why=self:poll_cleanup(true)
            if not cleaned then error(why or'native_training_user_selection_not_returned')end
            local loaded=self.adapter:snapshot()
            self.training_loaded_observation=Session.same_observed(target,loaded)and loaded.paused
                and self.pause:confirmed()and U.copy(loaded)or nil
            self.status="verifying_snapshot"
        end)
        if not ok then self:cancel(tostring(why));return false,self.status end
        return true
    end
    if Executor.writable(current.context)then return false,"training_anchor_not_saved"end
    local direction=current.clock_direction
    if direction~=1 and direction~=-1 then return false,"simulation_clock_direction_unknown" end
    if not U.finite(target.source_frame) or not U.finite(current.source_frame) then return false,"source_frame_unknown" end
    local frames=(current.source_frame-target.source_frame)*direction
    if frames<1 or frames%1~=0 or frames>18000 then return false,"target_outside_backwards_history" end
    local good,why=pcall(function()
        local manager=self:manager(current)
        if manager:call("get_IsRewindNow") then error("native_rewind_already_busy") end
        if not Core.allowed(self.adapter:context()) then error("mode_changed") end
        self.target=U.copy(target);self.mode=current.context.mode;self.address=manager:get_address()
        -- The native manager loads its own full snapshots and advances its flow.
        -- Do not synthesize a rollback by writing player fields.
        self:invalidate_snapshot('before_native_replay_rewind')
        manager:call("BackFrame(System.Action, System.Int32)",nil,frames)
        self:invalidate_snapshot('after_native_replay_rewind')
        self.status="waiting_native";self.ticks=0;self.pause:release_all()
    end)
    if not good then self:cancel(tostring(why));return false,self.status end
    return true
end
function R:tick(current)
    if self.cleanup_pending then self:poll_cleanup()end
    if self.status~="waiting_native" and self.status~="verifying_pause"and self.status~="verifying_snapshot" then return self.status end
    self.ticks=self.ticks+1
    if not Core.allowed(self.adapter:context())or type(current)~='table'or type(current.context)~='table'
        or current.context.mode~=self.mode then self:cancel("mode_changed");return self.status end
    local good,why=pcall(function()
        if self.native_hijack then
            -- Restart is asynchronous: the old running state remains visible
            -- briefly before the native countdown starts. Do not accept that
            -- old state as completion, even if its restored fields already match.
            local controller=require("FootworkCoach/replay").controller(self.sdk)
            local hijack=controller and controller:call("get_HijackController")
            local anchor=self.hijack_anchor
            if not hijack or controller:get_address()~=anchor.controller or hijack:get_address()~=anchor.hijack then error("native_takeover_origin_changed")end
            local countdown=hijack:call("get__CountDownFrame")
            if countdown>0 then self.restart_countdown_seen=true;return end
            if not self.restart_countdown_seen then return end
            if not Executor.writable(current.context)then return end
            self:hijack_api(current,self.hijack_anchor)
        elseif self.native_restore then
            local pool=self:training_slot(current,false)
            local expected=self.training_restore_pool
            if not expected or pool.data_address~=expected.data_address or pool.array_address~=expected.array_address
                or pool.object:get_address()~=expected.object:get_address()then error('native_training_slot_replaced')end
            if self:training_slot_busy(pool)then return end
            if self.training_loaded_observation and not Session.same_observed(self.training_loaded_observation,current)then
                error('native_training_pause_not_stable')
            end
            if not self.training_pause_handed then
                if not Session.same_observed(self.target,current)then error('native_training_pause_not_stable')end
                if not self.training_pause_lease and not self.training_pause_returned then error('native_training_pause_lease_lost')end
                if self.training_pause_lease then
                    self.training_pause_lease.cleanup_requested=true;self.training_pause_lease.rearm_owner='restored_anchor'
                    local returned,why=self:poll_training_pause_cleanup()
                    if not returned then
                        if why=='native_training_pause_waiting_completion'or why=='native_training_pause_waiting_menu'
                            or why=='native_training_pause_context_unknown'or why=='native_training_pause_battle_unknown'then return end
                        error(why or'native_training_pause_not_returned')
                    end
                end
                if not self.training_pause_returned then error('native_training_pause_lease_lost')end
                local loaded=self.adapter:snapshot()
                if not Session.same_observed(self.target,loaded)then error('native_training_pause_not_stable')end
                self.training_loaded_observation=U.copy(loaded);self.training_pause_handed=true
                return -- Require a later stable observation after native handoff.
            end
            if not self.training_loaded_observation and Session.same_observed(self.target,current)
                and current.paused and self.pause:confirmed()then
                self.training_loaded_observation=U.copy(current);return
            end
        else
            local manager=self:manager(current)
            if manager:get_address()~=self.address then error("rewind_session_replaced") end
            if manager:call("get_IsRewindNow") then return end
        end
        if not same_match(self.target,current) then return end
        if Session.same_observed(self.target,current) then
            if current.paused and self.pause:confirmed() then
                local cleaned,reason=self:poll_cleanup(true)
                if not cleaned then error(reason or"native_original_snapshot_not_returned")end
                self.result=U.copy(current);self.status="verified";self.target=nil
            else
                local paused,reason
                if self.native_hijack then paused,reason=self.pause:acquire_replay("restored_anchor")
                else paused,reason=self.pause:acquire("restored_anchor")end
                if not paused then error(reason) end
                self.status="verifying_pause"
            end
        elseif self.status=="verifying_pause" then error("restored_anchor_changed") end
    end)
    if not good then self:cancel(tostring(why)) end
    if self.ticks>600 and self.target then
        self:cancel("native_restore_not_verified");self.pause:acquire("restore_error")
    end
    return self.status
end
-- Reset can run between the wrapper accepting NextStorage and the game
-- consuming LoadNext. There will be no next tick for this Lua instance.
function R:cancel_pending_reset()
    local lease=self.training_pause_lease
    if not lease or not lease.accepted_frame or lease.native_returned or self.training_lease then return end
    local ok,err=pcall(function()
        local c=self.adapter:context()
        if not Core.allowed(c)or c.mode~=2 then return end
        local s=self.adapter.input_snapshot and self.adapter:input_snapshot()or self.adapter:snapshot()
        if not s or not Core.allowed(s.context)or s.battle_instance~=lease.pool.battle_instance then return end
        local pool=self:training_slot(s,false)
        local data=pool.data
        if pool.data_address~=lease.pool.data_address or pool.array_address~=lease.pool.array_address
            or pool.object:get_address()~=lease.pool.object:get_address()then return end
        for i=1,3 do if pool.original_addresses[i]~=lease.pool.original_addresses[i]then return end end
        local funcs=pool.other:get_field('FuncList')
        local next_slot=data:get_field('NextStorage')
        if not funcs or funcs:get_address()~=lease.funcs_address or not next_slot
            or next_slot:get_address()~=pool.object:get_address()
            or self:stored_training_frame(pool.object)~=lease.accepted_frame
            or data:get_field('IsSnapShotLoadNext')~=true or data:get_field('IsSnapShotLoadedPause')~=true
            or data:get_field('IsMenuPause')~=false or data:get_field('IsMenuOpend')~=false
            or data:get_field('IsMenuOpening')~=false then return end
        -- Replace only our pending load with an unpaused load of the same
        -- engine-owned snapshot. Return the selector even on a native error.
        local slot=self:borrow_training_slot(pool,'SnapShot_Load_SlotID')
        funcs:call('SnapShotLoad',true,false,false,nil)
        self:call_training_flow(pool,'LoadSnapShot',slot)
        if data:get_field('IsSnapShotLoadedPause')~=false or data:get_field('NextStorage'):get_address()~=pool.object:get_address()then
            error('native_training_unpaused_reset_not_accepted')
        end
        self.training_pause_lease=nil
        self.training_pause_status='native_training_reset_unpaused'
    end)
    if self.training_lease then
        self.training_lease.cleanup_requested=true
        self:poll_training_cleanup(true)
    end
    if not ok then self.training_pause_status=tostring(err)end
end
function R:cancel(reason)
    self.target,self.result,self.native_restore,self.native_hijack,self.hijack_anchor,self.restart_countdown_seen=nil,nil,nil,nil,nil,nil
    self.training_restore_pool=nil
    self.training_loaded_observation=nil
    self.training_pause_handed=nil
    self.training_pause_returned=nil
    self.status=reason or"cancelled"
    if self.training_lease then self.training_lease.cleanup_requested=true;self:poll_cleanup()end
    if self.training_pause_lease then
        self.training_pause_lease.cleanup_requested=true;self.training_pause_lease.rearm_owner=nil;self:poll_cleanup()
    end
    if self.slot_lease then self.cleanup_pending=true;self:poll_cleanup()end
end
return M
