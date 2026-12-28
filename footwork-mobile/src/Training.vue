<script setup>
import UiIcon from "./UiIcon.vue";
import {
  ref,
  computed,
  onMounted,
  onActivated,
  onDeactivated,
  onUnmounted,
  nextTick,
} from "vue";
import Quiz from "./Quiz.vue";
import { arena } from "./arena";
import {
  reach,
  edge,
  length,
  modes,
  setup,
  initial,
  tick,
  verdict,
} from "./spacing";
const board = ref(),
  quiz = ref(false),
  mode = ref(0),
  guide = ref(false),
  speed = ref(1);
const phase = ref("ready"),
  cursor = ref(0),
  total = ref(0),
  result = ref(null),
  dir = ref(0);
const logs = ref(JSON.parse(localStorage.getItem("fen-spacing-1") || "[]"));
const blurb = [
  "自己走近，按一次下中脚。试着只用脚尖碰到防御，不限时。",
  "跟着他走 8 秒，尽量停在你的脚尖范围。先开标尺找感觉。",
  "他会在你靠近后出脚。试着引他踢空，松手会自动蹲防。",
];
let draw,
  plan,
  history = [],
  anim,
  last,
  carry,
  held,
  stickId,
  mark = 0,
  active = true;
const final = computed(() => !!result.value);
const replaying = computed(() => phase.value === "replay");
const recent = computed(() =>
  logs.value
    .filter(
      (x) =>
        x.m === mode.value &&
        x.guide === guide.value &&
        x.speed === speed.value,
    )
    .slice(-5),
);
const summary = computed(() => {
  const a = recent.value;
  if (!a.length) return "还没有记录";
  if (mode.value === 1)
    return (
      "平均在区内 " +
      Math.round(a.reduce((sum, x) => sum + x.score, 0) / a.length) +
      "%"
    );
  const n = (t) => a.filter((x) => x.outcome === t).length;
  return mode.value === 0
    ? "脚尖 " + n("ok") + "　偏近 " + n("near") + "　踢空 " + n("far")
    : "引空 " + n("bait") + "　防住 " + n("guard") + "　被踢 " + n("hit");
});
function render() {
  const s = history[cursor.value];
  if (!s || !draw) return;
  draw(
    {
      live: s,
      guide: guide.value || final.value,
      m: mode.value,
      range: reach,
      edge,
    },
    0,
  );
}
function clearKeys() {
  stickId = null;
  dir.value = 0;
  held = false;
}
function cancel() {
  cancelAnimationFrame(anim);
  clearKeys();
}
function reset(repeat = false) {
  cancel();
  if (!repeat || !plan) plan = setup(mode.value);
  history = [initial(plan)];
  cursor.value = total.value = mark = 0;
  result.value = null;
  phase.value = "ready";
  render();
}
function select(i) {
  mode.value = i;
  guide.value = i === 1;
  reset();
}
function finish(s) {
  cancel();
  phase.value = "end";
  result.value = verdict(s);
  mark =
    mode.value === 1
      ? history.reduce(
          (a, v, i) => (v.error > history[a].error ? i : a),
          history.length - 1,
        )
      : history.length - 1;
  cursor.value = mark;
  render();
  logs.value = [
    ...logs.value,
    {
      m: mode.value,
      speed: speed.value,
      guide: guide.value,
      outcome: s.done,
      score: (100 * s.ok) / length,
    },
  ].slice(-300);
  localStorage.setItem("fen-spacing-1", JSON.stringify(logs.value));
}
function advance(now) {
  const playback = replaying.value;
  carry +=
    Math.max(0, Math.min(100, now - last)) *
    (playback ? 0.5 : speed.value) *
    0.06;
  last = now;
  while (carry >= 1) {
    carry--;
    if (playback) {
      cursor.value++;
      if (cursor.value >= total.value) {
        phase.value = "end";
        render();
        return;
      }
    } else {
      const s = tick(plan, history[history.length - 1], dir.value, held);
      held = false;
      history.push(s);
      if (history.length > 720) history.shift();
      cursor.value = total.value = history.length - 1;
      if (s.done) {
        finish(s);
        return;
      }
    }
  }
  render();
  anim = requestAnimationFrame(advance);
}
function run(state = "live") {
  phase.value = state;
  last = performance.now();
  carry = 0;
  anim = requestAnimationFrame(advance);
}
function pause() {
  cancel();
  if (phase.value === "live") phase.value = "paused";
  if (replaying.value) phase.value = "end";
}
function replay() {
  if (replaying.value) {
    pause();
    return;
  }
  if (cursor.value === total.value || cursor.value === mark) cursor.value = 0;
  run("replay");
}
function seek(n) {
  pause();
  cursor.value = Math.max(0, Math.min(total.value, n));
  render();
}
function startMove(d) {
  if (final.value || quiz.value) return;
  dir.value = d;
  if (phase.value !== "live") run();
}
function strike() {
  if (mode.value || final.value || quiz.value) return;
  held = true;
  if (phase.value !== "live") run();
}
function moveFinger(e) {
  if (e.pointerId !== stickId) return;
  const box = e.currentTarget.getBoundingClientRect();
  const ratio = (e.clientX - box.left) / box.width;
  startMove(ratio < 0.43 ? -1 : ratio > 0.57 ? 1 : 0);
}
function down(e) {
  if (final.value || stickId !== null) return;
  e.currentTarget.setPointerCapture(e.pointerId);
  stickId = e.pointerId;
  moveFinger(e);
}
function up(e) {
  if (stickId === e.pointerId) {
    dir.value = 0;
    stickId = null;
  }
}
function key(e) {
  if (
    !active ||
    quiz.value ||
    final.value ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey
  )
    return;
  if (!["ArrowLeft", "ArrowRight", "KeyA", "KeyD", "KeyK"].includes(e.code))
    return;
  e.preventDefault();
  if (e.repeat) return;
  if (e.code === "KeyK") {
    if (e.type === "keydown") strike();
    return;
  }
  const d = ["KeyA", "ArrowLeft"].includes(e.code) ? -1 : 1;
  if (e.type === "keydown") startMove(d);
  else if (dir.value === d) dir.value = 0;
}
function toggleQuiz() {
  pause();
  quiz.value = !quiz.value;
  if (!quiz.value) nextTick(render);
}
function back() {
  if (quiz.value) {
    toggleQuiz();
    return true;
  }
  if (phase.value === "live" || replaying.value) {
    pause();
    return true;
  }
  return false;
}
defineExpose({ back });
function hide() {
  if (document.hidden) pause();
}
onMounted(() => {
  draw = arena(board.value);
  reset();
  window.addEventListener("blur", pause);
  document.addEventListener("visibilitychange", hide);
  window.addEventListener("keydown", key);
  window.addEventListener("keyup", key);
});
onActivated(() => {
  active = true;
  render();
});
onDeactivated(() => {
  active = false;
  pause();
});
onUnmounted(() => {
  cancel();
  window.removeEventListener("blur", pause);
  document.removeEventListener("visibilitychange", hide);
  window.removeEventListener("keydown", key);
  window.removeEventListener("keyup", key);
});
</script>
<template>
  <div v-if="quiz">
    <button class="return" @click="toggleQuiz">
      <UiIcon name="ArrowLeft" /> 回到操作练习</button
    ><Quiz />
  </div>
  <section class="lab" v-show="!quiz">
    <div class="top">
      <b>立回练习</b
      ><button @click="toggleQuiz">
        旧版题库 <UiIcon name="ArrowUpRight" />
      </button>
    </div>
    <div class="modes">
      <button
        v-for="(name, i) in modes"
        :key="name"
        :aria-pressed="mode === i"
        @click="select(i)"
      >
        {{ name }}
      </button>
    </div>
    <div class="arena">
      <canvas width="720" height="450" ref="board"></canvas>
      <div class="readout">
        <span>{{
          {
            ready: "准备",
            live: "进行中",
            paused: "已暂停",
            end: "回看",
            replay: "慢放",
          }[phase]
        }}</span>
        <b>{{
          mode === 1
            ? ((length - cursor) / 60).toFixed(1) + " s"
            : final
              ? "第 " + cursor + " 帧"
              : "2MK"
        }}</b>
      </div>
    </div>
    <template v-if="!final">
      <div class="settings">
        <button
          :aria-pressed="guide"
          @click="
            guide = !guide;
            render();
          "
          :disabled="phase !== 'ready'"
        >
          标尺 {{ guide ? "开" : "关" }}
        </button>
        <button
          :disabled="phase !== 'ready'"
          @click="speed = speed === 1 ? 0.65 : 1"
        >
          {{ speed === 1 ? "标准节奏" : "慢速 65%" }}
        </button>
        <button v-if="phase === 'live'" @click="pause">暂停</button>
        <button v-else-if="phase === 'paused'" @click="run()">继续</button>
        <button v-else @click="reset()">
          换一组 <UiIcon name="RotateCcw" />
        </button>
      </div>
      <p>{{ blurb[mode] }}</p>
      <div class="controls">
        <div
          class="pad"
          @contextmenu.prevent
          @pointerdown.prevent="down"
          @pointermove="moveFinger"
          @pointerup="up"
          @pointercancel="up"
          @lostpointercapture="up"
        >
          <span :class="{ lit: dir === -1 }"
            ><UiIcon name="ArrowLeft" /><small>后退</small></span
          ><i></i
          ><span :class="{ lit: dir === 1 }"
            ><UiIcon name="ArrowRight" /><small>前走</small></span
          >
        </div>
        <button
          v-if="mode === 0"
          class="kick"
          @contextmenu.prevent
          @pointerdown.prevent="strike"
          @click="
            (e) => {
              if (!e.detail) strike();
            }
          "
        >
          2MK<small>下中脚</small>
        </button>
        <button v-else-if="phase === 'ready'" class="kick" @click="run()">
          开始
        </button>
        <button v-else class="redo" @click="reset(true)">重置</button>
      </div>
      <small
        >按住方向移动，左右滑动换向，松手停步。{{
          guide
            ? mode === 2
              ? "橙线是他的脚程，白线是你的前脚。"
              : "绿色是脚尖区，白线是对手前脚。"
            : ""
        }}</small
      >
      <button
        v-if="phase === 'paused' && mode === 0"
        class="redo"
        @click="reset(true)"
      >
        从头重练
      </button>
    </template>
    <template v-else>
      <div class="review">
        <div class="transport">
          <button @click="replay">{{ replaying ? "暂停" : "½ 慢放" }}</button>
          <button @click="seek(cursor - 1)" aria-label="−1 帧">
            <UiIcon name="StepBack" :size="17" /> 1F
          </button>
          <button @click="seek(mark)">关键帧</button>
          <button @click="seek(cursor + 1)" aria-label="+1 帧">
            <UiIcon name="StepForward" :size="17" /> 1F
          </button>
        </div>
        <div
          class="scrub"
          role="slider"
          aria-label="回看进度"
          tabindex="0"
          aria-valuemin="0"
          :aria-valuemax="total"
          :aria-valuenow="cursor"
          @keydown.left.prevent="seek(cursor - 1)"
          @keydown.right.prevent="seek(cursor + 1)"
          @pointerdown="
            (e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              seek(
                Math.round((total * e.offsetX) / e.currentTarget.clientWidth),
              );
            }
          "
          @pointermove="
            (e) => {
              if (e.currentTarget.hasPointerCapture(e.pointerId))
                seek(
                  Math.round((total * e.offsetX) / e.currentTarget.clientWidth),
                );
            }
          "
        >
          <i :style="{ width: (cursor / total) * 100 + '%' }"></i>
        </div>
        <h3>{{ result.title }}</h3>
        <p>{{ result.note }}</p>
        <div class="actions2">
          <button @click="reset(true)">重练同一组</button
          ><button @click="reset()">换一组 <UiIcon name="ArrowRight" /></button>
        </div>
      </div>
    </template>
    <div class="record">同设置近 {{ recent.length }} 次　{{ summary }}</div>
    <small>模拟距离与步速 · 60 帧/秒 · 仅练节奏和相对位置</small>
  </section>
</template>
<style scoped>
.lab {
  max-width: 520px;
  margin: auto;
  padding: 10px 15px 12px;
}
.top,
.readout,
.settings,
.transport,
.controls,
.actions2,
.pad,
.modes {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.top b {
  font-size: 21px;
}
.top button,
.return,
.settings button:first-child[aria-pressed="true"],
h3 {
  color: var(--gold);
}
.modes {
  background: #251e30;
  border-radius: 12px;
  padding: 4px;
  gap: 3px;
  margin: 6px 0 14px;
}
.modes button,
.actions2 button {
  flex: 1;
  font-weight: bold;
  border-radius: 9px;
}
.modes button[aria-pressed="true"],
.actions2 button:last-child,
.kick {
  background: var(--gold);
  color: #23141a;
}
.arena {
  position: relative;
  overflow: hidden;
  border-radius: 14px;
}
.readout {
  position: absolute;
  inset: 10px 14px auto;
  font-size: 13px;
}
.settings button,
.transport button {
  font-size: 13px;
  padding: 0 4px;
}
p {
  line-height: 1.55;
  margin: 5px 0 10px;
  color: #f2e7f3;
  font-size: 15px;
}
small {
  font-size: 12px;
  color: #b3aabc;
  display: block;
  line-height: 1.6;
}
.controls {
  gap: 16px;
  margin: 14px 0;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
}
.pad {
  background: #2d273b;
  border: 1px solid #584b68;
  border-radius: 22px;
  flex: 1;
  touch-action: none;
  overflow: hidden;
  gap: 0;
}
.pad span {
  flex: 1;
  text-align: center;
  font-size: 26px;
  padding: 14px 0;
}
.pad .lit {
  background: #705377;
  color: #ffe0ae;
}
.pad i {
  width: 12%;
  height: 5px;
  background: #635671;
  border-radius: 5px;
}
.pad span,
.pad i,
.kick small {
  pointer-events: none;
}
.kick,
.redo {
  width: 88px;
  height: 88px;
  border-radius: 50%;
  font-weight: 900;
  font-size: 18px;
  touch-action: none;
}
.kick {
  box-shadow: 0 5px #a05c42;
}
.kick small {
  color: #65383b;
}
.redo,
.actions2 button:first-child {
  background: #30263f;
}
.record {
  padding: 10px 0;
  margin-top: 14px;
  border-top: 1px solid #3e3347;
  font-size: 13px;
  color: var(--gold);
}
.scrub {
  position: relative;
  padding: 13px 0;
  touch-action: none;
}
.scrub:before,
.scrub i {
  content: "";
  position: absolute;
  height: 4px;
  top: 12px;
  background: #43334e;
  width: 100%;
  border-radius: 6px;
  pointer-events: none;
}
.scrub i {
  display: block;
  background: var(--gold);
}
.scrub i:after {
  content: "";
  float: right;
  width: 12px;
  height: 12px;
  background: var(--gold);
  border-radius: 50%;
  transform: translate(30%, -4px);
}
@media (max-height: 720px) {
  .lab {
    padding-top: 1px;
  }
  .modes,
  .controls {
    margin: 4px 0;
  }
  .arena {
    max-width: min(100%, 55vh);
    margin: auto;
  }
  .record {
    margin-top: 6px;
  }
  .kick,
  .redo {
    width: 72px;
    height: 72px;
  }
  .pad span {
    padding: 9px 0;
  }
  .modes button,
  .top button {
    min-height: 35px;
  }
}
</style>
