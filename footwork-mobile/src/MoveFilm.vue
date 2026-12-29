<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from "vue";
import { clipURL } from "./desktop.js";
import FrameMeter from "./FrameMeter.vue";
import UiIcon from "./UiIcon.vue";
const props = defineProps({ move: Object, standalone: Boolean });
const variant = ref(
  Math.max(
    0,
    props.move.clips.findIndex((v) => location.hash === "#film/" + v.file),
  ),
);
const clip = computed(() => props.move.clips[variant.value]);
const localPath = computed(() =>
  clip.value.format === "webp"
    ? "/fight-data/" + clip.value.file + ".webp"
    : "/sf6-moves/" + clip.value.file + ".gif",
);
const mediaURL = ref("");
const fallback = ref(false);
const canvas = ref(),
  index = ref(0),
  count = ref(0),
  speed = ref(1);
const playing = ref(true),
  failed = ref(false);
let worker, busy, timer, started, requested;
async function fetchClip(url, signal) {
  const retries = import.meta.env.MODE === "pages" ? 2 : 0;
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await fetch(url, { signal });
      if (response.ok) return await response.arrayBuffer();
      if (response.status < 500 || attempt === retries)
        throw new Error(String(response.status));
    } catch (error) {
      if (signal.aborted || attempt === retries || !(error instanceof TypeError))
        throw error;
    }
    await new Promise((resolve) => setTimeout(resolve, 600 * 2 ** attempt));
    if (signal.aborted) return;
  }
}
function pause() {
  clearTimeout(timer);
  playing.value = false;
}
function schedule(ms) {
  clearTimeout(timer);
  if (playing.value && !busy && count.value)
    timer = setTimeout(() => draw((index.value + 1) % count.value), ms);
}
function draw(n) {
  requested = n;
  if (busy) return;
  busy = true;
  started = performance.now();
  worker.postMessage({ index: n });
}
function seek(n) {
  if (!count.value) return;
  pause();
  draw(Math.max(0, Math.min(count.value - 1, Number(n))));
}
function toggle() {
  if (playing.value) return pause();
  playing.value = true;
  schedule(0);
}
function hide() {
  if (document.hidden) pause();
}
function shortcut(event) {
  if (
    event.ctrlKey ||
    event.altKey ||
    event.metaKey ||
    event.target.closest("input,textarea,select,[contenteditable]") ||
    document.querySelector("dialog[open],.overlay,.pickerLayer")
  )
    return;
  if (event.code === "Space" && !event.target.closest("button")) toggle();
  else if (event.key === "ArrowLeft") seek(requested - 1);
  else if (event.key === "ArrowRight") seek(requested + 1);
  else return;
  event.preventDefault();
}
onMounted(() => {
  document.addEventListener("visibilitychange", hide);
  window.addEventListener("keydown", shortcut);
});
onUnmounted(() => window.removeEventListener("keydown", shortcut));
onUnmounted(() => document.removeEventListener("visibilitychange", hide));
watch(
  clip,
  async (value, _, cleanup) => {
    if (props.standalone) history.replaceState(null, "", "#film/" + value.file);
    const controller = new AbortController();
    cleanup(() => {
      controller.abort();
      clearTimeout(timer);
      worker?.terminate();
    });
    failed.value = fallback.value = false;
    count.value = index.value = requested = 0;
    playing.value = !document.hidden;
    busy = true;
    function fail() {
      pause();
      failed.value = true;
    }
    try {
      const url = await clipURL(localPath.value);
      if (controller.signal.aborted) return;
      mediaURL.value = url;
      const bytes = await fetchClip(url, controller.signal);
      if (controller.signal.aborted) return;
      worker = new Worker(new URL("./gallery.worker.js", import.meta.url), {
        type: "module",
      });
      worker.onerror = fail;
      worker.onmessage = ({ data }) => {
        busy = false;
        if (data.fallback) {
          pause();
          fallback.value = true;
          return;
        }
        if (requested !== data.index) {
          data.bitmap?.close();
          return draw(requested);
        }
        const el = canvas.value;
        if (!count.value) {
          el.width = data.width;
          el.height = data.height;
          count.value = data.count;
        }
        if (data.bitmap) {
          const ctx = el.getContext("2d");
          ctx.clearRect(0, 0, data.width, data.height);
          ctx.drawImage(data.bitmap, 0, 0);
          data.bitmap.close();
        } else
          el.getContext("2d").putImageData(
            new ImageData(data.rgba, data.width, data.height),
            0,
            0,
          );
        index.value = data.index;
        schedule(
          Math.max(0, data.delay / speed.value - (performance.now() - started)),
        );
      };
      started = performance.now();
      worker.postMessage({ bytes, index: 0, format: value.format }, [bytes]);
    } catch {
      if (!controller.signal.aborted) fail();
    }
  },
  { immediate: true },
);
</script>
<template>
  <div class="film">
    <div class="caption">
      <b>{{ clip.input }} · 判定动图</b>
      <span v-if="count">片段 {{ index + 1 }} / {{ count }} 帧</span>
    </div>
    <div v-if="move.clips.length > 1" class="controls">
      <button
        v-for="(v, i) in move.clips"
        :key="v.file"
        :aria-pressed="i === variant"
        @click="variant = i"
      >
        {{ v.variant }}
      </button>
    </div>
    <p v-if="failed">无法读取判定动图</p>
    <template v-else-if="fallback">
      <img :src="mediaURL" :alt="move.name" @error="failed = true" />
      <small>当前浏览器仅支持循环播放此动图。</small>
    </template>
    <p v-else-if="!count">正在读取动图…</p>
    <canvas
      v-show="count && !failed && !fallback"
      ref="canvas"
      @click="toggle"
      :aria-label="move.name"
    />
    <template v-if="count && !failed && !fallback">
      <FrameMeter
        :key="clip.file"
        :move="move"
        :clip="clip"
        :index="index"
        :count="count"
        @seek="seek"
        @pause="pause"
      />
      <div class="controls">
        <button aria-label="回首帧" @click="seek(0)">
          <UiIcon name="SkipBack" />
        </button>
        <button @click="seek(requested - 1)">−1 帧</button>
        <button
          class="play"
          @click="toggle"
          :aria-label="playing ? '暂停' : '播放'"
        >
          <UiIcon :name="playing ? 'Pause' : 'Play'" />
        </button>
        <button @click="seek(requested + 1)">+1 帧</button>
        <button @click="speed = speed === 1 ? 0.5 : speed === 0.5 ? 0.25 : 1">
          {{ speed }}×
        </button>
      </div>
    </template>
    <small v-if="clip.format === 'webp'"
      >Fight Data Arena ·
      绿框表示受击区域。画面来自不同游戏版本，片段帧号仅供逐帧对照。</small
    >
    <small v-else
      >sf6-moves ·
      绿框为受击，粉框为攻击或投技。片段含准备与收尾，帧号从画面开始计算。</small
    >
  </div>
</template>
<style scoped>
.film {
  margin: 12px 0;
  font-variant-numeric: tabular-nums;
}
.caption,
.controls {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 5px;
  margin: 8px 0;
  font-size: 13px;
}
.caption b {
  color: var(--gold);
}
canvas,
img {
  display: block;
  width: 100%;
  max-height: 42dvh;
  object-fit: contain;
  background: #100d15;
  border-radius: 12px;
}
button {
  flex: 1;
  padding: 8px 1px;
  min-height: 40px;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 9px;
  font-size: 13px;
  color: inherit;
}
.play,
button[aria-pressed="true"] {
  background: var(--gold);
  color: #241d2d;
}
small {
  color: var(--sub);
  line-height: 1.5;
  display: block;
}
canvas {
  cursor: pointer;
}
@media (min-width: 900px) {
  .screen .film {
    margin-top: 0;
  }
  .screen canvas,
  .screen img {
    max-height: 50dvh;
  }
}
</style>
