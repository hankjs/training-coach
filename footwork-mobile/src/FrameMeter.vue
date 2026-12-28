<script setup>
import { computed, ref } from "vue";
import { frameMeter } from "./frameMeter.js";
const props = defineProps({
  move: Object,
  clip: Object,
  index: Number,
  count: Number,
});
const emit = defineEmits(["seek", "pause"]);
const key = "film-offset:" + props.clip.file;
function saved() {
  try {
    const value = localStorage.getItem(key);
    if (
      value !== null &&
      Number.isInteger(+value) &&
      +value >= 0 &&
      +value < props.count
    )
      return +value;
  } catch {}
  return null;
}
const manual = ref(saved());
function align(value) {
  emit("pause");
  manual.value = value;
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, String(value));
  } catch {}
}
const meter = computed(() =>
  frameMeter(props.move, props.clip, props.count, manual.value),
);
const page = computed(() => Math.floor(props.index / 50) * 50);
const size = computed(() => Math.min(50, props.count - page.value));
const labels = {
  startup: "启动",
  active: "判定",
  gap: "间隔",
  recovery: "收招",
  neutral: "片段",
};
const phase = computed(() => meter.value.cells[props.index]);
const position = computed(() =>
  phase.value === "neutral"
    ? props.index + 1
    : props.index - meter.value.offset + 1,
);
const legend = computed(() =>
  Object.keys(labels).filter(
    (k) => k !== "neutral" && meter.value.cells.includes(k),
  ),
);
function jump(k) {
  emit("seek", meter.value.cells.indexOf(k));
}
</script>
<template>
  <div class="meter">
    <div class="summary">
      <strong :class="phase">{{ labels[phase] }} · {{ position }}F</strong>
      <span v-if="meter.offset !== null"
        >发生 {{ move.start }}F · 持续 {{ move.active }} · 收招
        {{ move.end ?? "—" }}</span
      >
      <span v-else
        >{{ meter.canAlign ? "起点待对齐" : "暂无固定分段" }} · 每格 1 帧</span
      >
    </div>
    <div class="track">
      <div
        v-for="n in 50"
        :key="n"
        class="tick"
        :class="[
          meter.cells[page + n - 1] || 'empty',
          { current: index === page + n - 1 },
        ]"
      >
        <span v-if="n <= size && (n === 1 || n % 10 === 0)">{{
          page + n
        }}</span>
      </div>
      <input
        type="range"
        min="0"
        :max="size - 1"
        :value="index - page"
        aria-label="片段帧"
        :aria-valuetext="index + 1 + ' 帧'"
        :style="{ width: size * 2 + '%', '--step': 100 / size + '%' }"
        @input="emit('seek', page + Number($event.target.value))"
        @keydown.right.prevent="emit('seek', index + 1)"
        @keydown.left.prevent="emit('seek', index - 1)"
        @pointerdown="emit('pause')"
      />
    </div>
    <input
      v-if="count > 50"
      class="overview"
      @pointerdown="emit('pause')"
      type="range"
      min="0"
      :max="count - 1"
      :value="index"
      aria-label="完整片段"
      @input="emit('seek', Number($event.target.value))"
    />
    <div class="legend">
      <button v-for="k in legend" :key="k" :class="k" @click="jump(k)">
        <i />{{ labels[k] }}
      </button>
      <button
        v-if="meter.canAlign"
        class="align"
        @click="align(manual === null ? index : null)"
      >
        {{ manual === null ? "设当前为 1F" : "重置起点" }}
      </button>
    </div>
  </div>
</template>
<style scoped>
.meter {
  margin-top: 10px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--sub);
}
.startup {
  --tone: #53dbad;
}
.active {
  --tone: #ff5367;
}
.recovery {
  --tone: #619fff;
}
.gap {
  --tone: #ffc76d;
}
.neutral {
  --tone: #847993;
}
.empty {
  --tone: #393242;
}
.summary,
.legend {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.summary {
  justify-content: space-between;
  gap: 4px;
}
strong {
  color: var(--tone);
  font-size: 14px;
}
strong.neutral {
  color: #eee8fa;
}
.track {
  position: relative;
  display: grid;
  grid-template-columns: repeat(50, minmax(0, 1fr));
  height: 24px;
  margin: 23px 0 6px;
  background: #110d17;
  box-shadow: 0 0 0 2px #100c15;
}
.tick {
  position: relative;
  background: linear-gradient(#ffffff30, transparent 40%, #0002), var(--tone);
  border-right: 1px solid #15111c;
}
.tick:nth-child(5n) {
  box-shadow: inset -1px 0 #15111c;
}
.tick span {
  position: absolute;
  right: 0;
  top: -18px;
  line-height: 14px;
  font-size: 10px;
}
.tick:first-child span {
  left: 0;
  right: auto;
}
.tick.current {
  outline: 2px solid white;
  outline-offset: 0;
  z-index: 1;
}
.current:after {
  position: absolute;
  content: "";
  top: -7px;
  left: 50%;
  transform: translateX(-50%);
  border: 4px solid transparent;
  border-top-color: white;
}
.track input {
  position: absolute;
  left: 0;
  top: -8px;
  height: 40px;
  margin: 0;
  border: none;
  padding: 0;
  opacity: 0;
  z-index: 2;
  cursor: ew-resize;
  appearance: none;
}
.track input::-webkit-slider-thumb {
  appearance: none;
  width: var(--step);
  height: 40px;
}
.track input::-moz-range-thumb {
  width: 1px;
  height: 40px;
}
.track:focus-within {
  outline: 1px solid var(--gold);
  outline-offset: 4px;
}
.overview {height:20px;}
.legend {
  gap: 0 10px;
}
.legend button {
  background: none;
  border: 0;
  padding: 0;
  min-height: 30px;
  color: inherit;
  font-size: 12px;
  cursor: pointer;
}
.legend i {
  display: inline-block;
  background: var(--tone);
  width: 8px;
  height: 10px;
  margin-right: 4px;
}
.legend .align {
  margin-left: auto;
  color: var(--gold);
}
</style>
