<script setup>
import UiIcon from "./UiIcon.vue";
import { ref, computed, onMounted, onUnmounted } from "vue";
import { invoke, isTauri } from "@tauri-apps/api/core";
import questions, { topics, moves } from "./questions";
import { arena } from "./arena";
import "./style.css";

const board = ref(),
  menu = ref(false),
  sound = ref(localStorage.sound === "on");
const history = ref(JSON.parse(localStorage.footwork || "{}"));
const due = () =>
  questions.filter((q) => history.value[q.id]?.due <= Date.now());
const modes = [...topics, "混合", "复习"];
const mode = ref(0),
  index = ref(0),
  deck = ref([]),
  score = ref(0),
  done = ref(false);
const q = computed(() => deck.value[index.value]),
  options = ref([]),
  answer = ref("");
const correct = computed(() => q.value.choices[0]);
const progress = ref(0),
  speed = ref(1),
  playing = ref(false);
let draw, frame, audio;
function tone(ok) {
  if (!sound.value || !window.AudioContext) return;
  audio ??= new AudioContext();
  audio.resume();
  const o = audio.createOscillator(),
    g = audio.createGain(),
    t = audio.currentTime;
  o.type = "triangle";
  o.frequency.value = ok ? 435 : 180;
  o.frequency.exponentialRampToValueAtTime(ok ? 870 : 70, t + 0.1);
  g.gain.value = 0.16;
  g.gain.exponentialRampToValueAtTime(0.001, t + 0.23);
  o.connect(g).connect(audio.destination);
  o.start();
  o.stop(t + 0.24);
}
function mute() {
  sound.value = !sound.value;
  localStorage.sound = sound.value ? "on" : "off";
  tone(true);
}
function shuffle(a) {
  let b = [...a];
  for (let i = b.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [b[i], b[j]] = [b[j], b[i]];
  }
  return b;
}
function pool(i) {
  return i === 6 ? due() : questions.filter((x) => i === 5 || x.type === i);
}
function start(i, first = false) {
  const batch = pool(i);
  if (!batch.length) return;
  mode.value = i;
  deck.value = (first ? batch : shuffle(batch)).slice(0, 6);
  index.value = score.value = 0;
  done.value = menu.value = false;
  prepare();
}
function prepare() {
  window.scrollTo(0, 0);
  answer.value = "";
  options.value = shuffle(q.value.choices);
  play();
}
function stop() {
  cancelAnimationFrame(frame);
  playing.value = false;
}
function play(rate = 1) {
  stop();
  playing.value = true;
  speed.value = rate;
  progress.value = 0;
  const then = performance.now();
  function tick(now) {
    progress.value = Math.min(1, Math.max(0, ((now - then) * rate) / 2200));
    draw(q.value, progress.value);
    if (progress.value < 1) frame = requestAnimationFrame(tick);
    else {
      playing.value = false;
      if (answer.value) demonstrate();
    }
  }
  frame = requestAnimationFrame(tick);
}
function label(m) {
  return q.value.type === 1 ? (m === "low" ? "够得到" : "还差一点") : moves[m];
}
async function pick(m) {
  if (playing.value || answer.value) return;
  answer.value = m;
  const ok = m === correct.value,
    id = q.value.id;
  if (ok) score.value++;
  demonstrate();
  tone(ok);
  const prev = history.value[id]?.interval || 0;
  let days = ok ? Math.max(1, Math.min(14, prev * 2)) : 0;
  if (isTauri())
    try {
      days = await invoke("review", { interval: prev, correct: ok });
    } catch (e) {
      console.error(e);
    }
  history.value[id] = { interval: days, due: Date.now() + days * 86400000 };
  localStorage.footwork = JSON.stringify(history.value);
}
function demonstrate() {
  const start = performance.now();
  function tick(now) {
    const fraction = Math.min(1, Math.max(0, (now - start) / 480));
    draw(q.value, 1, fraction);
    if (fraction < 1) frame = requestAnimationFrame(tick);
  }
  frame = requestAnimationFrame(tick);
}
function next() {
  stop();
  if (index.value + 1 === deck.value.length) done.value = true;
  else {
    index.value++;
    prepare();
  }
}
function openMenu() {
  stop();
  menu.value = true;
}
function closeMenu() {
  menu.value = false;
  if (!done.value && progress.value < 1) play();
  else if (answer.value) draw(q.value, 1, 1);
}
onUnmounted(stop);
onMounted(() => {
  draw = arena(board.value);
  start(2, true);
});
</script>
<template>
  <main>
    <header>
      <strong>决策练习</strong>
      <button @click="mute" aria-label="切换音效">
        <UiIcon :name="sound ? 'Volume2' : 'VolumeX'" /> 音效
        {{ sound ? "开" : "关" }}
      </button>
      <button @click="openMenu">切换训练 <UiIcon name="Menu" /></button>
    </header>
    <template v-if="q">
      <section class="row">
        <b>{{ modes[mode] }}训练</b
        ><span
          >正确 {{ score }}　/　{{ index + 1 }}
          <small>共 {{ deck.length }} 题</small></span
        >
      </section>
      <div class="bars">
        <i v-for="n in deck.length" :class="{ lit: n <= index + 1 }"></i>
      </div>
    </template>
    <div class="stage">
      <canvas width="720" height="450" ref="board"></canvas>
      <div class="hud">
        <b>01　YOU</b><em>{{ playing ? "LIVE" : answer ? "DEMO" : "STOP" }}</em
        ><b>CPU　02</b>
      </div>
      <div class="timeline" :style="{ width: progress * 100 + '%' }"></div>
    </div>
    <template v-if="q">
      <div class="tools">
        <span
          >{{ q.record ? "排位改编" : "模拟演示" }} · {{ topics[q.type] }}</span
        >
        <button @click="play(0.5)" :class="{ on: playing && speed === 0.5 }">
          0.5× 慢放
        </button>
        <button @click="play()"><UiIcon name="RotateCcw" /> 重播</button>
      </div>
      <section v-if="done" class="summary">
        <small>本轮完成</small>
        <h1>{{ score }} / {{ deck.length }}</h1>
        <p>
          {{
            score === deck.length
              ? "全对！换个课题，看看能不能读出新的动作。"
              : "先复习刚才没看清的动作，再换课题。"
          }}
        </p>
        <button class="primary" v-if="due().length" @click="start(6)">
          复习 {{ due().length }} 题 <UiIcon name="ArrowRight" />
        </button>
        <button class="choice" @click="start(mode === 6 ? 5 : mode)">
          再练一轮
        </button>
      </section>
      <article v-else>
        <small
          >{{ answer ? "本题回顾" : playing ? "观察对手" : "轮到你了" }}　/　{{
            String(index + 1).padStart(2, "0")
          }}</small
        >
        <h2>{{ q.title }}</h2>
        <template v-if="!answer">
          <button
            class="choice"
            v-for="(m, i) in options"
            :key="m"
            :disabled="playing"
            @click="pick(m)"
          >
            <b>{{ "ABC"[i] }}</b>{{ label(m)
            }}<span><UiIcon name="ArrowUpRight" /></span>
          </button>
        </template>
        <template v-else>
          <div class="feedback" aria-live="polite">
            <b :class="{ miss: correct !== answer }"
              ><UiIcon v-if="correct === answer" name="Check" />{{
                correct === answer
                  ? "判断正确"
                  : "你选了「" + label(answer) + "」"
              }}</b
            >
            <h3>推荐 · {{ label(correct) }}</h3>
            <p>{{ q.note }}</p>
            <small v-if="q.type === 1"
              >绿线是模拟脚尖范围，橙线是对方前脚。仅练相对距离。</small
            >
            <small v-if="q.record">{{ q.record }}</small>
          </div>
          <button class="primary" @click="next">
            {{ index + 1 === deck.length ? "本轮结果" : "下一题" }}　<UiIcon
              name="ArrowRight"
            />
          </button>
        </template>
      </article>
    </template>
  </main>
  <div class="overlay" v-if="menu" @click.self="closeMenu">
    <section class="sheet">
      <div class="row">
        <h2>选择训练</h2>
        <button @click="closeMenu">返回 <UiIcon name="X" /></button>
      </div>
      <button
        v-for="(m, i) in modes"
        class="choice"
        :disabled="!pool(i).length"
        @click="start(i)"
      >
        {{ m
        }}<span>{{ pool(i).length }} 题　<UiIcon name="ArrowRight" /></span>
      </button>
      <p>
        每轮最多 6 题。错题可立即复习，答对后隔 1、2、4
        天逐步延长。进度保存在本机。
      </p>
      <small
        >站位与动作均为示意。排位题引用本地记录，情境目标为练习设定。</small
      >
    </section>
  </div>
</template>
