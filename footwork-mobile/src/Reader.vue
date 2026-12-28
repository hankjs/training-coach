<script setup>
import { ref, computed, watch, onUnmounted } from "vue";
import { normalize, state } from "./lab";
import db from "./library.json";
import UiIcon from "./UiIcon.vue";
import LocalFilm from "./LocalFilm.vue";
const props = defineProps([
  "clip",
  "actors",
  "session",
  "who",
  "similar",
  "experiments",
]);
const emit = defineEmits(["sandbox", "record", "compare", "experiment"]);
const mode = computed(() => props.session.mode);
const clip = computed(() => props.clip);
const track = ref(),
  error = ref(""),
  speed = ref(0.5),
  playing = ref(false),
  shown = ref(false);
const frame = computed({
  get: () => props.session.frame,
  set: (v) => (props.session.frame = v),
});
const range = computed(() => track.value?.rounds[clip.value.r]);
const start = computed(() =>
  mode.value === "整局"
    ? range.value[0]
    : Math.max(range.value[0], clip.value.t - 120),
);
const end = computed(() =>
  shown.value
    ? mode.value === "整局"
      ? range.value[1]
      : Math.min(range.value[1], clip.value.t + 84)
    : clip.value.t - 1,
);
let raf, stamp;
function pause() {
  playing.value = false;
  cancelAnimationFrame(raf);
}
function seek(t) {
  pause();
  frame.value = Math.max(start.value, Math.min(end.value, +t));
}
function play() {
  if (playing.value) return pause();
  if (frame.value >= end.value) frame.value = start.value;
  playing.value = true;
  const from = frame.value;
  stamp = performance.now();
  function tick(now) {
    frame.value = Math.min(
      end.value,
      from + Math.floor((now - stamp) * 0.06 * speed.value),
    );
    if (frame.value >= end.value) return pause();
    raf = requestAnimationFrame(tick);
  }
  raf = requestAnimationFrame(tick);
}
function reveal() {
  pause();
  shown.value = true;
  frame.value = clip.value.t - 1;
  play();
}
let req = 0;
watch(
  [clip, mode],
  async ([c], old) => {
    const n = ++req;
    pause();
    track.value = null;
    error.value = "";
    try {
      const r = await fetch("/lab/" + c.id + ".json");
      const v = await r.json();
      if (req !== n) return;
      track.value = v;
      shown.value =
        ["原局", "整局"].includes(mode.value) ||
        (!old.length && frame.value >= c.t);
      seek(!old.length && frame.value != null ? frame.value : start.value);
    } catch {
      if (n === req) error.value = "暂时无法读取该场轨迹";
    }
  },
  { immediate: true },
);
onUnmounted(() => {
  req++;
  pause();
});
const players = computed(() => [
  track.value.players[clip.value.side],
  track.value.players[1 - clip.value.side],
]);
const pair = computed(() => players.value.map((p) => state(p, frame.value)));
const distance = computed(
  () => Math.round(Math.abs(pair.value[1].x - pair.value[0].x) * 10) / 10,
);
const graph = computed(() => {
  const a = Math.max(range.value[0], frame.value - 90);
  const paths = players.value.map((p) =>
    Array.from({ length: frame.value - a + 1 }, (_, i) => state(p, a + i).x),
  );
  const all = paths.flat(),
    mid = (Math.min(...all) + Math.max(...all)) / 2;
  const span = Math.max(360, Math.max(...all) - Math.min(...all) + 84);
  return paths.map((list) =>
    list.map((x, i) => [
      160 + ((x - mid) * 300) / span,
      144 - 1.4 * (list.length - 1 - i),
    ]),
  );
});
function desc(p, i) {
  const who = i ? clip.value.other : props.who;
  return (
    { hit: "受击", block: "防御" }[p.stun] ||
    normalize(props.actors[who]?.cmd[p.id]) ||
    {
      1: "站",
      2: "站",
      4: "下蹲",
      5: "蹲",
      6: "起身",
      9: "前走",
      13: "后走",
      17: "前冲",
      18: "后撤",
      740: "绿冲",
    }[p.id] ||
    (p.id ? "#" + p.id : "未知")
  );
}
const between = computed(() =>
  clip.value.delta > 0
    ? "后移 " + clip.value.delta
    : clip.value.delta < 0
      ? "靠近 " + -clip.value.delta
      : "净位移为 0",
);
function context() {
  return {
    ...clip.value,
    frame: frame.value,
    d: distance.value,
    hidden: !shown.value,
    whole: mode.value === "整局",
  };
}
</script>
<template>
  <p v-if="error">{{ error }}</p>
  <template v-if="track">
    <div class="between">
      <b>{{ clip.id }} · 第 {{ clip.r + 1 }} 局 · {{ clip.side + 1 }}P</b
      ><span>来源帧 {{ frame }}</span>
    </div>
    <LocalFilm
      :key="clip.id"
      :replay="clip.id"
      :frame="frame"
      :playing="playing"
      :speed="speed"
      @pause="pause"
    />
    <div class="plate">
      <div class="between">
        <b class="mint">{{ db.fighters[who] }}</b><b
          >横距 {{ distance.toFixed(1) }}</b
        ><b class="purple">{{ db.fighters[clip.other] || clip.other }}</b>
      </div>
      <svg class="plot" viewBox="0 0 320 162" style="max-height: 132px">
        <defs>
          <linearGradient id="trail" x2="0" y2="1">
            <stop stop-color="#ffffff" stop-opacity=".16" />
            <stop offset="1" stop-color="white" />
          </linearGradient>
          <mask id="fade">
            <rect width="320" height="162" fill="url(#trail)" />
          </mask>
        </defs>
        <path
          v-for="n in 8"
          :d="'M0 ' + n * 18 + 'h320'"
          stroke="#302838"
          stroke-dasharray="3 4"
        />
        <text x="8" y="15" font-size="10" fill="#bdb0c2">
          过去 90F · 横向位置
        </text>
        <path
          :d="'M' + graph[0].at(-1)[0] + ' 144H' + graph[1].at(-1)[0]"
          stroke="#ffc983"
          stroke-dasharray="3 3"
        />
        <g v-for="(points, i) in graph" :stroke="i ? '#c6a4fc' : '#63e2da'">
          <polyline
            mask="url(#fade)"
            fill="none"
            stroke-width="3"
            :points="points.map((p) => p.join(',')).join(' ')"
          />
          <circle
            :cx="points.at(-1)[0]"
            cy="144"
            r="5"
            stroke-width="4"
            fill="#16111c"
          />
        </g>
      </svg>
      <div class="between">
        <span v-for="(p, i) in pair" :class="i ? 'purple' : 'mint'"
          >{{ desc(p, i) }} · {{ p.hp }} HP</span
        >
      </div>
      <input
        aria-label="来源帧"
        type="range"
        :min="start"
        :max="end"
        :value="frame"
        @input="seek($event.target.value)"
      />
      <div class="between">
        <button
          aria-label="重播"
          @click="
            seek(start);
            play();
          "
        >
          <UiIcon name="RotateCcw" /></button
        ><button @click="seek(frame - 1)">−1F</button
        ><button class="primary" @click="play">
          <UiIcon :name="playing ? 'Pause' : 'Play'" />
          {{ playing ? "暂停" : "播放" }}</button
        ><button @click="seek(frame + 1)">+1F</button
        ><button
          @click="
            pause();
            speed = speed === 1 ? 0.25 : speed * 2;
          "
        >
          {{ speed }}×
        </button>
      </div>
    </div>
    <div class="between">
      <button
        class="link"
        @click="
          pause();
          emit('sandbox', context());
        "
      >
        此帧进沙盘 <UiIcon name="ArrowRight" /></button
      ><button
        @click="
          pause();
          emit('record', context());
        "
      >
        记入焚诀
      </button>
    </div>
    <template v-if="!shown">
      <button class="primary full" @click="reveal">看原局后续</button>
      <p>
        播放会停在出手前一帧。对手还在靠近吗？先试自己的选择，再看后续。
      </p></template
    >
    <div v-else class="plate">
      <b
        >{{ clip.rush ? "起攻 · 绿冲后" : "立回" }} {{ clip.cmd }}　{{
          clip.result
        }}</b
      >
      <p>
        出手前横距 {{ clip.d }}。从 {{ clip.t - 12 }}F 到
        {{ clip.t - 1 }}F，对手{{ between }}。观察窗口 {{ clip.t }}–{{
          clip.until
        }}F{{
          clip.event
            ? "，首次新硬直出现在 " + clip.event + "F"
            : "，无法据此认定挥空"
        }}。
      </p>
      <div class="between">
        <button class="link" @click="seek(clip.t - 1)">回出手前</button
        ><button v-if="clip.event" @click="seek(clip.event)">跳到硬直</button
        ><button v-if="similar" @click="emit('compare')">相似局面对比</button>
      </div>
      <template v-if="experiments?.length">
        <p>
          以出手前的横距试
          {{ clip.cmd }}，只改步数。点开可改参数，试算不含对手抢招。
        </p>
        <button
          class="between"
          v-for="ex in experiments"
          @click="
            pause();
            emit('experiment', ex.config);
          "
        >
          {{ ex.label
          }}<span class="link">{{ ex.text }} <UiIcon name="ArrowRight" /></span>
        </button>
      </template>
      <p v-if="session.compare">{{ session.compare }}</p>
    </div>
  </template>
</template>
