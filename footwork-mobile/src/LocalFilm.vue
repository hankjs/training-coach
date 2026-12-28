<script setup>
import { ref, watch, onUnmounted } from "vue";
const props = defineProps(["replay", "frame", "playing", "speed"]);
const emit = defineEmits(["pause"]);
const url = ref(""),
  video = ref(),
  delay = ref(0),
  error = ref(""),
  duration = ref(0),
  busy = ref(false);
function store(op, file) {
  return new Promise((resolve, reject) => {
    const db = indexedDB.open("local-films", 1);
    db.onupgradeneeded = () => db.result.createObjectStore("clips");
    db.onerror = () => reject(db.error);
    db.onsuccess = () => {
      const tx = db.result.transaction("clips", "readwrite");
      const table = tx.objectStore("clips");
      const r =
        op === "put" ? table.put(file, props.replay) : table[op](props.replay);
      tx.oncomplete = () => resolve(r.result);
      tx.onabort = () => reject(tx.error);
      db.result.close();
    };
  });
}
let alive = true;
function use(file) {
  if (url.value) URL.revokeObjectURL(url.value);
  url.value = file ? URL.createObjectURL(file) : "";
  delay.value = Number(localStorage["sync/" + props.replay] || 0);
}
async function update(op, file) {
  busy.value = true;
  error.value = "";
  try {
    const saved = await store(op, file);
    if (alive) use(op === "put" ? file : saved);
  } catch {
    error.value = "本机视频存储失败，请检查剩余空间。";
  } finally {
    busy.value = false;
  }
}
update("get");
onUnmounted(() => {
  alive = false;
  if (url.value) URL.revokeObjectURL(url.value);
});
function sync(force = false) {
  const v = video.value;
  if (!v || !v.readyState) return;
  const target = (props.frame + delay.value) / 60;
  v.playbackRate = props.speed;
  if (force || !props.playing || Math.abs(v.currentTime - target) > 0.085)
    v.currentTime = Math.max(0, Math.min(v.duration, target));
  if (props.playing && target >= 0 && target < v.duration) {
    if (v.paused) v.play().catch(() => {});
  } else v.pause();
}
watch(
  () => [props.frame, props.playing, props.speed],
  () => sync(),
);
function align(offset) {
  emit("pause");
  delay.value = offset;
  localStorage["sync/" + props.replay] = offset;
  sync(true);
}
</script>
<template>
  <video
    v-if="url"
    :src="url"
    muted
    playsinline
    ref="video"
    @loadedmetadata="
      duration = video.duration;
      sync(true);
    "
    @loadeddata="sync(true)"
    @error="error = '无法播放此格式，请换用设备支持的视频。'"
  />
  <p v-if="error">{{ error }}</p>
  <details @toggle="if ($event.target.open) emit('pause');">
    <summary>
      {{ url ? "校准本机画面" : "关联本机对局视频" }} · {{ replay }}
    </summary>
    <p>仅保存在本机。按 60F/秒连续同步，剪辑或变速后请重新校准。</p>
    <label v-if="!busy" class="link"
      >选择视频<input
        hidden
        type="file"
        accept="video/*"
        @change="(e) => e.target.files[0] && update('put', e.target.files[0])"
    /></label>
    <template v-if="url">
      <div class="between">
        <button @click="align(delay - 1)">−1F</button
        ><input
          type="range"
          min="0"
          :max="Math.floor(duration * 60)"
          :value="frame + delay"
          @input="align(+$event.target.value - frame)"
        /><button @click="align(delay + 1)">+1F</button>
      </div>
      <p>
        来源帧 {{ frame }} 对应视频 {{ ((frame + delay) / 60).toFixed(3) }} 秒
      </p>
      <button @click="update('delete')">移除本机副本</button>
    </template>
  </details>
</template>
<style scoped>
video {
  display: block;
  width: 100%;
  max-height: 34vh;
  background: black;
  border-radius: 12px;
}
</style>
