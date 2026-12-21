/* Clickable UX specification. Synthetic state only; never connects to SF6. */
(function () {
  "use strict";
  const $ = selector => document.querySelector(selector);
  const panel = $("#panel"), hud = $("#hud");
  const contextLabels = {replay: "本地原生回放", training: "本地训练录像", battle: "对战", unknown: "状态未知"};
  const topics = {spacing: "进退与停步", whiff: "差合与放弃追空", defense: "防后选择"};
  const examples = {
    spacing: [
      {title: "短退后，回走偏晚", fact: "对手牵制打空后，仍在继续后退；再次接近时，对方已经恢复。", signal: "观察对方已越过有效攻击段的可辨认动画。该信号需实机核对。"},
      {title: "这次可以不追空", fact: "虽然对手打空，但距离与自身恢复不一定允许追击。", signal: "结合打空位置与自身恢复，区分机会和不该出手的情况。"},
      {title: "停步，保留下一次空间", fact: "持续退步可能压缩身后的空间，可以比较停步与继续后退的后果。", signal: "观察双方移动、当前接触边界与身后的空间。"}
    ],
    whiff: [
      {title: "打空以后，是否够得到", fact: "打空只是一个条件，响应的发生与移动后的射程仍需核对。", signal: "区分有效攻击结束、剩余收招与是否仍有派生。"},
      {title: "晚出手还是走得太远", fact: "把回走、指令、发生和接触分开，才能解释为何没有打中。", signal: "观察已验证的可辨认收招信号。"},
      {title: "放弃没有余量的追击", fact: "窗口不足时，保持站位也是可练习的选择。", signal: "只用当时可见的信号判断，不能借未来输入提前出手。"}
    ],
    defense: [
      {title: "防后推开，短招是否够远", fact: "负帧不等于当前距离一定能确反，应比较实际接触边界。", signal: "自己的防御硬直结束与双方实际位置。"},
      {title: "还有派生时继续观察", fact: "第一段结束不一定代表整招不可继续，需区分派生。", signal: "经过核对的最后一段与分支结束。"},
      {title: "先防住，再收回空间", fact: "面对仍可继续压制的局面，比较防守和冒险出手的代价。", signal: "可见接触、恢复与走动。"}
    ]
  };
  const topicOptions = {spacing: [
    {name: "短退后停步", detail: "先看少退一点能否保留空间；时机和安全性待本机复测。"},
    {name: "回走收空间", detail: "对方已不能继续打到这里时回走；不能机械追着打空按键。"},
    {name: "保持防守，放弃追击", detail: "距离或时间不允许时保留站位；不把每次未出手判成漏反应。"}
  ], whiff: [
    {name: "原地差合", detail: "仅在发生、射程与对方不可取消收招都成立时测试。"},
    {name: "走入后出手", detail: "把移动与指令耗时计算在内，避免走近后窗口已结束。"},
    {name: "放弃追空，保留站位", detail: "把不应出手的情况作为负例，不以是否按键判断对错。"}
  ], defense: [
    {name: "短招确反候选", detail: "需要实际恢复、推开与接触验证；静态负帧不足以保证。"},
    {name: "长招确反候选", detail: "距离更合适时仍需核对发生、姿态与后续派生。"},
    {name: "继续防守", detail: "无法确认派生已结束时，可测试防守与后续走位。"}
  ]};
  const fresh = () => ({context: "replay", capability: "auto", binding: "unknown", open: false, phase: "setup", side: 1,
    topic: "spacing", autoPause: false, started: false, points: [], point: 0, option: 0,
    intent: null, lead: "medium", timing: "human", role: "original", paused: false,
    message: "", outcome: null, countdown: 3, settingsBack: "setup"});
  let state = fresh(), timers = [], generation = 0;
  const keyboardChords = new window.CoachInput.Chords();
  const padChords = new window.CoachInput.Chords();
  const keys = {};
  let previousPad = [], padGate = false, padName = "", lastActive = "keyboard";
  const allowed = () => ["replay", "training"].includes(state.context);
  const modifier = () => window.CoachInput.resolveModifier(state.binding === "native" ? {
    verified: true, device: "gamepad", controllerId: "prototype-pad", build: "synthetic",
    context: state.context, button: 10
  } : null, {controllerId: "prototype-pad", build: "synthetic", context: state.context});
  const modifierName = () => modifier().label;
  function resetBindingInput() {
    keyboardChords.reserveModifier = padChords.reserveModifier = modifier().reserveModifier;
    keyboardChords.reset(); padChords.reset(); padGate = true;
  }
  const esc = text => String(text).replace(/[&<>"']/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));
  const button = (action, label, primary = false, extra = "") => `<button type="button" data-action="${action}" class="${primary ? "primary" : ""}" ${extra}>${label}</button>`;
  const sourceName = () => state.context === "training" ? "训练场" : "原回放";
  const current = () => state.points[state.point];
  const options = () => topicOptions[state.topic];
  const busy = () => ["prepare", "manual", "restoring", "ready", "countdown", "running"].includes(state.phase);
  function clearTimers() { generation++; timers.forEach(clearTimeout); timers = []; }
  function later(delay, fn) {
    const token = generation;
    timers.push(setTimeout(() => { if (allowed() && token === generation) fn(); }, delay));
  }
  function announce(text) { $("#live-announcement").textContent = text; }
  function facts(rows) { return `<dl class="inline-facts">${rows.map(([label, value]) => `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`).join("")}</dl>`; }
  function header() {
    const label = state.phase === "settings" ? "教练设置" : ({setup: "开始一次练习", points: "训练点", decision: "暂停决策", prepare: "准备接管", manual: "在游戏菜单完成接管", restoring: "回到同一训练点", ready: "松键后开始", countdown: "准备开始", result: "本轮结束"}[state.phase] || "训练教练");
    const status = state.paused ? "已暂停（模拟）" : "正在观察（模拟）";
    const busy = ["restoring", "ready", "countdown", "manual", "prepare"].includes(state.phase);
    return `<header class="panel-top"><div class="panel-heading"><h1 id="panel-title">${label}</h1>${button("toggle", "收起")}</div>
      <p class="context-line">${contextLabels[state.context]} · 代入 ${state.side}P · ${status}</p>
      <nav class="panel-nav" aria-label="教练页面">${button("home", "开始", false, busy ? "disabled" : "")}${button("points", `训练点 ${state.points.length}`, false, !state.started || busy ? "disabled" : "")}${button("settings", "设置", false, busy ? "disabled" : "")}</nav></header>`;
  }
  function setupPage() {
    return `<p>先选代入方，再观察录像中的移动与选择。</p>
      <h2>你想代入谁</h2><div class="pair" role="group" aria-label="代入玩家">${[1, 2].map(side => button("side", `${side}P`, false, `data-value="${side}" aria-pressed="${state.side === side}"`)).join("")}</div>
      <h2>先练一个主题</h2><label class="form-field">训练主题<select id="topic">${Object.entries(topics).map(([value, label]) => `<option value="${value}" ${state.topic === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>
      <label class="toggle"><input id="auto-pause" type="checkbox" ${state.autoPause ? "checked" : ""}><span>发现关键点时暂停<small>默认主动打开查看；自测时隐藏机会提示。</small></span></label>
      <p class="muted">${modifierName()} + 上打开面板；${modifierName()} + 下停止。本原型使用合成局面，演示与评分尚未连接游戏。</p>
      <div class="actions">${button("start", state.context === "training" ? "观察假人录像" : "开始观察这场回放", true)}</div>`;
  }
  function pointsPage() {
    if (!state.points.length) return `<h2>还没有训练点</h2><p>继续播放回放，或用 ${modifierName()} + 右标记想看的局面。</p><p class="muted">原型中可点击下方测试栏的“推进示例片段”。</p><div class="actions">${button("toggle", "收起面板，继续观察", true)}</div>`;
    return `<p>选择一个点，回到同一局面，再比较不同做法。</p><p class="muted">下面全部是合成示例；原型假定已定位，不提供真实帧数判断。</p>
      <ol class="point-list">${state.points.map((point, index) => `<li>${button("select-point", `<small>${point.bookmark ? "用户书签" : "示例训练点"} · ${topics[state.topic]}</small><strong>${esc(point.title)}</strong><small>候选待实机复测</small>`, false, `data-value="${index}"`)}</li>`).join("")}</ol>
      <div class="actions">${button("resume", `继续观察${sourceName()}`)}${button("end-session", "结束本次分析")}</div>`;
  }
  function decisionPage() {
    if (!current()) return pointsPage();
    return `<h2>${esc(current().title)}</h2><p>${esc(current().fact)}</p>
      <div class="status-note"><strong>看哪个信号</strong><p>${esc(current().signal)}</p></div>
      <h2>选择一个做法</h2><div class="option-list">${options().map((option, index) => button("option", `${esc(option.name)}<small>${esc(option.detail)}</small>`, false, `data-value="${index}" aria-pressed="${state.option === index}"`)).join("")}</div>
      <p class="muted">观察资料提供候选；实际成立条件、输入与结果由本机复测确认。</p>
      <div class="actions">${button("demo", "X · 演示这个方案")}${button("human", "Y · 我来试", true)}</div>
      <div class="actions">${button("original", "回看原走法（示例）")}${button("points", "返回训练点")}</div>`;
  }
  function preparePage() {
    return `<div class="status-note"><strong>${state.intent === "demo" ? "教练将操作" : "你将接管"} ${state.side}P</strong><p>另一方保留原录像后续。</p></div>
      ${facts([["当前方案", state.intent === "demo" ? options()[state.option].name : "你自由尝试当前局面"], ["起点", current().title]])}
      <label class="form-field">从信号前开始<select id="lead"><option value="short" ${state.lead === "short" ? "selected" : ""}>短前置片段</option><option value="medium" ${state.lead === "medium" ? "selected" : ""}>中前置片段</option><option value="long" ${state.lead === "long" ? "selected" : ""}>长前置片段</option></select></label>
      ${state.intent === "demo" ? `<label class="form-field">演示时机<select id="timing"><option value="human" ${state.timing === "human" ? "selected" : ""}>可练习时机</option><option value="ideal" ${state.timing === "ideal" ? "selected" : ""}>机制上限</option></select></label><p class="muted">演示不会计入你的成绩。实际输入方案与可见信号尚待游戏验证。</p>` : `<p>恢复同一点后，确认接管的是 ${state.side}P，松开按键，再开始。本原型不操纵游戏角色。</p>`}
      <div class="actions">${button("restore", "回到训练点并核对（模拟）", true)}${button("decision", "返回选择")}</div>`;
  }
  function manualPage() {
    if (state.context === "training") return `<div class="status-note"><strong>在训练场恢复题目并确认操控 ${state.side}P</strong><p>自动接口关闭，本页展示原生设置协作。</p></div>
      <ol><li>在游戏菜单重置训练题与前置输入。</li><li>确认操控槽位对应 ${state.side}P，另一方播放题目。</li><li>再次打开教练，核对局面与控制方。</li></ol>
      <p>无法确认操控所选一方或无法重建题目时，实际产品不继续执行与评分。</p>
      <div class="actions">${button("manual-verified", "模拟：训练题与操控方核对通过", true)}${button("decision", "取消准备")}</div>`;
    return `<div class="status-note"><strong>需要原生菜单接管 ${state.side}P</strong><p>自动接口关闭，本页展示协作路径。</p></div>
      <ol><li>收起教练，打开游戏原生回放暂停菜单。</li><li>选择玩家操作，并指定 ${state.side}P。</li><li>再次用 ${modifierName()} + 上打开教练，等待状态核对。</li></ol>
      <p>实际产品读取接管状态与锚点确认；点击“我已经操作”不能代替核对。</p>
      <p class="muted">下方按钮只模拟核对通过，不会打开或控制游戏。</p>
      <div class="actions">${button("manual-verified", "模拟：原生状态核对通过", true)}${button("decision", "取消准备")}</div>`;
  }
  function readyPage() {
    return `<div class="status-note"><strong>接管 ${state.side}P · ${state.intent === "demo" ? "教练演示" : "由你操作"}</strong><p>局面与原生接管核对通过（模拟）。</p></div>
      <h2>松开修饰键、十字键和战斗按键</h2><p>实际产品检查所有操作键松开后，倒计时才开始。Menu 继续保留游戏暂停功能。</p>
      <p class="muted">原型用按钮推进松键检查，不证明游戏输入过滤已实现。</p>
      <div class="actions">${button("countdown", "模拟松键，开始倒计时", true)}${button("decision", "取消")}</div>`;
  }
  function resultPage() {
    const cancelled = state.outcome === "cancelled";
    return `<div class="status-note"><strong>${cancelled ? "本轮已停止" : state.intent === "demo" ? "演示流程完成" : "本轮练习流程完成"}</strong><p>${state.side}P · ${state.intent === "demo" ? "教练演示，不计用户成绩" : "由你操作"} · 游戏已暂停（模拟）</p></div>
      <h2>${cancelled ? "可重新准备，再试一次" : "这里展示本轮的关键反馈"}</h2>
      <p>${cancelled ? "已撤销原型中的执行计划。实际工具还需分别核对原生暂停和接管结束。" : "实机版会区分：回走偏晚、距离不足、指令不完整、自身仍在收招，以及本次并没有机会。"}</p>
      ${facts([["接触 / 伤害", "未计算，需游戏内检测"], ["时间 / 距离", "未计算，需原生帧与碰撞验证"], ["本页证据", "交互示例，不能作为训练成绩"]])}
      <div class="actions">${button("retry", "重练同一点", true)}${button("decision", "比较另一个方案")}${button("next", "下一个训练点")}${button("return", `返回${sourceName()}`)}</div>`;
  }
  function settingsPage() {
    return `<h2>普通 Xbox 手柄</h2><p>当前修饰键：${modifierName()} · ${state.binding === "native" ? "原生绑定读取成功（模拟）" : "未读取到 Func，使用 View"}</p><table class="key-table"><tbody><tr><td>${modifierName()} + 上</td><td>打开 / 收起教练</td></tr><tr><td>${modifierName()} + 下</td><td>立即停止本轮</td></tr><tr><td>${modifierName()} + 左</td><td>重练当前点</td></tr><tr><td>${modifierName()} + 右</td><td>标记当前局面</td></tr></tbody></table>
      <h2>面板内</h2><p>十字键导航，A 确认，B 返回；LB / RB 切页。暂停决策页 X 演示、Y 我来试。</p>
      <div class="status-note"><strong>优先读取游戏的 Func 绑定</strong><p>无法可靠读取时使用 View。Func 单按保留原生用途；回退方案的 View 在允许场景中保留给教练。Menu 保持暂停功能。游戏输入隔离尚待验证。</p></div>
      <p class="muted">原型键盘：V 模拟当前修饰键，方向键模拟十字键；Enter 确认，Esc 返回。此页不修改 Steam 或游戏设置。</p>
      <div class="actions">${button("settings-back", "返回", true)}</div>`;
  }
  function content() {
    if (state.phase === "setup") return setupPage();
    if (state.phase === "points") return pointsPage();
    if (state.phase === "decision") return decisionPage();
    if (state.phase === "prepare") return preparePage();
    if (state.phase === "manual") return manualPage();
    if (state.phase === "ready") return readyPage();
    if (state.phase === "restoring") return `<h2>正在重建相同局面…</h2><p>随后核对回合、角色、代入方与输入历史。本页为模拟加载。</p><div class="actions">${button("stop", "停止并返回")}</div>`;
    if (state.phase === "countdown") return `<p>${state.intent === "demo" ? "教练演示" : "你来操作"} ${state.side}P</p><div class="countdown" role="timer">${state.countdown}</div><p>${modifierName()} + 下可取消。游戏在倒计时结束后才开始运行（模拟）。</p><div class="actions">${button("stop", "取消开始")}</div>`;
    if (state.phase === "result") return resultPage();
    if (state.phase === "settings") return settingsPage();
    return pointsPage();
  }
  function render() {
    const oldFocus = document.activeElement;
    const focusAction = panel.contains(oldFocus) ? oldFocus.dataset.action : null;
    const focusValue = focusAction ? oldFocus.dataset.value : null;
    $("#blocked").hidden = allowed();
    panel.hidden = !allowed() || !state.open;
    hud.hidden = !allowed();
    $(".stage").classList.toggle("demonstrating", state.phase === "running" && state.intent === "demo");
    $("#context").value = state.context;
    $("#capability").value = state.capability;
    $("#binding").value = state.binding;
    $("#chord-help").textContent = modifierName();
    $("#advance").disabled = !allowed() || !state.started;
    if (!allowed()) { panel.innerHTML = ""; hud.innerHTML = ""; return; }
    const running = state.phase === "running";
    let title = !state.started ? "教练已就绪" : running ? (state.intent === "demo" ? `教练演示 ${state.side}P` : `你在控制 ${state.side}P`) : state.paused ? "已暂停（模拟）" : `观察中 · 代入 ${state.side}P`;
    let detail = running ? `${modifierName()} + 下停止 · ${modifierName()} + 左重练` : !state.started ? `${modifierName()} + 上打开，选择代入方` : `${state.points.length} 个训练点 · ${modifierName()} + 上查看`;
    hud.innerHTML = `<div class="hud-bar"><div><strong>${title}</strong><small>${detail}</small></div>${button("toggle", "打开教练")}${running ? button("finish", "结束本轮（示例）") : ""}</div>`;
    if (state.open) {
      const pageHelp = state.phase === "decision" ? " · X 演示 · Y 我来试" : "";
      panel.innerHTML = header() + `<div class="panel-content">${state.message ? `<div class="status-note" role="status">${esc(state.message)}</div>` : ""}${content()}</div><footer class="panel-footer">A 确认 · B 返回${pageHelp} · ${modifierName()} + 下停止</footer>`;
      // Keep the main task action visible while explanations scroll above it.
      const actions = [...panel.querySelectorAll(".actions")].find(group => group.querySelector(".primary"));
      if (actions) {
        const dock = document.createElement("div"); dock.className = "panel-actions";
        dock.append(actions); panel.insertBefore(dock, panel.querySelector(".panel-footer"));
      }
      const body = panel.querySelector(".panel-content");
      if (!body.querySelector("button, select, input")) {
        body.tabIndex = 0; body.dataset.scrollRegion = "true";
        body.setAttribute("role", "region"); body.setAttribute("aria-label", "说明内容，方向键滚动");
      }
      const candidates = [...panel.querySelectorAll("button:not(:disabled), select, input, [data-scroll-region]")];
      const old = focusAction && candidates.find(el => el.dataset.action === focusAction && el.dataset.value === focusValue);
      const target = old || panel.querySelector(".primary:not(:disabled)") || candidates[0];
      if (target) target.focus({preventScroll: true});
    }
  }
  function start() {
    clearTimers(); state.started = true; state.open = false; state.paused = false;
    state.phase = "observing"; state.points = []; state.message = "";
    state.role = "original"; state.intent = null; state.outcome = null;
    render(); later(1200, discover);
  }
  function discover() {
    if (state.points.length || !state.started) return;
    state.points = examples[state.topic].map(point => ({...point}));
    announce("发现三个示例训练点");
    if (state.autoPause) { state.open = true; state.paused = true; state.phase = "points"; }
    render();
  }
  function decide() {
    clearTimers(); state.phase = "decision"; state.open = true; state.paused = true;
    state.intent = null; state.outcome = null; state.role = "original"; state.message = ""; render();
  }
  function prepare(intent) {
    if (!current()) return;
    clearTimers(); state.phase = "prepare"; state.open = true; state.paused = true;
    state.intent = intent; state.message = ""; state.outcome = null; render();
  }
  function restore() {
    clearTimers(); state.message = ""; state.paused = true;
    if (state.capability === "manual") { state.phase = "manual"; render(); return; }
    state.phase = "restoring"; render();
    later(650, () => { state.phase = "ready"; state.role = "takeover_paused"; render(); });
  }
  function countdown() {
    clearTimers(); state.countdown = 3; state.phase = "countdown"; render();
    [2, 1, 0].forEach((value, index) => later((index + 1) * 1000, () => {
      if (!value) {
        state.phase = "running"; state.open = false; state.paused = false;
        state.role = state.intent === "demo" ? "coach" : "human";
        render(); announce(state.intent === "demo" ? "教练演示开始" : `你在控制 ${state.side}P`);
        if (state.intent === "demo") later(2600, () => finish(false));
      } else { state.countdown = value; render(); }
    }));
  }
  function finish(cancelled) {
    clearTimers(); state.outcome = cancelled ? "cancelled" : "complete";
    state.phase = "result"; state.open = true; state.paused = true;
    state.role = "takeover_paused"; state.message = ""; render();
  }
  function stop() {
    if (state.intent) finish(true);
    else { clearTimers(); state.paused = true; state.open = true; state.phase = state.started ? "points" : "setup"; state.message = "当前没有演示计划；已请求暂停（模拟）。"; render(); }
  }
  function toggle() {
    if (state.open) {
      if (["prepare", "restoring", "ready", "countdown"].includes(state.phase)) {
        clearTimers(); state.phase = "decision"; state.intent = null; state.message = "准备已取消，保持暂停。";
      }
      state.open = false;
    } else {
      if (state.phase === "running") { finish(true); return; }
      state.paused = true; state.open = true;
      padGate = true;
      if (state.phase === "observing") state.phase = "points";
    }
    render();
  }
  function bookmark() {
    if (!state.started) { state.open = true; state.paused = true; state.message = "先选择代入方并开始观察，再标记局面。"; render(); return; }
    state.points.push({...examples[state.topic][0], title: "我标记的局面", bookmark: true});
    state.message = "已加入当前会话书签（示例）。"; announce(state.message); render();
  }
  function retry() {
    if (!current() || !state.intent) {
      state.message = "选择训练点并开始过一轮后，可以重练同一点。";
      if (state.open) render();
      return;
    }
    state.open = true; state.outcome = null; restore();
  }
  function back() {
    if (!state.open) return;
    if (["setup", "points"].includes(state.phase)) toggle();
    else if (state.phase === "settings") { state.phase = state.settingsBack; render(); }
    else if (state.phase === "decision") { state.phase = "points"; state.message = ""; render(); }
    else if (state.intent) decide();
    else { state.phase = "points"; render(); }
  }
  function dispatch(action, value) {
    if (!allowed()) return;
    if (busy() && ["home", "points", "settings", "select-point"].includes(action)) return;
    if (action === "toggle") toggle();
    else if (action === "stop") stop();
    else if (action === "retry") retry();
    else if (action === "bookmark") bookmark();
    else if (action === "side" && state.phase === "setup") { state.side = Number(value); render(); }
    else if (action === "start" && state.phase === "setup") start();
    else if (action === "select-point") { state.point = Number(value); state.option = 0; decide(); }
    else if (action === "option" && state.phase === "decision") { state.option = Number(value); render(); }
    else if (["demo", "human"].includes(action) && state.phase === "decision") prepare(action);
    else if (action === "restore" && state.phase === "prepare") restore();
    else if (action === "manual-verified" && state.phase === "manual") { state.phase = "ready"; state.role = "takeover_paused"; render(); }
    else if (action === "countdown" && state.phase === "ready") countdown();
    else if (action === "finish" && state.phase === "running") finish(false);
    else if (action === "decision") decide();
    else if (action === "points" && state.started) { clearTimers(); state.phase = "points"; state.open = true; state.paused = true; state.intent = null; state.message = ""; render(); }
    else if (action === "home") { clearTimers(); state.phase = "setup"; state.open = true; state.intent = null; state.message = ""; render(); }
    else if (action === "settings") { state.settingsBack = state.phase; state.phase = "settings"; render(); }
    else if (action === "settings-back") { state.phase = state.settingsBack; render(); }
    else if (action === "resume" || action === "return" || action === "original") {
      clearTimers(); state.intent = null; state.phase = "observing"; state.role = "original";
      state.open = false; state.paused = action !== "resume"; state.message = "";
      announce(action === "original" ? "回看原走法（示例）" : "已返回原录像控制（模拟）"); render();
    } else if (action === "next") { state.point = (state.point + 1) % state.points.length; state.option = 0; decide(); }
    else if (action === "end-session") { clearTimers(); const {context, capability, binding} = state; state = {...fresh(), context, capability, binding, open: true, paused: true}; render(); }
  }
  function changeContext(context) {
    clearTimers(); state = {...fresh(), context, capability: state.capability, binding: state.binding};
    resetBindingInput(); render();
  }
  function focusStep(delta) {
    const controls = [...panel.querySelectorAll("button:not(:disabled), select, input, [data-scroll-region]")];
    if (!controls.length) return;
    const index = controls.indexOf(document.activeElement);
    controls[(index + delta + controls.length) % controls.length].focus();
  }
  function scrollReading(delta) {
    const body = document.activeElement;
    if (!body?.hasAttribute("data-scroll-region")) return false;
    const next = Math.max(0, Math.min(body.scrollHeight - body.clientHeight, body.scrollTop + delta * Math.max(60, body.clientHeight * .7)));
    if (Math.abs(next - body.scrollTop) < 1) return false;
    body.scrollTop = next; return true;
  }
  function adjustSelect(element, delta) {
    element.selectedIndex = (element.selectedIndex + delta + element.options.length) % element.options.length;
    element.dispatchEvent(new Event("change", {bubbles: true}));
  }
  function padInput(buttons) {
    const any = buttons.some(Boolean);
    if (padGate) {
      if (!any) { padGate = false; padChords.reset(); padChords.update({}, allowed()); }
      previousPad = [...buttons]; return;
    }
    const input = {modifier: !!buttons[modifier().button], up: !!buttons[12], down: !!buttons[13], left: !!buttons[14], right: !!buttons[15]};
    const chord = padChords.update(input, allowed());
    if (!allowed()) { previousPad = [...buttons]; return; }
    if (chord.command) { dispatch(chord.command); padGate = true; }
    if (chord.consume || padGate || (state.open && input.modifier)) {
      if (!any) padGate = false;
      previousPad = [...buttons]; return;
    }
    const edge = index => buttons[index] && !previousPad[index];
    if (state.phase === "running" && state.intent === "demo" && any) finish(true);
    else if (state.open) {
      if (edge(1)) back();
      else if (edge(2) && state.phase === "decision") dispatch("demo");
      else if (edge(3) && state.phase === "decision") dispatch("human");
      else if (edge(0)) {
        if (document.activeElement?.tagName === "SELECT") adjustSelect(document.activeElement, 1);
        else document.activeElement?.click();
      }
      else if ((edge(14) || edge(15)) && document.activeElement?.tagName === "SELECT") adjustSelect(document.activeElement, edge(14) ? -1 : 1);
      else if (edge(12) || edge(14)) { if (!scrollReading(-1)) focusStep(-1); }
      else if (edge(13) || edge(15)) { if (!scrollReading(1)) focusStep(1); }
      else if (edge(4)) dispatch(state.started ? "points" : "home");
      else if (edge(5)) dispatch("settings");
    }
    previousPad = [...buttons];
  }
  document.addEventListener("click", event => {
    const control = event.target.closest("[data-action]");
    if (control && !control.disabled) dispatch(control.dataset.action, control.dataset.value);
  });
  document.addEventListener("change", event => {
    if (event.target.id === "context") changeContext(event.target.value);
    else if (event.target.id === "capability") {
      state.capability = event.target.value;
      if (state.intent) { clearTimers(); state.phase = "prepare"; state.open = true; state.paused = true; state.message = "能力设置已改变，请重新准备。"; render(); }
    } else if (event.target.id === "binding") {
      if (state.intent) finish(true);
      state.binding = event.target.value; resetBindingInput(); render();
    } else if (event.target.id === "topic") state.topic = event.target.value;
    else if (event.target.id === "auto-pause") state.autoPause = event.target.checked;
    else if (event.target.id === "lead") state.lead = event.target.value;
    else if (event.target.id === "timing") state.timing = event.target.value;
  });
  $("#advance").addEventListener("click", () => {
    if (!allowed()) return;
    if (state.phase === "running") finish(false);
    else discover();
  });
  $("#reset").addEventListener("click", () => { clearTimers(); state = fresh(); resetBindingInput(); render(); });
  document.addEventListener("keydown", event => {
    if (!allowed()) return;
    lastActive = "keyboard";
    const key = event.key.toLowerCase();
    const hotkeys = {f8: "toggle", f10: "stop", f9: "retry", f11: "bookmark"};
    if (hotkeys[key]) { event.preventDefault(); if (!event.repeat) dispatch(hotkeys[key]); return; }
    keys[key] = true;
    const chord = keyboardChords.update({modifier: !!keys.v, up: !!keys.arrowup, down: !!keys.arrowdown, left: !!keys.arrowleft, right: !!keys.arrowright}, true);
    if (chord.consume) { event.preventDefault(); if (chord.command) dispatch(chord.command); return; }
    if (key === "escape" && state.open) { event.preventDefault(); back(); }
    else if (state.open && ["arrowup", "arrowdown", "arrowleft", "arrowright"].includes(key) && !["SELECT", "INPUT"].includes(event.target.tagName)) { event.preventDefault(); const delta = ["arrowup", "arrowleft"].includes(key) ? -1 : 1; if (!scrollReading(delta)) focusStep(delta); }
    else if (state.open && key === "tab") {
      event.preventDefault(); focusStep(event.shiftKey ? -1 : 1);
    } else if (state.phase === "running" && state.intent === "demo" && !["shift", "control", "alt", "meta", "tab"].includes(key)) finish(true);
  });
  document.addEventListener("keyup", event => {
    delete keys[event.key.toLowerCase()];
    keyboardChords.update({modifier: !!keys.v, up: !!keys.arrowup, down: !!keys.arrowdown, left: !!keys.arrowleft, right: !!keys.arrowright}, allowed());
  });
  window.addEventListener("blur", () => {
    Object.keys(keys).forEach(key => delete keys[key]); keyboardChords.reset(); padChords.reset();
    if (allowed() && state.intent && ["prepare", "manual", "running", "restoring", "ready", "countdown"].includes(state.phase)) finish(true);
  });
  function pollPad() {
    const pad = navigator.getGamepads ? [...navigator.getGamepads()].find(value => value && value.mapping === "standard") : null;
    const name = pad ? pad.id : "";
    if (name !== padName) { padName = name; $("#pad-status").textContent = pad ? "标准手柄已连接" : "可接标准 Xbox 手柄"; }
    if (pad) { const buttons = pad.buttons.map(value => value.pressed); if (buttons.some(Boolean)) lastActive = "gamepad"; padInput(buttons); }
    else if (previousPad.length) { previousPad = []; padChords.reset(); if (state.phase === "running") stop(); }
    requestAnimationFrame(pollPad);
  }
  // Exposed for scripted UX checks. This API changes only this browser prototype.
  window.CoachPrototype = {dispatch, changeContext, padInput, discover,
    getState: () => JSON.parse(JSON.stringify(state)), getInputSource: () => lastActive};
  render(); pollPad();
})();
