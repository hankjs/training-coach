<script setup>
import {
  computed,
  ref,
  shallowReactive,
  onMounted,
  onUnmounted,
  watch,
} from "vue";
import {
  arrows,
  buttons,
  parseRoute,
  routesFor,
  trial,
  bounds,
  command,
  dash,
  judge,
  demoSchedule,
  motion,
} from "./combo.js";
import ButtonSettings from "./ButtonSettings.vue";
import {
  readSettings,
  storageKey,
  modes,
  activeProfile,
  keyboardMap,
  standardPad,
  padActions,
  keyName,
  padNames,
  modernInputs,
  modernOption,
  modernCommand,
  modernButtons,
  short,
} from "./bindings.js";
import LabList from "./LabList.vue";
import UiIcon from "./UiIcon.vue";
import db from "./library.json";
const props = defineProps({
  who: String,
  blocked: Boolean,
  initial: String,
});
defineEmits(["elena"]);
const configuring = ref(false);
const settings = ref(readSettings(localStorage[storageKey]));
const profile = computed(() => activeProfile(settings.value));
const modern = computed(() => profile.value.modern);
const inputButtons = computed(() => (modern.value ? modernButtons : buttons));
const keymap = computed(() => keyboardMap(profile.value));
const device = ref("keyboard");
function hint(k) {
  return device.value === "pad"
    ? (padNames[profile.value.pad[k]] ?? "—")
    : keyName(profile.value.keyboard[k]);
}
const routes = shallowReactive(routesFor(props.who, db));
const store = "drill:" + props.who;
const frames = db.frames.filter((f) => f.c === props.who);
const inputs = modernInputs(frames);
function missing(steps) {
  return steps.find(
    (s, i) => s.cmd !== "DRC" && !modernOption(inputs, s.cmd, i),
  );
}
const available = computed(() =>
  [...routes]
    .filter(([, steps]) => !modern.value || !missing(steps))
    .map(([k]) => k),
);
const slot = computed(() => store + (modern.value ? ":modern" : ""));
function add(text, strict = false) {
  const steps = parseRoute(text, frames);
  const unavailable = missing(steps);
  if (strict && modern.value && unavailable)
    throw Error(unavailable.cmd + " 在此位置没有可用的现代指令");
  const id = steps.map((s) => s.cmd).join(" ");
  routes.set(id, steps);
  return id;
}
try {
  for (const t of JSON.parse(localStorage[store + ":routes"] || "[]")) add(t);
  for (const k of [store, store + ":modern"])
    if (localStorage[k]) add(localStorage[k]);
} catch {}
function preferred() {
  const saved = localStorage[slot.value];
  return available.value.includes(saved) ? saved : available.value[0] || "";
}
const selected = ref(preferred());
const mappingNote = ref("");
if (props.initial) {
  const requested = add(props.initial);
  if (available.value.includes(requested)) {
    selected.value = requested;
    localStorage[slot.value] = requested;
  } else {
    localStorage[store] = requested;
    mappingNote.value =
      missing(routes.get(requested)).cmd +
      " 暂无现代指令，请切换经典操作练习原连段。";
  }
}
let padReady = true;
function applySettings(next) {
  const current = selected.value;
  const switched = modern.value !== activeProfile(next).modern;
  localStorage[storageKey] = JSON.stringify(next);
  settings.value = next;
  configuring.value = false;
  if (switched) {
    const unavailable = missing(routes.get(current) || []);
    selected.value = preferred();
    mappingNote.value =
      modern.value && unavailable
        ? unavailable.cmd + " 暂无对应现代输入，已切换连段。"
        : "";
    change();
  }
}
const route = computed(() => routes.get(selected.value) || []);
const draft = ref(selected.value),
  error = ref(""),
  editing = ref(false);
const speed = ref(1),
  now = ref(0),
  run = ref(trial()),
  log = ref([]),
  held = ref([]),
  dir = ref(5);
const streak = ref(0),
  wins = ref(0),
  tries = ref(0),
  pad = ref(false);
const target = computed(() => route.value[run.value.step]);
const current = computed(() =>
  run.value.step && !run.value.result ? bounds(run.value, target.value) : null,
);
const ticks = computed(() =>
  current.value ? Math.max(0, now.value - run.value.last) : 0,
);
const range = computed(() =>
  current.value
    ? {
        a: current.value.open - run.value.last,
        b: current.value.close - run.value.last,
      }
    : null,
);
const demo = ref(null);
const beats = computed(() => demoSchedule(route.value));
const spacing = computed(() =>
  beats.value
    .slice(1)
    .map((t, i) => "+" + (t - beats.value[i]) + "F")
    .join(" · "),
);
function preview(frame) {
  const t = frame - demo.value;
  while (
    !run.value.result &&
    target.value &&
    t >= beats.value[run.value.step]
  ) {
    judge(
      run.value,
      route.value,
      demo.value + beats.value[run.value.step],
      target.value.cmd,
    );
  }
  if (t > beats.value.at(-1) + 45) reset();
}
function toggleDemo() {
  const running = demo.value !== null;
  clear();
  if (!running) demo.value = clock() + 25;
}
const status = computed(() => {
  if (demo.value !== null) return "DEMO";
  if (run.value.result === "success") return "COMBO";
  if (run.value.result === "miss") return "MISS";
  if (!current.value) return "READY";
  return now.value < current.value.open ? "WAIT" : "NOW";
});
const path = [],
  sources = new Map();
let raf,
  pending = null;
const clock = () => Math.floor(performance.now() * 0.06 * speed.value);
function reset(clear = true) {
  demo.value = null;
  run.value = trial();
  pending = null;
  path.length = 0;
  if (clear) log.value = [];
  if (dir.value !== 5) path.push({ dir: dir.value, frame: clock() });
}
function change() {
  localStorage[slot.value] = selected.value;
  draft.value = selected.value;
  streak.value = wins.value = tries.value = 0;
  error.value = "";
  reset();
}
function save() {
  try {
    selected.value = add(draft.value, true);
    const saved = new Set(JSON.parse(localStorage[store + ":routes"] || "[]"));
    saved.add(selected.value);
    localStorage[store + ":routes"] = JSON.stringify([...saved]);
    editing.value = false;
    change();
  } catch (e) {
    error.value = e.message;
  }
}
function send(frame, cmd) {
  if (run.value.result || !route.value.length) return;
  judge(run.value, route.value, frame, cmd);
  if (run.value.result) {
    tries.value++;
    if (run.value.result === "success") {
      wins.value++;
      streak.value++;
    } else streak.value = 0;
  }
}
function press(frame, key) {
  const code =
    modern.value && key !== "DRC"
      ? modernCommand(
          inputs,
          dir.value,
          motion(path, frame),
          key,
          held.value.includes("Assist"),
          run.value.result ? 0 : run.value.step,
        )
      : command(path, frame, key);
  if (run.value.result) {
    if (code !== route.value[0]?.cmd) {
      if (run.value.reason.startsWith("超时") && code === target.value?.cmd) {
        const late = frame - bounds(run.value, target.value).close;
        run.value.reason = target.value.cmd + " 晚了 " + late + "F";
      }
      return;
    }
    reset(false);
  }
  send(frame, code);
  path.length = 0;
  if (dir.value !== 5) path.push({ dir: dir.value, frame });
}
function flush(frame) {
  if (pending && frame > pending.frame + 2) {
    const { key, frame: t } = pending;
    pending = null;
    send(t, key);
  }
}
function update(source, keys) {
  if (
    demo.value !== null ||
    editing.value ||
    configuring.value ||
    props.blocked
  )
    return;
  const frame = (now.value = clock());
  flush(frame);
  if (keys.length) sources.set(source, keys);
  else sources.delete(source);
  const all = [...new Set([...sources.values()].flat())];
  if (all.includes("Retry") && !retryHeld) {
    reset();
  }
  retryHeld = all.includes("Retry");
  const next =
    5 +
    Number(all.includes("R")) -
    Number(all.includes("L")) +
    3 * (Number(all.includes("U")) - Number(all.includes("D")));
  const attacks = all.filter(
    (k) => inputButtons.value.includes(k) || k === "DRC",
  );
  const edges = attacks.filter(
    (k) => k !== "Assist" && !held.value.includes(k),
  );
  if (
    next === dir.value &&
    !edges.length &&
    attacks.length === held.value.length
  )
    return;
  held.value = attacks;
  const changed = dir.value !== next;
  dir.value = next;
  const last = log.value[0];
  // A tap and release within a single sample still counts as a button press.
  if (last?.frame === frame && attacks.length >= last.attacks.length)
    log.value.shift();
  log.value.unshift({ frame, dir: next, attacks });
  if (log.value.length > 16) log.value.pop();
  if (changed) {
    path.push({ dir: next, frame });
    if (path.length > 12) path.shift();
    if (target.value?.cmd === "DRC" && dash(path)) {
      press(frame, "DRC");
      return;
    }
  }
  if (!edges.length) return;
  if (edges.includes("DRC") || (edges.includes("MP") && edges.includes("MK"))) {
    pending = null;
    press(frame, "DRC");
  } else if (
    target.value?.cmd === "DRC" &&
    !run.value.result &&
    ["MP", "MK"].includes(edges[0])
  ) {
    if (pending && pending.key !== edges[0] && attacks.includes(pending.key)) {
      pending = null;
      press(frame, "DRC");
    } else if (pending) {
      send(pending.frame, pending.key);
      pending = null;
    } else pending = { key: edges[0], frame };
  } else press(frame, edges.length > 1 ? edges.join("+") : edges[0]);
}
let retryHeld = false;
function key(e) {
  if (choosing.value || configuring.value || props.blocked || editing.value)
    return;
  if (
    e.type === "keydown" &&
    (e.ctrlKey ||
      e.altKey ||
      e.metaKey ||
      e.target.closest("textarea,input") ||
      (e.target.closest(".routes") &&
        ["Space", "Enter", "ArrowDown", "ArrowUp"].includes(e.code)))
  )
    return;
  const action = keymap.value.get(e.code);
  if (!action) return;
  e.preventDefault();
  if (e.repeat) return;
  device.value = "keyboard";
  update(e.code, e.type === "keydown" ? [action] : []);
}
watch(configuring, () => {
  clear();
  padReady = false;
});
function clear() {
  retryHeld = false;
  sources.clear();
  held.value = [];
  dir.value = 5;
  reset();
}
watch(() => props.blocked, clear);
watch(editing, clear);
function gamepad() {
  const g = standardPad();
  pad.value = !!g;
  if (!g && !sources.has("pad")) {
    padReady = true;
    return;
  }
  const keys = padActions(g, profile.value);
  if (!padReady) {
    padReady = !keys.length;
    return;
  }
  if (keys.length) device.value = "pad";
  update("pad", keys);
}
function tick() {
  if (
    !props.blocked &&
    !configuring.value &&
    !choosing.value &&
    !editing.value &&
    !document.hidden &&
    document.hasFocus()
  ) {
    const frame = (now.value = clock());
    if (demo.value !== null) preview(frame);
    else {
      gamepad();
      flush(frame);
      if (current.value && !pending) send(frame);
    }
  }
  raf = requestAnimationFrame(tick);
}
onMounted(() => {
  window.addEventListener("keydown", key);
  window.addEventListener("keyup", key);
  window.addEventListener("blur", clear);
  raf = requestAnimationFrame(tick);
});
onUnmounted(() => {
  cancelAnimationFrame(raf);
  window.removeEventListener("keydown", key);
  window.removeEventListener("keyup", key);
  window.removeEventListener("blur", clear);
});
const directions = [
  ["L", "U"],
  ["U"],
  ["U", "R"],
  ["L"],
  [],
  ["R"],
  ["L", "D"],
  ["D"],
  ["R", "D"],
];
function touch(e) {
  const el = e.currentTarget;
  if (e.type === "pointerdown") el.setPointerCapture(e.pointerId);
  if (!el.hasPointerCapture(e.pointerId)) return;
  const b = el.getBoundingClientRect();
  const cell = (v) => Math.min(2, Math.max(0, Math.floor(v * 3)));
  const n =
    cell((e.clientX - b.left) / b.width) +
    3 * cell((e.clientY - b.top) / b.height);
  update(e.pointerId, directions[n]);
}
function attack(e, k) {
  e.currentTarget.setPointerCapture(e.pointerId);
  update(e.pointerId, [k]);
}
function glyphs(cmd, i) {
  if (cmd === "DRC") return modern.value ? ["DRC"] : ["MP", "MK"];
  if (modern.value) {
    const m = modernOption(inputs, cmd, i);
    if (!m) return [];
    return [
      ...(m.auto ? ["Assist"] : m.dir.split("").map((n) => arrows[n])),
      m.key,
    ];
  }
  return [...cmd.slice(0, -2)].map((n) => arrows[n]).concat(cmd.slice(-2));
}
const progress = computed(() => {
  const cmd = target.value?.cmd;
  if (!cmd || cmd === "DRC" || run.value.result) return 0;
  if (modern.value) {
    const m = modernOption(inputs, cmd, run.value.step);
    if (!m) return 0;
    if (m.auto) return Number(held.value.includes("Assist"));
    if (m.dir.length === 1) return Number(dir.value === Number(m.dir));
  }
  if (cmd.length === 3) return dir.value === Number(cmd[0]) ? 1 : 0;
  if (motion(path, now.value) === cmd.slice(0, -2)) return 3;
  return dir.value === Number(cmd[1]) && path.at(-2)?.dir === 2
    ? 2
    : dir.value === 2
      ? 1
      : 0;
});

const choices = computed(() =>
  available.value.map((code) => [code, code.replaceAll(" ", "  ›  ")]),
);
const choosing = ref(false);
function choose(code) {
  selected.value = code;
  change();
  mappingNote.value = "";
}
</script>
<template>
  <section class="practice">
    <div class="topline">
      <h2>连段练习</h2>
      <button class="setKeys" @click="configuring = true" aria-label="按键设置">
        {{ modes[settings.mode] }}{{ settings.selected[settings.mode] || "" }} ·
        按键
      </button>
      <ButtonSettings
        v-if="configuring"
        :settings="settings"
        @close="configuring = false"
        @save="applySettings"
      />
      <button v-if="who !== 'Elena'" @click="$emit('elena')">
        艾莲娜示例 ↗
      </button>
      <button
        @click="
          speed = speed === 1 ? 0.5 : speed === 0.5 ? 0.75 : 1;
          clear();
          streak = 0;
        "
      >
        {{ speed }}×
      </button>
      <button @click="reset()" :title="hint('Retry')">
        <UiIcon name="RotateCcw" /> 重试
      </button>
    </div>
    <small v-if="mappingNote">{{ mappingNote }}</small>
    <div v-if="!route.length" class="box">
      {{
        routes.size
          ? "当前预设没有完整的现代指令，请切换经典操作或角色。"
          : "该角色暂无可用帧表，请切换角色。"
      }}
    </div>
    <template v-else>
      <div class="choose">
        <LabList
          class="routes"
          release-focus
          title="选择连段"
          :items="choices"
          :model-value="selected"
          @open="
            choosing = true;
            clear();
            padReady = false;
          "
          @close="choosing = false"
          @update:model-value="choose"
        />
        <button @click="toggleDemo" :disabled="editing">
          {{ demo !== null ? "停止" : "节奏示范" }}
        </button>
        <button
          @click="
            editing = !editing;
            draft = selected;
            error = '';
          "
        >
          {{ editing ? "收起" : "自定义" }}
        </button>
      </div>
      <form v-if="editing" @submit.prevent="save">
        <input
          v-model="draft"
          aria-label="输入连段"
          placeholder="2MP > DRC, 5MK, 2HP"
        />
        <button>开始</button>
        <small
          >用空格分隔站立、下蹲普通技和 DRC，最后可接 214 或 236 必杀技。</small
        >
        <small v-if="error" class="miss">{{ error }}</small>
      </form>
      <div class="layout">
        <section class="box sequence">
          <h3>
            连段面板 <span>{{ run.step }} / {{ route.length }}</span>
          </h3>
          <div
            v-for="(step, i) in route"
            class="step"
            :class="{
              done: i < run.step,
              pulse: demo !== null && i === run.step - 1,
              live: i === run.step,
              wrong: i === run.step && run.result,
            }"
          >
            <em>{{ i < run.step ? "✓" : String(i + 1).padStart(2, "0") }}</em>
            <b>{{ step.cmd }}</b>
            <span class="glyphs"
              ><i v-for="g in glyphs(step.cmd, i)" :class="g">{{
                short[g] || g
              }}</i></span
            >
            <small
              >{{ step.type }}<br v-if="i" />{{
                i
                  ? (step.estimated ? "≈" : "") +
                    step.min +
                    "–" +
                    step.max +
                    "F"
                  : ""
              }}</small
            >
          </div>
        </section>
        <section class="box history">
          <h3>输入历史 <span>帧</span></h3>
          <div v-for="(row, i) in log.slice(0, 9)" class="record">
            <strong>{{ arrows[row.dir] }}</strong>
            <span class="glyphs"
              ><i v-for="k in row.attacks" :class="k">{{
                short[k] || k
              }}</i></span
            >
            <small>{{
              Math.min(
                999,
                Math.max(1, (i ? log[i - 1].frame : now) - row.frame),
              )
            }}</small>
          </div>
          <p v-if="!log.length">等待输入</p>
        </section>
        <section class="box rhythm" :class="status">
          <div class="score">
            <strong>{{ status }}</strong><span
              >成功 {{ wins }} / {{ tries }}　连胜 {{ streak }}</span
            >
          </div>
          <div class="beat" v-if="range">
            <i
              v-for="n in range.b + 1"
              :class="{
                valid: n - 1 >= range.a,
                past: n - 1 < ticks,
                cursor: n - 1 === ticks,
              }"
            ></i>
          </div>
          <div v-else class="beat">
            <i v-for="n in 32" :class="{ valid: run.result === 'success' }"></i>
          </div>
          <div class="hint" aria-live="polite">
            <template v-if="demo !== null"
              >{{ run.step ? route[run.step - 1].cmd : "准备" }}　·　{{
                spacing
              }}</template
            >
            <template v-else-if="run.reason"
              >{{ run.reason }} · 重按起手再试</template
            >
            <template v-else-if="run.result">连段完成 · 再来一次</template>
            <template v-else-if="range"
              >{{ target.cmd }}　{{
                ticks < range.a
                  ? "再等 " + (range.a - ticks) + "F"
                  : "剩 " + (range.b - ticks + 1) + "F"
              }}　·　上次按键后 {{ range.a }}–{{ range.b }}F</template
            >
            <template v-else
              >输入 {{ route[0].cmd }} 开始 · 绿色区域内按下一招</template
            >
          </div>
        </section>
        <section class="box receipt">
          <h3>指令判定 <span>1P　面向右</span></h3>
          <div
            v-for="(step, i) in route"
            class="checkrow"
            :class="{ passed: i < run.step, waiting: i > run.step }"
          >
            <span class="glyphs"
              ><i
                v-for="(g, j) in glyphs(step.cmd, i)"
                :class="[g, { lit: i === run.step && j < progress }]"
                >{{ short[g] || g }}</i
              ></span
            >
            <small>{{
              run.times[i] != null && i ? run.times[i] + "F" : ""
            }}</small>
            <b>{{
              i < run.step
                ? demo !== null
                  ? "DEMO"
                  : "SUCCESS"
                : i === run.step
                  ? run.result
                    ? "MISS"
                    : "NEXT"
                  : ""
            }}</b>
          </div>
        </section>
        <section
          class="box pad"
          @lostpointercapture="update($event.pointerId, [])"
          @contextmenu.prevent
        >
          <h3>
            输入控制
            <span>{{
              device === "pad" && pad
                ? "手柄已连接"
                : ["U", "L", "D", "R"].map(hint).join(" ")
            }}</span>
          </h3>
          <div class="keypad">
            <div
              class="stick"
              @pointerdown.prevent="touch"
              @pointermove="touch"
            >
              <span
                v-for="n in [7, 8, 9, 4, 5, 6, 1, 2, 3]"
                :class="{ lit: n === dir }"
                >{{ arrows[n] }}</span
              >
            </div>
            <div class="keys">
              <button
                v-for="k in inputButtons"
                :class="[k, { lit: held.includes(k) }]"
                @pointerdown.prevent="attack($event, k)"
              >
                {{ short[k] || k }}<small>{{ hint(k) }}</small>
              </button>
              <button
                class="rush"
                :class="{ lit: held.includes('DRC') }"
                @pointerdown.prevent="attack($event, 'DRC')"
              >
                DRC · {{ hint("DRC") }}
              </button>
            </div>
          </div>
        </section>
      </div>
      <details>
        <summary>按键与判定规则 · 60 帧 / 秒</summary>
        <p>
          {{
            modern
              ? "现代操作按角色帧表匹配轻、中、重、必杀和辅助键。辅助需按住再按攻击键，连段仍需逐步输入。"
              : "经典操作使用轻中重拳和轻中重脚。"
          }}按
          {{ hint("Retry") }} 重试。触屏可在方向盘上滑动，同时用另一只手点攻击。
        </p>
        <p>
          绿冲取消用回中或前方向加
          {{
            hint("DRC")
          }}，也可以快速前前。键盘方向键在未分配其他功能时可用，手柄左摇杆始终控制方向。
        </p>
        <p>
          连段面板相对上一招实际启动计帧，绿色节奏条相对上一按键计帧。目押可提前
          4F 缓冲。≈ 表示按 FAT
          命中停顿、确认窗口、硬直和绿冲帧差估算。绿冲攻击加
          4F。以近身、普通命中、资源充足为前提，不计算推远、浮空与特殊状态。
        </p>
        <p>
          练习采用严格方向顺序。四分之一圈从斜方向到攻击限 12F，末方向到攻击限
          5F，前前限 11F。按键容差和取消窗口未逐招实机校准。
        </p>
      </details>
    </template>
  </section>
</template>
<style scoped>
.practice {
  --aqua: #68efcf;
  --line: #41384e;
  --ink: #14101e;
  font-variant-numeric: tabular-nums;
  margin-top: 18px;
}
.topline,
.choose,
.score,
.record,
.step,
.checkrow,
h3,
form {
  display: flex;
  align-items: center;
  gap: 10px;
}
h2,
h3 {
  margin: 0;
}
h2 {
  font-size: 21px;
  margin-right: auto;
}
.topline button,
.choose button:not(.routes),
form button {
  color: var(--gold);
  padding: 0 10px;
  background: #2e243a;
  border-radius: 9px;
  min-height: 36px;
}
.choose > button:not(.routes) {
  flex-shrink: 0;
}
.choose,
form {
  margin: 12px 0;
}
form {
  flex-wrap: wrap;
}
form small {
  width: 100%;
}
.choose :deep(.routes),
input {
  min-width: 0;
  flex: 1 1 0;
  background: #231d30;
  color: #fff;
  border: 1px solid #534163;
  padding: 12px;
  border-radius: 9px;
  font:
    bold 15px ui-monospace,
    monospace;
}
.layout {
  display: grid;
  grid-template-columns: 0.65fr 1.3fr 1.25fr;
  grid-template-areas: "history sequence rhythm" "receipt receipt pad";
  gap: 12px;
  align-items: stretch;
}
.box {
  background: linear-gradient(125deg, #282033, #1d1827);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 14px;
  min-width: 0;
}
.history {
  overflow: hidden;
  grid-area: history;
  background: #191422;
}
.sequence {
  grid-area: sequence;
}
.receipt {
  grid-area: receipt;
}
.pad {
  grid-area: pad;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}
h3 {
  font-size: 14px;
  letter-spacing: 1px;
  justify-content: space-between;
  margin-bottom: 10px;
}
h3 span,
.score span,
small,
.history p {
  font-size: 12px;
  color: #bcb0c9;
  font-weight: 500;
  letter-spacing: 0;
}
.step {
  border-left: 3px solid transparent;
  min-height: 54px;
  padding: 5px 8px;
  margin: 3px 0;
  border-radius: 3px;
  background: #181420;
  color: #d0c6dd;
}
.step em {
  font: bold 12px monospace;
  color: #9485a8;
}
.step b {
  font:
    800 17px ui-monospace,
    monospace;
  min-width: 50px;
}
.step small {
  text-align: right;
  margin-left: auto;
  line-height: 1.45;
}
.live {
  color: #ffcd83;
  border-color: currentColor;
  background: linear-gradient(100deg, #5d3f29, #312531);
}
.step.pulse {
  background: #195548;
  color: white;
}
.done em,
.done b,
.passed b {
  color: var(--aqua);
}
.done {
  border-color: var(--aqua);
}
.wrong,
.miss,
.MISS strong,
.MISS .hint {
  color: #ff8995;
}
.glyphs {
  display: flex;
  align-items: center;
  gap: 3px;
}
.glyphs i {
  display: grid;
  place-items: center;
  font: bold 19px system-ui;
  font-style: normal;
  min-width: 15px;
}
.glyphs i[class*="P"],
.glyphs i[class*="K"],
.glyphs i.Light,
.glyphs i.Medium,
.glyphs i.Heavy,
.glyphs i.Assist,
.glyphs i.DRC {
  font: 900 11px system-ui;
  color: #130d1d;
  background: var(--button);
  border-radius: 50%;
  width: 25px;
  height: 25px;
  box-shadow: inset 0 -3px #0003;
}
.Light,
.LP,
.LK {
  --button: #70ceff;
}
.Medium,
.MP,
.MK {
  --button: #ffcd78;
}
.Heavy,
.HP,
.HK {
  --button: #fd7f9c;
}
.DRC {
  --button: var(--aqua);
}
.record {
  height: 26px;
  gap: 6px;
}
.record strong {
  width: 18px;
  text-align: center;
}
.record .glyphs i[class] {
  width: 21px;
  height: 21px;
  font-size: 10px;
}
.record small,
.checkrow small {
  margin-left: auto;
}
.record:first-of-type {
  color: var(--gold);
}
.rhythm {
  grid-area: rhythm;
  display: flex;
  flex-direction: column;
  justify-content: center;
  background: #292235;
}
.score {
  justify-content: space-between;
  flex-wrap: wrap;
}
.score strong {
  font: italic 900 clamp(26px, 3vw, 42px)/1 system-ui;
  letter-spacing: -1px;
}
.READY strong,
.WAIT strong {
  color: var(--gold);
}
.DEMO strong,
.NOW strong,
.COMBO strong {
  color: var(--aqua);
}
.beat {
  display: flex;
  gap: 2px;
  margin: 22px 0 15px;
  height: 38px;
}
.beat i {
  background: #524660;
  flex: 1;
  transform: skew(-6deg);
  border-radius: 2px;
}
.beat .valid {
  background: var(--aqua);
}
.beat .past {
  opacity: 0.5;
}
.beat .cursor {
  background: white;
  outline: 1px solid #15111c;
  transform: skew(-6deg) scaleY(1.32);
}
.hint {
  font-size: 13px;
  line-height: 1.6;
}
.checkrow {
  height: 41px;
  padding: 0 10px;
  background: #16131e;
  border-bottom: 1px solid #372f42;
}
.checkrow b {
  min-width: 74px;
  text-align: right;
  font: italic 900 15px system-ui;
  color: var(--gold);
}
.passed {
  background: linear-gradient(100deg, #1d242d, #19403e);
}
.passed b {
  color: var(--aqua);
}
.waiting {
  opacity: 0.48;
}
.lit {
  color: var(--aqua);
}
.keypad {
  display: flex;
  justify-content: center;
  gap: 14px;
  align-items: center;
}
.stick,
.keys {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px;
  flex: 1;
}
.stick {
  padding: 5px;
  aspect-ratio: 1;
  border-radius: 20px;
  background: #130f1c;
  max-width: 170px;
  cursor: crosshair;
}
.stick span {
  display: grid;
  place-items: center;
  font-size: 21px;
  border-radius: 10px;
}
.stick .lit {
  background: #214344;
}
.keys button {
  background: var(--button);
  border-radius: 45%;
  color: #18111e;
  font-weight: 900;
  padding: 0;
  aspect-ratio: 1;
  min-height: 0;
  box-shadow: inset 0 -4px #0004;
}
.keys small {
  display: block;
  font-size: 10px;
  color: #211728;
}
.keys .rush {
  background: var(--aqua);
  border-radius: 8px;
  grid-column: 1/-1;
  aspect-ratio: auto;
  min-height: 36px;
}
.keys .lit {
  outline: 2px solid white;
  transform: translateY(2px);
  filter: brightness(1.25);
}
details {
  color: var(--sub);
  font-size: 13px;
  margin-top: 15px;
  cursor: pointer;
}
@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr 1fr;
    grid-template-areas: "sequence history" "rhythm rhythm" "receipt pad";
  }
  .rhythm {
    padding: 12px 16px;
  }
  .beat {
    height: 22px;
    margin: 10px 0;
  }
}
@media (max-width: 690px) {
  .practice {
    margin-top: 8px;
  }
  .topline,
  .choose {
    gap: 5px;
  }
  h2 {
    font-size: 17px;
  }
  .topline button,
  .choose button:not(.routes) {
    font-size: 12px;
    padding: 0 7px;
  }
  .choose {
    margin: 7px 0;
  }
  .choose :deep(.routes) {
    font-size: 13px;
    padding: 9px;
  }
  .layout {
    grid-template-columns: minmax(0, 1fr) 103px;
    grid-template-areas: "sequence history" "rhythm rhythm" "receipt receipt" "pad pad";
    gap: 7px;
  }
  .box {
    padding: 9px;
  }
  h3 {
    font-size: 12px;
    margin-bottom: 6px;
  }
  .step {
    min-height: 39px;
    gap: 5px;
    padding: 2px 4px;
  }
  .step b {
    font-size: 14px;
    min-width: 0;
  }
  .step small {
    font-size: 10px;
  }
  .step .glyphs {
    display: none;
  }
  .record {
    gap: 2px;
    height: 18px;
    font-size: 13px;
  }
  .record .glyphs {
    gap: 1px;
  }
  .record .glyphs i[class] {
    width: 17px;
    height: 17px;
    font-size: 8px;
  }
  .record small {
    font-size: 10px;
  }
  .beat {
    height: 17px;
    margin: 7px 0;
  }
  .hint {
    font-size: 12px;
  }
  .checkrow {
    height: 29px;
  }
  .checkrow b {
    font-size: 13px;
  }
  .stick,
  .keys {
    max-width: 138px;
  }
  .pad {
    position: relative;
    background: #241e2e;
    z-index: 1;
  }
  .receipt {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 2px;
  }
  .receipt h3 {
    grid-column: 1/-1;
  }
  .checkrow {
    gap: 1px;
    padding: 0 4px;
  }
  .checkrow b {
    min-width: 0;
    font-size: 11px;
  }
  .checkrow small {
    font-size: 10px;
    margin-right: 4px;
  }
  .checkrow .glyphs {
    gap: 0;
  }
  .checkrow .glyphs i {
    font-size: 13px;
    min-width: 12px;
  }
  .checkrow .glyphs i.LP,
  .checkrow .glyphs i.LK,
  .checkrow .glyphs i.MP,
  .checkrow .glyphs i.MK,
  .checkrow .glyphs i.HP,
  .checkrow .glyphs i.HK {
    width: 18px;
    height: 18px;
    font-size: 10px;
  }
  .record:nth-of-type(n + 9) {
    display: none;
  }
  .pad h3 {
    display: none;
  }
}
.Assist {
  --button: #baa0ff;
}
.SP {
  --button: #68efcf;
}
.keys .Assist {
  grid-column: span 2;
  aspect-ratio: auto;
  border-radius: 12px;
}
.topline {
  flex-wrap: wrap;
}
.setKeys {
  border: 1px solid #765776;
}
.keys button small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 46px;
  margin: auto;
}
@media (max-width: 520px) {
  .topline h2 {
    font-size: 15px;
  }
  .topline button {
    font-size: 11px;
    padding: 0 5px;
  }
  .checkrow .glyphs i:is(.Light, .Medium, .Heavy, .Assist, .SP, .DRC) {
    font-size: 9px;
    min-width: 19px;
    height: 19px;
  }
}
@media (max-width: 400px) {
  .choose {
    flex-wrap: wrap;
  }
  .choose :deep(.routes) {
    flex-basis: 100%;
  }
  .choose > button:not(.routes) {
    flex: 1;
  }
}
</style>
