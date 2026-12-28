<script setup>
import CommandIcon from "./CommandIcon.vue";
defineProps({ code: String });
const parts = (code) =>
  code
    .replace(/^DI/, "HP+HK")
    .match(/j\.|SA[1-3]|\([^)]+\)|360|720|[LMH][PK]|[1-9]|./gu);
</script>
<template>
  <div class="steps" aria-hidden="true">
    <span v-for="(step, k) in code.split(' ')" class="move"
      ><i v-if="k">›</i
      ><template v-for="part in parts(step)"
        ><template v-if="part === 'j.'">
          <CommandIcon v-if="!k" code="9" />
          <b>{{ k ? "空中" : "跳" }}</b> </template
        ><CommandIcon
          v-else-if="/^([1-9]|[LMH][PK])$/.test(part)"
          :code="part"
        /><b v-else>{{ part }}</b></template
      ></span
    >
  </div>
</template>
<style scoped>
.steps,
.move {
  display: flex;
  align-items: center;
}
.steps {
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 2px;
  --icon-size: 21px;
}
.move {
  flex-wrap: wrap;
  font-size: 12px;
  gap: 1px;
}
.move i {
  color: var(--sub);
  font-style: normal;
  margin-right: 3px;
}
</style>
