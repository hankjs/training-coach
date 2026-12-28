<script setup>
import { ref, onMounted } from "vue";
import UiIcon from "./UiIcon.vue";
import CommandSteps from "./CommandSteps.vue";
import { groups } from "./drillList.js";
defineProps({ rows: Array, position: Number });
const emit = defineEmits(["close", "pick"]);
const dialog = ref();
onMounted(() => {
  dialog.value.showModal();
  dialog.value.querySelector("[aria-current=true]")?.focus();
});
</script>
<template>
  <dialog
    ref="dialog"
    aria-label="跳转到连段"
    @cancel.prevent="emit('close')"
    @click.self="emit('close')"
  >
    <section>
      <header>
        <strong>跳转到连段</strong
        ><small>当前 {{ position + 1 }} / {{ rows.length }}</small
        ><button aria-label="关闭" @click="emit('close')">
          <UiIcon name="X" />
        </button>
      </header>
      <div class="queue">
        <button
          v-for="(r, i) in rows"
          :key="r.id"
          :aria-current="i === position"
          @click="emit('pick', i)"
        >
          <b>{{ i + 1 }}</b>
          <span
            >{{ r.group === 0 ? groups[0] + " · " + r.title : r.title }}
            <small v-if="r.done">✓ 已完成</small
            ><small class="notation">{{ r.code }}</small
            ><CommandSteps :code="r.code"
          /></span>
          <small v-if="i === position">当前</small
          ><UiIcon v-else name="ArrowRight" />
        </button>
      </div>
    </section>
  </dialog>
</template>
<style scoped>
dialog {
  margin: auto;
  padding: 0;
  width: min(540px, 94vw);
  max-height: none;
  color: #faf4ff;
  background: #211a2b;
  border-radius: 16px;
  border: 1px solid #594968;
}
dialog::backdrop {
  background: #090611ca;
}
section {
  display: flex;
  flex-direction: column;
  max-height: 84dvh;
  padding: 14px;
}
header,
button {
  display: flex;
  align-items: center;
  gap: 12px;
}
header {
  padding: 0 4px 12px;
  font-size: 18px;
}
header button {
  margin-left: auto;
  background: #382e45;
}
small,
b {
  color: var(--gold);
  font-size: 12px;
  flex: none;
}
.queue {
  overflow: auto;
  padding: 4px;
}
button {
  padding: 10px;
  border-radius: 9px;
  color: inherit;
}
.queue button {
  width: 100%;
  text-align: left;
  border-bottom: 1px solid #40364e;
  font-size: 14px;
}
.queue button:hover {
  background: #382e45;
}
.queue [aria-current="true"] {
  background: #473449;
}
span {
  flex: 1;
  min-width: 0;
}
.notation {
  display: block;
  overflow-wrap: anywhere;
  color: var(--sub);
  font: 12px/1.6 monospace;
}
</style>
