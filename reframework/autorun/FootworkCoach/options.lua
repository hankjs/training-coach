-- Pause-point teaching options. Schematic animation is NOT a game simulation.
local M = {}
local sets = {
    spacing = {
        {name = "短退后停住", why = "先让记录的牵制打空，保住下一次争夺距离的位置。",
            condition = "只针对已校准的地面牵制；不要把所有后退都判错。",
            steps = {{label = "短退", dx = -0.35, frames = 12}, {label = "停步观察", dx = 0, frames = 30}}},
        {name = "跟进但不出招", why = "对方后退时先收空间，避免追着补一脚却打空。",
            condition = "对手仍可能迎击；跟进后保留防守。",
            steps = {{label = "小步跟进", dx = 0.35, frames = 15}, {label = "停步防守", dx = 0, frames = 30}}},
        {name = "留在原位防守", why = "读不清距离或对方还能取消时，先观察下一次移动。",
            condition = "这是一种可选策略，不代表原位防守永远最优。",
            steps = {{label = "防守观察", dx = 0, frames = 45}}},
        {name = "现在松方向停步", why = "已经退出指定牵制范围或走近边界时，把停步时机单独练出来。",
            condition = "松方向会失去后方向防御；只在本题给定的条件下练，不保证安全。",
            steps = {{label = "松方向", dx = 0, frames = 45}}},
    },
    anti_air = {
        {name = "使用已登记的对空", why = "练习把离地信号接到自己的对空动作。",
            condition = "先确认自己能行动、方向正确、对空覆盖该跳跃轨迹。",
            steps = {{label = "观察离地", dx = 0, frames = 12}, {label = "对空启动", dx = 0, frames = 30}}},
        {name = "防住跳入", why = "来不及或轨迹不合适时，练习稳定防守。",
            condition = "空跳投、背面落地和空中变轨需要另外的录制题。",
            steps = {{label = "站防观察", dx = 0, frames = 45}}},
    },
    di = {
        {name = "返 DI", why = "练习对指定 DI 动作作出对应响应。",
            condition = "自己必须能行动；当前动作是否能取消需要本地招式数据。",
            steps = {{label = "DI 信号", dx = 0, frames = 12}, {label = "返 DI", dx = 0, frames = 30}}},
        {name = "防守并观察结果", why = "比较这次防守后的位置和资源变化。",
            condition = "角落、耗尽状态等会改变结果；这里不声称防守一定安全。",
            steps = {{label = "防守", dx = 0, frames = 45}}},
    },
    punish = {
        {name = "检查确反条件", why = "比较可行动时刻、距离、招式启动和对方可取消性。",
            condition = "缺少任何关键数据时，只能列候选，不给必定命中的结论。",
            steps = {{label = "防住并等待恢复", dx = 0, frames = 15}, {label = "按已验证招式", dx = 0, frames = 30}}},
        {name = "不追打，先收空间", why = "错过窗口或够不到时，保留下一次站位。",
            condition = "对手可能设有后续攻击；移动幅度仍需观察。",
            steps = {{label = "收回一点距离", dx = 0.25, frames = 15}, {label = "停步", dx = 0, frames = 30}}},
    },
    check = {
        {name = "用登记的小招截停", why = "练习从前冲信号转到地面检查动作。",
            condition = "需要留出发生时间和距离；绿冲的后续可以变化。",
            steps = {{label = "观察前冲", dx = 0, frames = 12}, {label = "检查动作", dx = 0, frames = 30}}},
        {name = "停步防守", why = "没有足够窗口时，练习先保持防守。",
            condition = "防守后的投打择需要另外训练，不能靠此示意判断。",
            steps = {{label = "停步", dx = 0, frames = 45}}},
    },
    confirm = {
        {name = "命中才接指定收尾", why = "把命中与被防分成两种录制题，检查路线选择。",
            condition = "单次命中是否来得及反应取决于确认窗口；可能需要预判。",
            steps = {{label = "起手", dx = 0, frames = 12}, {label = "确认命中或被防", dx = 0, frames = 15}, {label = "选择路线", dx = 0, frames = 18}}},
        {name = "被防后停住", why = "练习避免无条件接指定危险收尾。",
            condition = "仅适用于已登记的这条路线，不代表所有取消都不安全。",
            steps = {{label = "起手被防", dx = 0, frames = 15}, {label = "停住观察", dx = 0, frames = 30}}},
    },
    resource = {
        {name = "在警戒线重新评估消耗", why = "先观察资源，再选接下来是否消耗 Drive。",
            condition = "当前只是阈值提示，没有自动评估整个回合的收益。",
            steps = {{label = "查看资源", dx = 0, frames = 15}, {label = "选择下一步", dx = 0, frames = 30}}},
    },
    corner = {
        {name = "在警戒区停步", why = "先意识到继续后退会让出的空间。",
            condition = "必须校准当前场地边界；停步后仍要处理对方进攻。",
            steps = {{label = "短退", dx = -0.2, frames = 12}, {label = "停步观察", dx = 0, frames = 33}}},
    },
}
function M.list(module)
    if module == "whiff_punish" then return sets.punish end
    return sets[module] or {}
end
function M.pose(option, seconds)
    local total = 0
    for _, step in ipairs(option.steps) do total = total + step.frames end
    local frame = (seconds * 60) % total
    local x = 0
    for _, step in ipairs(option.steps) do
        if frame < step.frames then return x + step.dx * frame / step.frames, step.label end
        frame, x = frame - step.frames, x + step.dx
    end
    return x, "完成"
end
return M
