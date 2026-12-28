<script setup>
import { ref, computed, watch, onUnmounted } from "vue";
import LabList from "./LabList.vue";
import Picker from "./Picker.vue";
import UiIcon from "./UiIcon.vue";
import db from "./library.json";
import { simulate } from "./spar";
const props = defineProps(["config", "shapes", "data", "source"]);
const emit = defineEmits(["record", "reset", "read"]);
const windowScroll = () => window.scrollTo(0, 0);
const c = computed(() => props.config);
const pick = ref(null),
  frame = ref(0),
  hurt = ref(true),
  attack = ref(true);
const names = ["未相交", "己方先触及", "对手先触及", "同帧相交"];
const options = (who) =>
  [...Object.keys(props.data[who]?.moves || {}), "站立", "蹲守"].map((k) => [
    k,
    k + " " + (db.aliases[k] || ""),
  ]);
function choose(who) {
  const p = c.value.players[pick.value];
  p.who = who;
  if (!options(who).some(([k]) => k === p.cmd)) p.cmd = options(who)[0][0];
  pick.value = null;
}
const solve = (conf) => simulate(props.data, props.shapes, conf);
const run = computed(() => solve(c.value));
const pair = computed(() => run.value?.frames[frame.value]);
const caption = computed(() =>
  run.value
    ? names[run.value.result] +
      (run.value.at === null ? "" : " · 第 " + (run.value.at + 1) + "F")
    : "缺少样本或双方已穿越",
);
const delays = [-6, -3, 0, 3, 6];
function adjust(d, lag) {
  const p = c.value.players.map((v, i) => ({
    ...v,
    wait: Math.min(
      30,
      v.wait + (i === 0 ? Math.max(0, lag) : Math.max(0, -lag)),
    ),
  }));
  return { ...c.value, d, players: p };
}
const map = computed(() =>
  [-30, -15, 0, 15, 30].map((offset) => {
    const d = Math.round((c.value.d + offset) * 10) / 10;
    return {
      d,
      cells: delays.map((lag) =>
        d > 0 &&
        d <= 500 &&
        c.value.players[lag > 0 ? 0 : 1].wait + Math.abs(lag) <= 30
          ? solve(adjust(d, lag))?.result
          : null,
      ),
    };
  }),
);
let timer;
const playing = ref(false);
function stop() {
  clearInterval(timer);
  playing.value = false;
}
function play() {
  if (playing.value) return stop();
  frame.value = 0;
  playing.value = true;
  timer = setInterval(() => {
    if (frame.value >= run.value.frames.length - 1) return stop();
    frame.value++;
  }, 65);
}
watch(
  run,
  (r) => {
    stop();
    frame.value = (r?.frames.length || 1) - 1;
  },
  { immediate: true },
);
onUnmounted(stop);
const width = computed(() => {
  const d = c.value.d;
  return Math.max(
    410,
    d + 280,
    ...(run.value?.frames || []).flatMap((ps) =>
      ps.map((p) => 2 * Math.abs(p.x - d / 2) + 200),
    ),
  );
});
const setting = computed(
  () =>
    c.value.players
      .map(
        (p) =>
          (db.fighters[p.who] || p.who) +
          " " +
          (p.wait ? p.step + p.wait + "F → " : "") +
          p.cmd,
      )
      .join(" vs ") +
    " · " +
    c.value.d +
    " 距离 · " +
    caption.value,
);
</script>
<template>
  <div class="heading">
    <h2>交互沙盘</h2>
    <button
      @click="
        stop();
        emit('reset');
      "
    >
      <UiIcon name="RotateCcw" /> 重置
    </button>
  </div>
  <button v-if="source" class="link" @click="emit('read')">
    ← {{ source.id }} · 第 {{ source.r + 1 }} 局 · 来源帧
    {{ source.frame }}　返回原局
  </button>
  <p v-if="source">
    已带入角色和横距。双方从地面重新行动，未继承原局硬直、空中状态或绿冲惯性。
  </p>
  <div class="plate">
    <div class="between">
      <b>{{ caption }}</b><button @click="c.swap = !c.swap">左右镜像</button>
    </div>
    <svg
      v-if="pair"
      class="plot"
      :viewBox="[-(width - c.d) / 2, -210, width, 238].join(' ')"
    >
      <g
        :transform="
          c.swap ? 'translate(' + c.d + ' 0) scale(-1 -1)' : 'scale(1 -1)'
        "
      >
        <path
          v-for="n in 14"
          :d="'M' + (n * 50 - 200) + ' 0v200'"
          stroke="#342f42"
        />
        <path d="M-180 0H700" stroke="#92849b" />
        <path
          v-if="c.wall < 140"
          :d="'M' + (c.d + c.wall) + ' 0v180'"
          stroke="#ffc983"
          stroke-width="3"
        />
        <g
          v-for="(p, i) in pair"
          :transform="'translate(' + p.x + ' 0) scale(' + (i ? -1 : 1) + ' 1)'"
        >
          <g
            v-for="(list, j) in [hurt ? p.hurt : [], attack ? p.strike : []]"
            :fill="j ? '#ff6652' : i ? '#c6a4fc' : '#63e2da'"
            :stroke="j ? '#ff6652' : i ? '#c6a4fc' : '#63e2da'"
          >
            <rect
              v-for="[l, r, b, t] in list"
              :x="l"
              :y="b"
              :width="r - l"
              :height="t - b"
              fill-opacity=".23"
              stroke-width="2"
            />
          </g>
          <circle cy="-10" r="5" :fill="i ? '#c6a4fc' : '#63e2da'" />
        </g>
      </g>
    </svg>
    <div v-if="pair" class="between">
      <button @click="play">
        <UiIcon :name="playing ? 'Pause' : 'Play'" /></button
      ><input
        aria-label="沙盘逐帧"
        type="range"
        min="0"
        :max="run.frames.length - 1"
        v-model.number="frame"
        @input="stop"
      /><span>{{ frame + 1 }}F</span
      ><button :class="{ link: attack }" @click="attack = !attack">
        攻击框</button
      ><button :class="{ link: hurt }" @click="hurt = !hurt">受击框</button>
    </div>
    <label class="between"
      >初始横距<input
        type="range"
        min="1"
        step="0.1"
        max="500"
        v-model.number="c.d" /><input
        type="number"
        min="1"
        step="0.1"
        max="500"
        :value="c.d"
        @change="c.d = Math.max(1, Math.min(500, +$event.target.value))"
    /></label>
  </div>
  <div class="duo">
    <div class="plate" v-for="(p, i) in c.players">
      <button
        class="between"
        @click="
          stop();
          pick = i;
        "
      >
        <b :class="i ? 'purple' : 'mint'"
          >{{ i ? "对手" : "己方" }} · {{ db.fighters[p.who] || p.who }}</b
        ><UiIcon name="ChevronDown" />
      </button>
      <LabList
        title="准备动作"
        :items="['站立', '蹲守', '前走', '后走'].map((k) => [k, k])"
        v-model="p.step"
      />
      <label class="between"
        ><input
          type="range"
          :aria-label="i ? '对手准备帧数' : '己方准备帧数'"
          min="0"
          :max="Math.max(p.wait, 30)"
          v-model.number="p.wait"
        />{{ p.wait }}F</label
      >
      <LabList title="随后动作" :items="options(p.who)" v-model="p.cmd" />
    </div>
  </div>
  <div class="between">
    <button class="link" @click="c.wall = c.wall === 300 ? 0 : 300">
      {{ c.wall === 0 ? "对手背靠版边" : "版中" }}
      <UiIcon name="Repeat2" /></button
    ><button
      class="primary"
      @click="
        stop();
        emit('record', setting);
      "
    >
      记入焚诀
    </button>
  </div>
  <div class="plate">
    <b>改变距离和出手时间</b>
    <p>负数让对手多等，正数让己方多等。点格子应用到上方。</p>
    <div class="matrix">
      <small>横距</small
      ><small v-for="n in delays">{{ n > 0 ? "+" : "" }}{{ n }}F</small>
      <template v-for="row in map"
        ><small>{{ row.d }}</small
        ><button
          v-for="(v, i) in row.cells"
          :disabled="v == null"
          :class="'heat' + v"
          @click="
            Object.assign(c, adjust(row.d, delays[i]));
            windowScroll();
          "
        >
          {{ ["空", "我", "敌", "同"][v] || "—" }}
        </button></template
      >
    </div>
  </div>
  <p>
    训练场普通技采样 · 每格 50，100 为 1
    游戏单位。红色为攻击框。只计算首次框体相交，空表示观察期内未相交。走速取帧表，走动沿用站姿框，版边仅限制对手原点后移。未模拟推挤、转身、取消、绿冲加速、防御或伤害。缺样本显示
    —。
  </p>
  <Picker
    v-if="pick !== null"
    mode="characters"
    :names="db.fighters"
    title="选择实验角色"
    :initial="c.players[pick].who"
    @choose="choose"
    @close="pick = null"
  />
</template>
<style scoped>
.matrix {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 4px;
  text-align: center;
  align-items: center;
}
.matrix button {
  border-radius: 6px;
  min-height: 36px;
  background: #383244;
}
.matrix .heat1 {
  background: #22655f;
}
.matrix .heat2 {
  background: #68488c;
}
.matrix .heat3 {
  background: #a26b3b;
}
.duo .plate {
  padding: 8px;
}
.trigger {
  margin: 4px 0;
}
</style>
