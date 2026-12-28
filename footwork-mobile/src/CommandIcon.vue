<script>
const images = import.meta.glob("./commands/*.png", {
  eager: true,
  import: "default",
});
const files = {
  1: "key-dl",
  2: "key-d",
  3: "key-dr",
  4: "key-l",
  5: "key-nutral",
  6: "key-r",
  7: "key-ul",
  8: "key-u",
  9: "key-ur",
  U: "key-u",
  D: "key-d",
  L: "key-l",
  R: "key-r",
  LP: "icon_punch_l",
  MP: "icon_punch_m",
  HP: "icon_punch_h",
  LK: "icon_kick_l",
  MK: "icon_kick_m",
  HK: "icon_kick_h",
  Light: "modern_l",
  Medium: "modern_m",
  Heavy: "modern_h",
  SP: "modern_sp",
  Assist: "modern_auto",
  DRC: "modern_dp",
};
const directions = [
  "",
  "左下",
  "下",
  "右下",
  "左",
  "回中",
  "右",
  "左上",
  "上",
  "右上",
];
</script>
<script setup>
import { labels, short } from "./bindings.js";
defineProps({ code: { type: [String, Number], required: true } });
</script>
<template>
  <span
    class="cmdIcon"
    role="img"
    :aria-label="directions[code] || labels[code]"
    :title="directions[code] || labels[code]"
    :class="{ wideIcon: code === 'Assist' || code === 'DRC' }"
  >
    <img
      :src="images['./commands/' + files[code] + '.png']"
      alt=""
      draggable="false"
    />
    <b v-if="['Light', 'Medium', 'Heavy'].includes(code)">{{ short[code] }}</b>
  </span>
</template>
<style scoped>
.cmdIcon {
  font-size: var(--icon-size, 24px);
  display: inline-grid;
  vertical-align: middle;
  place-items: center;
  flex: none;
  width: 1em;
  height: 1em;
  line-height: 1;
  user-select: none;
}
.cmdIcon.wideIcon {
  width: 1.4em;
}
img,
b {
  grid-area: 1/1;
}
img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  pointer-events: none;
}
b {
  font: 900 0.64em/1 system-ui;
  color: white;
}
</style>
