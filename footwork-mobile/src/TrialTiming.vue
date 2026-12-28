<script setup>
import { computed } from "vue";
import CommandIcon from "./CommandIcon.vue";
import times from "./trialTimes.json";

const props = defineProps({ who: String, level: Number, index: Number });
const inputs = computed(() => times[props.who]?.[props.level]?.[props.index]);
</script>

<template>
  <details v-if="inputs" class="timing">
    <summary>示范按键时点 · {{ inputs.at(-1)[0] }}F</summary>
    <ol>
      <li v-for="([frame, keys], i) in inputs" :key="frame">
        <span>{{ frame }}F</span>
        <div>
          <CommandIcon v-for="key in keys.split('+')" :key="key" :code="key" />
        </div>
        <small>{{ i ? '+' + (frame - inputs[i - 1][0]) + 'F' : '起点' }}</small>
      </li>
    </ol>
    <p>首个拳脚键记为 0F，+ 表示距上一次按键的帧数。相差 2F 内的按键合并显示。仅供参考节奏，实际判定窗口以游戏为准。</p>
  </details>
</template>

<style scoped>
.timing {
  --icon-size: 19px;
  margin: 6px 0;
  font-size: 12px;
  color: var(--sub);
}
summary {
  cursor: pointer;
  color: var(--gold);
}
ol {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 0;
  margin: 8px 0;
  font-variant-numeric: tabular-nums;
}
li {
  display: grid;
  justify-items: center;
  min-width: 48px;
  padding: 5px;
  gap: 3px;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 6px;
}
small {
  color: var(--gold);
  font-size: 11px;
}
p {
  margin: 0;
  line-height: 1.6;
}
</style>
