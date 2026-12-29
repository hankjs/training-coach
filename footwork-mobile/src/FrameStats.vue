<script setup>
defineProps({ item: Object });
const plus = (v) => (typeof v === "number" && v > 0 ? "+" + v : (v ?? "—"));
</script>
<template>
  <div class="stats">
    <div
      v-for="(v, k) in {
        发生: item.start,
        持续: item.active,
        收招: item.end,
        命中: plus(item.hit),
        被防: plus(item.block),
        惩罚康: plus(item.pc),
        伤害: item.dmg,
        总帧: item.total,
        取消: item.cancel?.join?.(' / '),
      }"
    >
      <small>{{ k }}</small>{{ v ?? "—" }}
    </div>
  </div>
</template>
<style scoped>
small {
  display: block;
  color: var(--sub);
}
</style>
