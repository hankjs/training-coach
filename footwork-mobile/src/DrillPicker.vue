<script setup>
import { computed, ref, watch, onMounted } from "vue";
import UiIcon from "./UiIcon.vue";
import { groups, levels, filterRows } from "./drillList.js";
const props = defineProps({
  name: String,
  rows: Array,
  ids: Array,
  current: String,
  mode: Number,
});
const emit = defineEmits(["close", "start", "create"]);
const dialog = ref(),
  list = ref(),
  group = ref(-1),
  level = ref(-1),
  query = ref(""),
  onlyTimed = ref(false);
const chosen = ref(new Set(props.ids));
const positions = computed(
  () => new Map([...chosen.value].map((id, i) => [id, i + 1])),
);
watch([group, level, query, onlyTimed], () => {
  list.value.scrollTop = 0;
});
const results = computed(() =>
  filterRows(
    props.rows,
    group.value,
    level.value,
    query.value,
    onlyTimed.value,
  ),
);
const shown = computed(() => results.value.filter((r) => r.code));
const all = computed(
  () =>
    shown.value.length > 0 && shown.value.every((r) => chosen.value.has(r.id)),
);
function toggle(id) {
  if (!chosen.value.delete(id)) chosen.value.add(id);
}
function toggleAll() {
  const remove = all.value;
  for (const r of shown.value)
    if (remove) chosen.value.delete(r.id);
    else chosen.value.add(r.id);
}
function close(action = "close", target) {
  dialog.value.close();
  emit(action, [...chosen.value], target);
}
onMounted(() => {
  dialog.value.showModal();
  const current = list.value.querySelector('[aria-current="true"]');
  current?.scrollIntoView({ block: "center", inline: "nearest" });
});
</script>
<template>
  <dialog
    ref="dialog"
    aria-label="选择连段"
    @cancel.prevent="close()"
    @click.self="close()"
  >
    <div class="content">
      <header>
        <strong>选择连段</strong><span>{{ name }}</span
        ><button aria-label="关闭" @click="close()"><UiIcon name="X" /></button>
      </header>
      <div class="filters">
        <div v-for="(items, k) in [groups, levels]" class="line">
          <span>{{ k ? "等级" : "类型" }}</span>
          <button
            v-for="(label, i) in ['全部', ...items]"
            :aria-pressed="(k ? level : group) === i - 1"
            @click="k ? (level = i - 1) : (group = i - 1)"
          >
            {{ label }}
          </button>
        </div>
        <div class="line">
          <label
            ><UiIcon name="Search" /><input
              v-model="query"
              placeholder="搜索关卡、招式或指令"
              aria-label="搜索连段"
          /></label>
          <button :aria-pressed="onlyTimed" @click="onlyTimed = !onlyTimed">
            仅计时
          </button>
        </div>
        <div class="line tools">
          <span>{{ results.length }} 条</span>
          <button @click="toggleAll" :disabled="!shown.length">
            {{ all ? "取消当前全选" : "全选当前" }}
          </button>
          <button @click="chosen.clear()" :disabled="!chosen.size">清空</button>
          <button @click="close('create')">＋ 自定义</button>
        </div>
      </div>
      <div class="scroll" ref="list">
        <template v-for="(label, g) in groups">
          <template v-if="results.some((r) => r.group === g)">
            <h4>
              {{ label }}
              <small>{{
                g
                  ? "按步数估级"
                  : results.some((r) => !r.code && r.group === 0)
                    ? "经典操作 · 部分关卡待补录"
                    : "经典操作"
              }}</small>
            </h4>
            <div
              v-for="r in results.filter((r) => r.group === g)"
              :key="r.id"
              class="entry"
              :class="{ selected: chosen.has(r.id) }"
              :aria-current="r.id === current"
            >
              <button
                class="option"
                role="checkbox"
                :aria-checked="chosen.has(r.id)"
                :disabled="!r.code"
                @click="toggle(r.id)"
              >
                <i aria-hidden="true"
                  ><UiIcon
                    v-if="mode === 2 && chosen.has(r.id)"
                    name="Check"
                    :size="16"
                  /><template v-else>{{ positions.get(r.id) }}</template></i
                >
                <span
                  ><b>{{ r.title }}{{ g ? " · " + levels[r.level] : "" }}</b>
                  <small v-if="r.id === current" class="timed">当前</small>
                  <small v-if="r.done" class="timed">✓ 已完成</small>
                  <code v-if="r.code">{{ r.code.replaceAll(" ", " › ") }}</code>
                  <small v-if="g === 1 && r.text !== r.code">{{
                    r.text
                  }}</small></span
                >
                <small :class="{ timed: r.timed }">{{
                  !r.code ? "待补指令" : r.timed ? "计时" : "对照"
                }}</small>
              </button>
              <button
                class="playHere"
                :disabled="!r.code"
                @click="close('start', r.id)"
              >
                <UiIcon name="Play" :size="14" />练这个
              </button>
            </div>
          </template>
        </template>
        <p v-if="!results.length">
          {{
            group >= 0 && !rows.some((r) => r.group === group)
              ? name + "暂无" + groups[group] + "连段"
              : "没有符合筛选条件的连段"
          }}
        </p>
      </div>
      <div class="bottom">
        <div class="line actions">
          <span>已选 {{ chosen.size }} 套</span
          ><button @click="close()">取消</button
          ><button
            class="start"
            :disabled="!chosen.size"
            @click="close('start')"
          >
            开始练习
          </button>
        </div>
      </div>
    </div>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(640px, 96vw);
  max-width: none;
  max-height: none;
  margin: auto;
  padding: 0;
  border: 1px solid #594968;
  border-radius: 16px;
  background: #211a2b;
  color: #faf4ff;
  overflow: hidden;
}
dialog::backdrop {
  background: #090611ca;
}
.content {
  display: flex;
  flex-direction: column;
  height: min(790px, 94dvh);
  font-size: 14px;
}
header,
.line,
.option,
label,
h4 {
  display: flex;
  align-items: center;
  gap: 7px;
}
header,
.filters,
.bottom {
  padding: 12px 16px;
}
header {
  justify-content: flex-start;
  padding-bottom: 0;
}
strong {
  font-size: 19px;
}
header span,
.line > span,
small {
  color: var(--sub);
  font-size: 12px;
}
.actions span,
.tools span {
  margin-right: auto;
}
header button {
  margin: 0 0 0 auto;
}
.filters,
.bottom {
  display: grid;
  gap: 7px;
}
button,
label {
  background: #382e45;
  border-radius: 7px;
  min-height: 32px;
  padding: 0 11px;
  font-weight: 650;
  font-size: 13px;
}
button:disabled {
  opacity: 0.55;
  cursor: default;
}
button:enabled:hover {
  outline: 1px solid var(--gold);
  outline-offset: -1px;
}
button[aria-pressed="true"],
.start {
  background: var(--gold);
  color: #241822;
}
label {
  flex: 1;
  min-width: 0;
  background: #16111d;
  color: var(--sub);
  padding: 0 9px;
}
input {
  width: 100%;
  min-width: 0;
  background: none;
  color: inherit;
  border: none;
  outline: none;
  font: inherit;
}
label:focus-within {
  outline: 1px solid var(--gold);
}
.tools button {
  color: var(--gold);
  padding: 0 5px;
  min-height: 25px;
  background: none;
}
.scroll {
  overflow: auto;
  overscroll-behavior: contain;
  flex: 1;
  background: #17121e;
  padding: 0 14px;
}
h4 {
  margin: 0;
  padding: 10px 4px;
  position: sticky;
  top: 0;
  background: #17121e;
  z-index: 1;
  color: var(--gold);
  justify-content: space-between;
}
h4 small {
  font-weight: 400;
}
.entry {
  display: flex;
  align-items: center;
  padding-right: 7px;
  border-bottom: 1px solid var(--border);
  border-radius: 5px;
}
.entry[aria-current="true"] {
  outline: 1px solid var(--gold);
  outline-offset: -1px;
}
.playHere {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: none;
  color: var(--gold);
  background: #292132;
  border: 1px solid #655273;
  padding: 0 8px;
}
.option {
  flex: 1;
  min-width: 0;
  text-align: left;
  background: none;
  min-height: 54px;
  padding: 9px;
  gap: 12px;

  border-radius: 4px;
}
.option > span {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.entry.selected {
  background: #342b42;
}
.option i {
  width: 24px;
  height: 24px;
  font: bold 12px system-ui;
  border-radius: 5px;
  border: 1px solid #82728f;
  display: grid;
  place-items: center;
}
.option[aria-checked="true"] i {
  background: var(--gold);
  color: #21182c;
  border-color: var(--gold);
}
code {
  display: block;
  font:
    600 14px/1.5 ui-monospace,
    monospace;
  margin-top: 2px;
}
.option b {
  color: var(--sub);
  font-size: 12px;
}
.option span small {
  margin-left: 5px;
}
.timed {
  color: #68efcf;
}
.bottom .line:first-child button {
  flex: 1;
}
.actions button {
  min-height: 37px;
}
p {
  text-align: center;
  color: var(--sub);
}
@media (max-width: 480px), (max-height: 620px) {
  header,
  .filters,
  .bottom {
    padding: 6px 9px;
  }
  .filters,
  .bottom,
  .line {
    gap: 4px;
  }
  button {
    padding: 0 6px;
    font-size: 12px;
  }
  .scroll {
    padding: 0 6px;
  }
  .option {
    gap: 7px;
  }
}
@media (max-height: 480px) {
  .content {
    overflow: auto;
  }
  .scroll {
    min-height: 140px;
  }
}
</style>
