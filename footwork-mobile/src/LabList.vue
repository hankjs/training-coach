<script setup>
import UiIcon from "./UiIcon.vue";
import { ref, computed, nextTick } from "vue";
defineOptions({ inheritAttrs: false });
const props = defineProps({
  title: String,
  releaseFocus: Boolean,
  items: Array,
  modelValue: [String, Number],
});
const emit = defineEmits(["update:modelValue", "open", "close"]);
const query = ref(""),
  opened = ref(false),
  dialog = ref(),
  list = ref(),
  search = ref(),
  trigger = ref();
const label = computed(
  () =>
    props.items.find(([key]) => key === props.modelValue)?.[1] || props.title,
);
const normalize = (text) =>
  String(text)
    .toLowerCase()
    .replace(/[\s›>→,，]/g, "");
const matches = computed(() => {
  const term = normalize(query.value);
  return props.items.filter(([, v]) => normalize(v).includes(term));
});
async function show() {
  if (opened.value) return;
  query.value = "";
  opened.value = true;
  emit("open");
  await nextTick();
  if (!dialog.value) return;
  dialog.value.showModal();
  const current =
    list.value.querySelector(".active") || list.value.querySelector("button");
  current?.scrollIntoView({ block: "nearest" });
  const useSearch = search.value && window.matchMedia("(pointer: fine)").matches;
  (useSearch ? search.value : current)?.focus({ preventScroll: true });
}
function close() {
  dialog.value.close();
  opened.value = false;
  emit("close");
  if (props.releaseFocus) trigger.value.blur();
}
function choose(key) {
  close();
  emit("update:modelValue", key);
}
function move(event) {
  if (event.isComposing) return;
  const rows = [...list.value.querySelectorAll("button")];
  if (!rows.length) return;
  const idx = rows.indexOf(event.target);
  if (event.target === search.value && event.key === "Enter") {
    event.preventDefault();
    rows[0].click();
    return;
  }
  if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
  if (event.target === search.value && ["Home", "End"].includes(event.key))
    return;
  event.preventDefault();
  const next =
    event.key === "Home"
      ? 0
      : event.key === "End"
        ? rows.length - 1
        : event.key === "ArrowDown"
          ? idx + 1
          : idx < 0
            ? rows.length - 1
            : idx - 1;
  if (next < 0 && search.value) search.value.focus();
  else rows[(next + rows.length) % rows.length].focus();
}
</script>
<template>
  <button
    ref="trigger"
    v-bind="$attrs"
    type="button"
    class="trigger"
    :aria-label="title"
    :title="label"
    aria-haspopup="dialog"
    :aria-expanded="opened"
    @click="show"
    @keydown.down.prevent.stop="show"
    @keydown.up.prevent.stop="show"
  >
    <span>{{ label }}</span><UiIcon name="ChevronDown" />
  </button>
  <Teleport to="body">
    <dialog
      v-if="opened"
      ref="dialog"
      :aria-label="title"
      @cancel.prevent="close"
      @click.self="close"
      @keydown.stop="move"
      @keyup.stop
    >
      <section>
        <header>
          <strong>{{ title }}</strong><button
            type="button"
            aria-label="关闭"
            @click="close"
          >
            <UiIcon name="X" />
          </button>
        </header>
        <label v-if="items.length >= 8" class="filter">
          <UiIcon name="Search" /><input
            ref="search"
            v-model="query"
            type="text"
            :aria-label="'筛选' + title"
            placeholder="筛选名称、指令或编号"
            @input="list.scrollTop = 0"
          />
          <button
            v-if="query"
            type="button"
            aria-label="清空筛选"
            @click="
              query = '';
              search.focus();
            "
          >
            <UiIcon name="X" :size="15" />
          </button>
        </label>
        <div class="menuLab" ref="list">
          <button
            v-for="[key, name] in matches"
            :key="key"
            type="button"
            :class="{ active: key === modelValue }"
            :aria-pressed="key === modelValue"
            @click="choose(key)"
          >
            <span>{{ name }}</span><UiIcon
              v-if="key === modelValue"
              name="Check"
            />
          </button>
          <p v-if="!matches.length" role="status">没有匹配项</p>
        </div>
      </section>
    </dialog>
  </Teleport>
</template>
<style scoped>
.trigger,
header,
.menuLab button,
.filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.trigger {
  min-width: 0;
  width: 100%;
  background: #231d30;
  color: #faf3ec;
  text-align: left;
  padding: 9px 12px;
  border: 1px solid #534163;
  border-radius: 9px;
}
.trigger span {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.trigger .glyph,
.active {
  color: var(--gold);
}
.trigger:is(:hover, [aria-expanded="true"]) {
  border-color: var(--gold);
}
dialog {
  margin: auto;
  width: min(500px, calc(100% - 24px));
  max-width: none;
  max-height: none;
  padding: 0;
  border: none;
  border-radius: 16px;
  background: #211b2b;
  color: #faf3ec;
}
dialog::backdrop {
  background: #080510b8;
}
section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px 14px;
  max-height: min(76dvh, 580px);
  border: 1px solid #534163;
  border-radius: inherit;
}
header {
  padding-left: 8px;
}
header button,
.filter button {
  width: 38px;
  min-height: 36px;
  color: #d2c6dc;
}
.filter {
  background: #14101d;
  border: 1px solid #554862;
  border-radius: 9px;
  color: #bdb0c2;
  padding-left: 12px;
}
.filter:focus-within {
  border-color: var(--gold);
}
.filter input {
  background: transparent;
  color: white;
  outline: none;
  border: none;
  flex: 1;
  min-width: 0;
  font: inherit;
  height: 40px;
  padding: 0;
}
.filter input::placeholder {
  color: #afa2ba;
}
.menuLab {
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
}
.menuLab button {
  padding: 10px 12px;
  width: 100%;
  text-align: left;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.menuLab .active {
  background: #453447;
  font-weight: 700;
}
.menuLab button:focus-visible {
  outline: 2px solid var(--gold);
  outline-offset: -2px;
}
@media (hover: hover) {
  .menuLab button:not(.active):hover,
  header button:hover {
    background: #332a40;
    border-radius: 8px;
  }
}
.menuLab p {
  text-align: center;
  color: #bdb0c2;
}
@media (max-width: 600px) {
  dialog {
    margin: auto auto 0;
    width: 100%;
    border-radius: 18px 18px 0 0;
  }
  section {
    padding-bottom: max(14px, env(safe-area-inset-bottom));
  }
}
</style>
