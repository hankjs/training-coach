<script setup>
import { ref, watchEffect, onMounted } from "vue";
import { mannequin } from "./mannequin";
const props = defineProps({ view: String, actors: Array });
const surface = ref();
onMounted(() =>
  watchEffect(() => {
    const board = surface.value;
    if (!board) return;
    const [x, y, w, h] = props.view.split(" ").map(Number);
    const ratio = 1200 / w;
    if (board.width !== 1200) board.width = 1200;
    if (board.height !== Math.round(h * ratio))
      board.height = Math.round(h * ratio);
    const ctx = board.getContext("2d");
    ctx.resetTransform();
    ctx.clearRect(0, 0, board.width, board.height);
    ctx.setTransform(ratio, 0, 0, -ratio, -x * ratio, -y * ratio);
    for (const a of props.actors) {
      if (!a) continue;
      ctx.save();
      ctx.translate(a.x, 0);
      ctx.fillStyle = "#070917a6";
      ctx.beginPath();
      ctx.ellipse(0, -2, Math.max(19, 53 - a.y / 8), 5, 0, 0, 2 * Math.PI);
      ctx.fill();
      ctx.translate(0, a.y);
      const [width, height] = a.size || [1, 1];
      const sx = 1 + (width - 1) * 0.65;
      ctx.scale(a.face * sx, height);
      mannequin(
        ctx,
        {
          ...a.state,
          targets: a.state.targets.map(([t, x, y]) => [t, x / sx, y / height]),
        },
        a.side,
      );
      ctx.restore();
    }
  }),
);
</script>
<template><canvas ref="surface" class="figures" aria-hidden="true" /></template>
<style scoped>
.figures {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  border: 0;
  border-radius: 0;
  background: transparent;
}
</style>
