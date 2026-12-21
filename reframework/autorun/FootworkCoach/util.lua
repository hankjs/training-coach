local M = {}
function M.copy(v)
    if type(v) ~= "table" then return v end
    local out = {}; for k, x in pairs(v) do out[k] = M.copy(x) end; return out
end
function M.finite(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end
-- Portable in LuaJIT and REFramework Lua: HID masks and game masks are separate.
function M.has(value, mask)
    if type(value) ~= "number" or type(mask) ~= "number" or mask <= 0 then return false end
    while mask > 0 do
        if mask % 2 == 1 and value % 2 ~= 1 then return false end
        value, mask = math.floor(value / 2), math.floor(mask / 2)
    end
    return true
end
function M.without(value, mask)
    local out, place = 0, 1
    while value > 0 do
        if value % 2 == 1 and mask % 2 == 0 then out = out + place end
        value, mask, place = math.floor(value / 2), math.floor(mask / 2), place * 2
    end
    return out
end
function M.single(mask)
    if not M.finite(mask) or mask < 16 or mask > 32768 or mask % 1 ~= 0 then return false end
    while mask % 2 == 0 do mask = mask / 2 end
    return mask == 1
end
function M.wrap(value,columns)
    local s=tostring(value or "");local lines,line,width={},"",0;local i=1
    while i<=#s do
        local b=s:byte(i);local len=b<128 and 1 or (b<224 and 2 or (b<240 and 3 or 4))
        local ch=s:sub(i,i+len-1);local w=len==1 and 1 or 2
        if ch=="\n" then lines[#lines+1]=line;line="";width=0
        else
            if width+w>columns and #line>0 then lines[#lines+1]=line;line="";width=0 end
            line=line..ch;width=width+w
        end
        i=i+len
    end
    lines[#lines+1]=line;return lines
end
local reasons={
    confirmed_native_anchor_required="先暂停，并确认本次起点和实际控制方",
    at_least_two_executable_options_required="至少需要两个可执行输入方案；可先录制自己的演示",
    invalid_comparison_plan="方案输入序列未通过核对，请重新录制",
    native_rewind_api_unavailable="本机原生倒回接口不可用，请用游戏菜单定位",
    native_rewind_history_inactive="当前没有可用的原生倒回历史，请用游戏菜单定位",
    native_rewind_already_busy="游戏正在倒回，等待完成后再试",
    restore_context_mismatch="书签与当前战斗或回合不一致，无法恢复",
    simulation_clock_direction_unknown="还无法核对模拟帧方向，先让录像播放片刻",
    source_frame_unknown="当前无法读取原生帧号",
    target_outside_backwards_history="目标不在本次允许请求的过去帧范围内",
    native_restore_not_verified="恢复后的局面没有通过核对，请用游戏菜单重新定位",
    restored_anchor_changed="恢复后起点发生变化，请重新定位",
    replay_anchor_not_native_origin="回放重练须从原生接管起点准备；请重新请求接管后再准备练习",
    native_takeover_origin_changed="原生接管起点或控制方已变更，请重新请求接管",
    native_takeover_snapshot_unavailable="当前原生接管没有可用起点，请重新接管",
    training_anchor_not_saved="该局面没有可恢复的起点，请暂停后重新准备练习",
    rewind_session_replaced="游戏已更换战斗会话，请重新标记局面",
    native_side_specific_takeover_enum_not_found="本机未识别到明确的玩家专用接管选项，请用游戏原生接管",
    native_replay_enum_unavailable="本机回放菜单接口不可用，请用游戏原生接管",
    native_takeover_not_verified="尚未确认原生接管成功，自动输入保持关闭",
    already_in_native_takeover="当前已在原生接管中，请先核对实际控制方",
    native_pause_menu_open="先关闭游戏原生暂停菜单，再打开教练",
    native_menu_already_paused="游戏已有暂停菜单，请先关闭它",
    native_options_build_failed="原生教练菜单不可用，已切换到详细面板",
    native_dialog_transition_timeout="原生菜单切换未完成，已关闭该窗口",
    mode_changed="场景已切换，训练已停止",mode_disabled="当前场景不允许训练",
}
function M.explain(reason)
    local text=tostring(reason or "")
    local key=text:match("([%w_]+)$")or text
    return reasons[key]or "此操作暂时不可用；可导出本地诊断记录查看原因"
end
function M.contact_label(value)
    return({hit="命中",block="被防",hit_and_block="命中与被防均有",damage_unknown="掉血原因未核对",none_observed="未见接触"})[value]or"未核对"
end
return M
