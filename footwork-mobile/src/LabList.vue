<script setup>
import UiIcon from "./UiIcon.vue";
import { ref, computed } from "vue";
const props = defineProps({ title: String, items: Array, modelValue: String });
const emit = defineEmits(["update:modelValue", "open"]);
const query = ref(""),
  opened = ref(false);
const matches = computed(() =>
  props.items.filter(([, v]) =>
    v.toLowerCase().includes(query.value.trim().toLowerCase()),
  ),
);
function show() {
  query.value = "";
  opened.value = true;
  emit("open");
}
</script>
<template>
  <button class="trigger" @click="show">
    <span>{{
      items.find(([k]) => k === modelValue)?.[1] || title
    }}</span><UiIcon name="ChevronDown" />
  </button>
  <Teleport to="body">
    <div
      v-if="opened"
      class="overlay"
      @click.self="opened = false"
      @keydown.esc="opened = false"
    >
      <section role="dialog" :aria-label="title">
        <header>
          {{ title
          }}<button @click="opened = false">关闭 <UiIcon name="X" /></button>
        </header>
        <input
          v-if="items.length > 8"
          v-model="query"
          type="search"
          placeholder="筛选名称、指令或编号"
        />
        <div class="menuLab">
          <button
            v-for="[key, name] in matches"
            :key="key"
            :class="{ active: key === modelValue }"
            @click="
              emit('update:modelValue', key);
              opened = false;
            "
          >
            {{ name }}
          </button>
          <p v-if="!matches.length">没有匹配项</p>
        </div>
      </section>
    </div>
  </Teleport>
</template>
<style scoped>
.trigger span {
  overflow: hidden;
  text-overflow: ellipsis;
}
.trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border-radius: 9px;
  background: #2c2435;
  width: 100%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  text-align: left;
  padding: 10px;
  border: 1px solid #50405a;
}
.overlay {
  position: fixed;
  inset: 0;
  display: grid;
  place-items: end center;
  z-index: 120;
  background: #080510bb;
}
section {
  background: #211929;
  width: min(100%, 600px);
  padding: 18px;
  border-radius: 20px 20px 0 0;
  display: flex;
  flex-direction: column;
  max-height: 82dvh;
  gap: 10px;
}
input {
  background: #16111d;
  border: 1px solid #50405a;
  color: white;
  border-radius: 10px;
  padding: 10px;
  font-size: 16px;
}
.menuLab {
  overflow: auto;
  overscroll-behavior: contain;
}
.menuLab button {
  display: block;
  padding: 12px;
  text-align: left;
  width: 100%;
  border-bottom: 1px solid #403245;
}
.active {
  background: #403245;
  color: #ffc983;
}
</style>
