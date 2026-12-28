<script setup>
import { computed } from "vue";
import { boxes } from "./lab";
const p = defineProps({
  act: Object,
  t: Number,
  cmd: String,
  color: String,
  walk: Boolean,
  hurt: Boolean,
  strike: Boolean,
});
const h = computed(() => boxes(p.act?.hurt, p.t)),
  a = computed(() => boxes(p.act?.strike, p.t));
</script>
<template>
  <g
    v-for="(group, i) in [hurt ? h : [], strike ? a : []]"
    :fill="i ? '#ff5244' : '#44dbff'"
    :stroke="i ? '#ff6659' : '#67dfff'"
    fill-opacity=".19"
    stroke-width="1.6"
  >
    <rect
      v-for="[x, r, b, top] in group"
      :x="x"
      :y="b"
      :width="r - x"
      :height="top - b"
    />
  </g>
</template>
