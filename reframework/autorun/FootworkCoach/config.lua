local M = {}
function M.defaults()
    return {schema = 1, enabled = false, side = 1, module = "all", recording_only = true, auto_bookmark = true, auto_pause = true, native_menu = true,
        p1_style = "modern", p2_style = "classic", build_label = "unverified", device = 1,
        revision = 0, moves = {}, ranges = {}, drive_max = {}, drive_warning_fraction = 0.25, demo_plans = {}, response_window = 75,
        cooldown_frames = 45, cue_frames = 75, max_events = 500}
end
function M.load(value)
    local c = M.defaults()
    if type(value) ~= "table" or value.schema ~= 1 then return c end
    for k, v in pairs(c) do
        if type(value[k]) == type(v) then c[k] = value[k] end
    end
    if type(value.stage_bounds) == "table" then c.stage_bounds = value.stage_bounds end
    if type(value.response_move) == "table" then c.response_move = value.response_move end
    c.side = c.side == 2 and 2 or 1
    c.device = math.max(1, math.min(4, math.floor(c.device)))
    c.drive_warning_fraction = math.max(0.1, math.min(0.75, c.drive_warning_fraction))
    -- Reconfirm native Func ownership in this script session; do not trust a
    -- persisted binding after a controller/build/player setting change.
    c.native_func_confirmation = nil
    c.enabled = false -- Explicitly enable per script/game session, inside allowed modes.
    return c
end
function M.key(c, p)
    return table.concat({c.build_label, tostring(p.character), tostring(p.style), tostring(p.action_id)}, ":")
end
return M
