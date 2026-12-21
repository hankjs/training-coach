/* Synthetic interaction simulator. Nothing here reads or writes the game. */
(function () {
  "use strict";
  const $ = s => document.querySelector(s);
  const flow = new CoachLesson.LessonFlow();
  const topicNames = {whiff:"差合",punish:"防后选择",spacing:"进退停步",air:"对空",impact:"返 DI",dash:"截前冲 / 绿冲",confirm:"命中确认",pressure:"压制与防守",resource:"资源与角落"};
  const inputNames = {UP:"上",DOWN:"下",LEFT:"左",RIGHT:"右",X:"X",Y:"Y",A:"A",B:"B"};
  const keyboard = {ArrowUp:"UP",ArrowDown:"DOWN",ArrowLeft:"LEFT",ArrowRight:"RIGHT",KeyX:"X",KeyY:"Y",KeyA:"A",KeyB:"B",KeyQ:"LB",KeyE:"RB"};
  const held = new Set(); let view = false, padView = false, oldPad = new Set();
  let serial = 0, frame = 0, epoch = "synthetic-1", lastTime = performance.now(), accumulator = 0;
  let lastActionAt = 0, segmentAt = 0, nextPointAt = Infinity, endAt = Infinity, linked = false, renderKey = "";
  let syntheticActions = [], physicalEdges = [], coachStepAt = Infinity, coachIndex = 0, coachRoute = null;
  const esc = s => String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  function arrow(direction) {
    const rotate = {RIGHT:0,DOWN:90,LEFT:180,UP:270}[direction];
    return `<svg width="17" height="17" viewBox="0 0 20 20" aria-hidden="true"><path d="M3 10h13m-5-5 5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" transform="rotate(${rotate} 10 10)"/></svg>`;
  }
  function chain(keys, done = 0, next = false) {
    return `<div class="input-chain" aria-label="示例按键：${esc(keys.map(k=>inputNames[k]||k).join('，'))}">${keys.map((key,i)=>`${i?'<svg class="input-separator" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h11m-4-4 4 4-4 4"/></svg>':''}<span class="input-key ${key.length>2?'direction':''} ${i<done?'done':''} ${i===done&&next?'next':''}">${key.length>2?arrow(key):esc(key)}</span>`).join("")}</div>`;
  }
  function point() {
    const topic = flow.topics[serial % flow.topics.length]; serial++;
    return {id:`synthetic-${serial}`,topic,title:`${topicNames[topic]}：这里可以怎样处理？`,options:[
      {id:"short",title:"短招起手，接后续",condition:"示例条件：够得到，且对手来不及恢复",keys:["X","Y","A"],actions:["short","follow","finish"]},
      {id:"long",title:"用较远的拳脚打回",condition:"示例条件：短招够不到，长招仍有时间",keys:["Y"],actions:["long"]},
      {id:"guard",title:"不追击，先守住位置",condition:"示例条件：没有确认可靠的出手机会",keys:["LEFT"],actions:["guard"]}
    ]};
  }
  function announce(message) { $("#announcement").textContent = message; }
  function updateStartLabel() {
    const mode=document.querySelector('[name="mode"]:checked').value;
    $("#start").textContent=flow.point?"下一段应用":mode==="coach"?"开始教练":"开始练习";
  }
  function render(force = false) {
    const key = JSON.stringify([flow.phase,flow.panelOpen,flow.mode,flow.context,flow.point,flow.actions,flow.route,flow.matched,flow.notice,flow.result,flow.topics,flow.pendingConfig]);
    if (!force && key===renderKey) return; renderKey=key;
    $("#control-panel").hidden=!flow.panelOpen;
    $("#options-hud").hidden=!flow.hudVisible;
    $("#takeover").hidden=flow.phase!=="needs_takeover";
    $("#miss-link").disabled=!["active","settling"].includes(flow.phase);
    $("#end-sequence").disabled=!["active","settling"].includes(flow.phase);
    $("#show-point").disabled=flow.phase!=="observing";
    updateStartLabel();
    const labels={setup:"尚未开始",observing:"等待下一段",prompt:"提示暂停 · 等待新的战斗输入",active:"本段进行中 · 不自动暂停",settling:"本段收尾 · 暂不出新题",needs_takeover:"需要游戏原生接管",blocked:"对战关闭教练",stopped:"教练已停止"};
    $("#session-label").textContent=`${flow.mode==="coach"?"教练示范 1P":"你控制 1P"} · ${labels[flow.phase]}${flow.pendingConfig?" · 新设置下段生效":""}`;
    $("#stage").dataset.phase=flow.phase;
    let html="";
    if (flow.point) {
      const active=["active","settling"].includes(flow.phase);
      let status=flow.phase==="needs_takeover"?"录像未接管 · 当前不能操作 1P":flow.paused?"已暂停 · 新的战斗输入即可继续":flow.mode==="coach"?"教练正在控制 1P · 示范不计你的成绩":"你正在操作 · 本段内不再暂停";
      html+=`<p class="hud-status">${status}</p><h2>${esc(flow.point.title)}</h2>`;
      html+=`<p class="hud-subtitle">${active?"根据实际动作匹配路线，不凭按键判成功":"可选方案同时显示，不用先选菜单"}</p><ul class="option-list">`;
      for (const option of flow.point.options) {
        const matched=flow.matched && flow.matched.some(o=>o.id===option.id);
        const className=active&&matched?"matched":active&&flow.actions.length?"inactive":"";
        const statusText=active&&matched?(flow.matched.length===1?" · 当前路线":" · 共用起手，继续观察"):"";
        html+=`<li class="option-row ${className}"><div class="option-heading"><strong>${esc(option.title)}${statusText}</strong></div>${chain(option.keys,matched?flow.actions.length:0,active&&matched&&!flow.missed)}<small>${esc(option.condition)}</small></li>`;
      }
      html+="</ul>";
      if (active && !flow.actions.length) html+='<p class="input-progress">输入已恢复游戏 · 等待实际动作</p>';
      if (flow.notice) html+=`<p class="hud-feedback" role="status">${esc(flow.notice.text)}</p>`;
      if (flow.phase==="needs_takeover") html+='<p class="hud-footer">实机需走原生玩家选择；原型可在下方模拟完成。</p>';
      else if(!flow.notice) html+=`<p class="hud-footer">${flow.paused?(flow.mode==="coach"?"任意战斗键继续示范；教练保留控制":"第一下方向 / 按键会作为实际起手保留"):"漏接只提示；整段结束后再出下一题"}</p>`;
    } else if (flow.result) html=`<p class="hud-status">本段结束 · 游戏继续</p><h2>${esc(flow.result.text)}</h2><p class="hud-subtitle">等待新机会，不立即弹出暂停结果页。</p>`;
    else if (flow.notice) html=`<p class="hud-status">${esc(flow.notice.text)}</p>`;
    $("#options-hud").innerHTML=html;
    announce(labels[flow.phase]+(flow.notice?`，${flow.notice.text}`:""));
  }
  function offer() {
    if (flow.offer(point())) { nextPointAt=Infinity; render(); }
  }
  function resetSimulator() {
    frame=0; epoch=`synthetic-${Date.now()}`; accumulator=0;
    flow.lastFrame=null; flow.epoch=null; flow.frame=0;
    syntheticActions=[]; physicalEdges=[]; linked=false; endAt=Infinity; coachStepAt=Infinity;
    nextPointAt=75; segmentAt=0;
  }
  function togglePanel() {
    flow.togglePanel(); render();
    if (flow.panelOpen) $("#start").focus({preventScroll:true});
  }
  function panelCommand(key) {
    if(key==="B") { togglePanel();return; }
    const controls=[...$("#control-panel").querySelectorAll('button:not(:disabled), input')];
    const selected=controls.indexOf(document.activeElement);
    if(key==="A") { (controls[selected]||$("#start")).click();return; }
    const direction=["UP","LEFT"].includes(key)?-1:["DOWN","RIGHT"].includes(key)?1:0;
    if(direction) {
      const target=controls[(Math.max(selected,0)+direction+controls.length)%controls.length];
      target.focus({preventScroll:true});target.scrollIntoView({block:"nearest",inline:"nearest"});
    }
  }
  function receive(keys, management=false) {
    const output=flow.input([...keys],{management});
    if (output.resume) {
      segmentAt=frame; lastActionAt=frame; endAt=frame+180; linked=false;
      if (flow.mode==="coach") { coachRoute=flow.point.options[serial%flow.point.options.length];coachIndex=0;coachStepAt=frame+25; }
    }
    render(); return output;
  }
  function battleEdge(key) {
    if (!["active","settling"].includes(flow.phase)||flow.panelOpen||flow.mode!=="practice") return;
    let action=null;
    if (key==="X") action="short";
    if (key==="Y") action=flow.actions[0]==="short"?"follow":"long";
    if (key==="A") action="finish";
    if (key==="B") action="other";
    if (key==="LEFT"&&!flow.actions.length) action="guard";
    if (action) syntheticActions.push({action,contact:action==="guard"?"block":"hit"});
  }
  function tick() {
    if (flow.panelOpen||flow.paused||["setup","blocked","stopped"].includes(flow.phase)) return;
    frame++;
    if (flow.phase==="observing"&&frame>=nextPointAt) { offer();return; }
    if (flow.mode==="coach"&&flow.phase==="active"&&frame>=coachStepAt) {
      syntheticActions.push({action:coachRoute.actions[coachIndex],contact:coachRoute.id==="guard"?"block":"hit"});
      coachIndex++; coachStepAt=coachIndex<coachRoute.actions.length?frame+35:Infinity;
    }
    for (const key of physicalEdges.splice(0)) battleEdge(key);
    const observation={frame,epoch,neutral:false,sequenceOpen:true};
    const next=syntheticActions.shift();
    if (next) { Object.assign(observation,next);lastActionAt=frame;endAt=frame+150;linked=false; }
    const route=flow.route;
    const complete=route&&flow.actions.length===route.actions.length;
    if (complete) endAt=Math.min(endAt,lastActionAt+42);
    if (route&&!complete&&!linked&&frame-lastActionAt>=90) { observation.linkMissed=true;linked=true;endAt=frame+30; }
    if (frame>=endAt) { observation.neutral=true;observation.sequenceOpen=false; }
    const previous=flow.phase;flow.observe(observation);
    if (previous!=="observing"&&flow.phase==="observing") nextPointAt=frame+90;
    render();
  }
  function processKeyboard(event, down) {
    if (event.code==="KeyV") { view=down;return; }
    if (down&&view&&["ArrowUp","ArrowDown"].includes(event.code)) {
      event.preventDefault();if(event.repeat)return;
      if(event.code==="ArrowUp")togglePanel();else{flow.stop();render();}
      receive(held,true);return;
    }
    const key=keyboard[event.code];if(!key)return;
    if(down)held.add(key);else held.delete(key);
    const editing=event.target instanceof HTMLInputElement||event.target instanceof HTMLSelectElement||event.target instanceof HTMLButtonElement;
    if(flow.panelOpen) { event.preventDefault();if(down&&!event.repeat)panelCommand(key);receive(held,true);return; }
    if(editing) { receive(held,true);return; }
    event.preventDefault();if(event.repeat)return;
    receive(held);
    if(down)physicalEdges.push(key);
  }
  window.addEventListener("keydown",e=>processKeyboard(e,true));
  window.addEventListener("keyup",e=>processKeyboard(e,false));
  window.addEventListener("blur",()=>{held.clear();view=false;receive(held,true);});
  $("#close-panel").addEventListener("click",togglePanel);
  $("#panel-toggle").addEventListener("click",()=>{togglePanel();$("#panel-toggle").blur();});
  $("#show-point").addEventListener("click",()=>{offer();$("#show-point").blur();});
  $("#miss-link").addEventListener("click",()=>{
    if(!["active","settling"].includes(flow.phase))return;
    frame++;flow.observe({frame,epoch,linkMissed:true,neutral:false,sequenceOpen:true});linked=true;endAt=frame+75;render();$("#miss-link").blur();
  });
  $("#end-sequence").addEventListener("click",()=>{
    endAt=frame;linked=true;syntheticActions=[];coachStepAt=Infinity;$("#end-sequence").blur();
  });
  $("#takeover").addEventListener("click",()=>{
    flow.setContext("replay_takeover");$("#context").value="replay_takeover";resetSimulator();offer();$("#takeover").blur();
  });
  $("#context").addEventListener("change",e=>{flow.setContext(e.target.value);resetSimulator();render();e.target.blur();});
  document.querySelectorAll('[name="mode"]').forEach(input=>input.addEventListener("change",updateStartLabel));
  $("#start").addEventListener("click",()=>{
    const mode=document.querySelector('[name="mode"]:checked').value;
    const topics=[...document.querySelectorAll('[name="topic"]:checked')].map(e=>e.value);
    const applied=flow.applySettings(mode,topics);$("#panel-error").hidden=Boolean(applied);
    if(applied) { if(applied==="started")resetSimulator();render();$("#start").blur(); }
  });
  function padPoll() {
    const pads=navigator.getGamepads?navigator.getGamepads():[];
    const pad=[...pads].find(p=>p&&p.mapping==="standard");
    if(!pad) { oldPad.clear();padView=false;return; }
    $("#lab-status").textContent="已连接标准 Xbox 手柄 · View + ↑ 控制面板 · 战斗键恢复";
    const keys=new Set();const names=["A","B","X","Y","LB","RB","LT","RT"];
    names.forEach((name,i)=>{if(pad.buttons[i]&&pad.buttons[i].pressed)keys.add(name);});
    ["UP","DOWN","LEFT","RIGHT"].forEach((name,i)=>{if(pad.buttons[12+i]&&pad.buttons[12+i].pressed)keys.add(name);});
    if(pad.axes[0]<-.55)keys.add("LEFT");if(pad.axes[0]>.55)keys.add("RIGHT");
    if(pad.axes[1]<-.55)keys.add("UP");if(pad.axes[1]>.55)keys.add("DOWN");
    const modifier=Boolean(pad.buttons[8]&&pad.buttons[8].pressed);
    if(modifier&&padView) {
      if(keys.has("DOWN")&&!oldPad.has("DOWN"))flow.stop();
      else if(keys.has("UP")&&!oldPad.has("UP"))togglePanel();
    }
    const management=modifier||padView||flow.panelOpen;
    if(flow.panelOpen&&!modifier&&!padView) {
      for(const key of ["UP","DOWN","LEFT","RIGHT","A","B"])if(keys.has(key)&&!oldPad.has(key)) { panelCommand(key);break; }
    }
    if(!management) {
      receive(new Set([...held,...keys]));
      for(const key of keys)if(!oldPad.has(key))physicalEdges.push(key);
    } else receive(new Set([...held,...keys]),true);
    oldPad=keys;padView=modifier;
  }
  function loop(now) {
    padPoll();const delta=Math.min(now-lastTime,100);lastTime=now;
    // Time spent reading a paused prompt does not accrue simulation time.
    if(flow.paused||flow.panelOpen)accumulator=0;
    else { accumulator+=delta;while(accumulator>=1000/60){tick();accumulator-=1000/60;} }
    requestAnimationFrame(loop);
  }
  // Read-only inspection for the local browser check, never a game bridge.
  window.lessonPrototype={flow,offer,render};
  const captureScene=new URLSearchParams(location.search).get("capture");
  if(captureScene) {
    flow.start("practice",["whiff","punish","spacing"]);resetSimulator();flow.observe({frame:0,epoch});offer();
    if(["active","miss","result"].includes(captureScene)) {
      flow.input(["X"]);frame++;flow.observe({frame,epoch,action:"short",contact:"hit",neutral:false,sequenceOpen:true});
    }
    if(captureScene==="miss") { frame++;flow.observe({frame,epoch,linkMissed:true,neutral:false,sequenceOpen:true}); }
    if(captureScene==="result") for(let n=0;n<12;n++) { frame++;flow.observe({frame,epoch,neutral:true,sequenceOpen:false}); }
    if(captureScene==="panel")flow.togglePanel();
    render(true);
  } else { render();$("#start").focus({preventScroll:true});requestAnimationFrame(loop); }
})();
