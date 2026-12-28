<script setup>
import { ref, computed, onMounted, onUnmounted } from "vue";
import {
  modes,
  slots,
  activeProfile,
  actions,
  labels,
  short,
  defaults,
  bind,
  keyName,
  padNames,
  standardPad,
} from "./bindings.js";
import CommandIcon from "./CommandIcon.vue";
import UiIcon from "./UiIcon.vue";
const props = defineProps({ settings: Object });
const emit = defineEmits(["save", "close"]);
const draft = ref(JSON.parse(JSON.stringify(props.settings)));
const profile = computed(() => activeProfile(draft.value));
const capture = ref(null),
  message = ref(""),
  dialog = ref(),
  connected = ref(false);
const directionKeys = {
  12: "U",
  13: "D",
  14: "L",
  15: "R",
  ArrowUp: "U",
  ArrowDown: "D",
  ArrowLeft: "L",
  ArrowRight: "R",
};
const pressed = ref([]),
  down = ref("");
let loop;
function stop() {
  capture.value = null;
  message.value = "";
}
function selectMode(mode) {
  stop();
  draft.value.mode = mode;
}
function selectSlot(slot) {
  stop();
  draft.value.selected[draft.value.mode] = slot;
}
function reset() {
  stop();
  const { profiles, mode, selected } = draft.value;
  profiles[mode][selected[mode]] = defaults(mode === 1);
  message.value = "已载入默认按键，保存后生效";
}
function start(device, action) {
  if (capture.value?.device === device && capture.value?.action === action)
    return stop();
  capture.value = { device, action };
  message.value = "";
}
function assign(code) {
  const { device, action } = capture.value;
  const other = bind(profile.value[device], action, code);
  stop();
  message.value = other
    ? "已交换「" + labels[action] + "」和「" + labels[other] + "」的按键"
    : labels[action] + (code == null ? " 已清除" : " 已设置");
}
function key(e) {
  if (e.type === "keyup") {
    if (e.code === down.value) down.value = "";
    return;
  }
  if (e.code === "Escape") {
    e.preventDefault();
    e.stopImmediatePropagation();
    if (!e.repeat) capture.value ? stop() : emit("close");
    return;
  }
  if (!capture.value) {
    if (e.code === "Space" || e.code.startsWith("Arrow")) e.preventDefault();
    down.value = e.code;
    return;
  }
  e.preventDefault();
  e.stopImmediatePropagation();
  if (e.repeat || capture.value.device !== "keyboard") return;
  if (
    !e.code ||
    e.code === "Unidentified" ||
    /^(Control|Meta|Alt|Tab|CapsLock|F\d+$)/.test(e.code) ||
    e.metaKey ||
    e.ctrlKey ||
    e.altKey
  ) {
    message.value = "请选择普通按键，系统快捷键不可用";
    return;
  }
  assign(e.code);
}
function poll() {
  const g = standardPad();
  connected.value = !!g;
  const next = padNames.map((_, i) => i).filter((i) => g?.buttons[i]?.pressed);
  const edge = next.find((i) => !pressed.value.includes(i));
  if (edge != null && capture.value?.device === "pad") assign(edge);
  if (next.join() !== pressed.value.join()) pressed.value = next;
  loop = requestAnimationFrame(poll);
}
onMounted(() => {
  dialog.value.showModal();
  window.addEventListener("keydown", key, true);
  window.addEventListener("keyup", key, true);
  poll();
});
onUnmounted(() => {
  cancelAnimationFrame(loop);
  window.removeEventListener("keydown", key, true);
  window.removeEventListener("keyup", key, true);
});
</script>
<template>
  <dialog
    ref="dialog"
    aria-label="按键设置"
    @cancel.prevent="capture ? stop() : emit('close')"
  >
    <div class="settingsBar">
      <h2>按键设置</h2>
      <button aria-label="关闭设置" @click="emit('close')">
        <UiIcon name="X" />
      </button>
    </div>
    <div class="mode" role="group" aria-label="操作模式">
      <button
        v-for="(name, i) in modes"
        :key="name"
        :aria-pressed="draft.mode === i"
        @click="selectMode(i)"
      >
        {{ name }}
      </button>
      <small>{{ connected ? "手柄已连接" : "手柄未连接" }}</small>
    </div>
    <div
      class="presets"
      role="group"
      :aria-label="modes[draft.mode] + '按键方案'"
    >
      <button
        v-for="(name, i) in slots"
        :key="name"
        :aria-pressed="draft.selected[draft.mode] === i"
        @click="selectSlot(i)"
      >
        {{ name }}
      </button>
    </div>
    <div class="bindingRow title">
      <span>操作</span><span>键盘</span><span>手柄</span>
    </div>
    <div class="bindingList">
      <div
        v-for="action in actions(profile.modern)"
        :key="action"
        class="bindingRow"
      >
        <span class="bindingName">
          <CommandIcon v-if="action !== 'Retry'" :code="action" />
          {{ labels[action] }}
          <small v-if="action.length > 1 && action !== 'Retry'">{{
            short[action] || action
          }}</small></span
        >
        <button
          v-for="device in ['keyboard', 'pad']"
          :aria-label="labels[action] + (device === 'pad' ? ' 手柄' : ' 键盘')"
          :class="{
            listening: capture?.action === action && capture.device === device,
            lit:
              device === 'pad'
                ? pressed.includes(profile.pad[action])
                : down === profile.keyboard[action],
          }"
          @click="start(device, action)"
        >
          <template
            v-if="capture?.action === action && capture.device === device"
            >请按键…</template
          >
          <CommandIcon
            v-else-if="directionKeys[profile[device][action]]"
            :code="directionKeys[profile[device][action]]"
          />
          <template v-else>{{
            device === "pad"
              ? (padNames[profile.pad[action]] ?? "—")
              : keyName(profile.keyboard[action])
          }}</template>
        </button>
      </div>
    </div>
    <div class="help" aria-live="polite">
      <span>{{
        message ||
        (capture
          ? "请按下" +
            (capture.device === "pad" ? "手柄按钮" : "键盘按键") +
            " · Esc 取消"
          : "点按键位重新绑定，重复按键会互换。按键可测试。")
      }}</span>
      <button v-if="capture" @click="assign(null)">清除</button>
    </div>
    <div class="settingsActions">
      <button @click="reset()">恢复默认</button
      ><button @click="emit('close')">取消</button
      ><button :disabled="!!capture" class="apply" @click="emit('save', draft)">
        保存并使用
      </button>
    </div>
  </dialog>
</template>
<style scoped>
dialog {
  background: #201a2b;
  color: #faf4ff;
  border: 1px solid #594963;
  padding: 18px;
  width: min(660px, 96vw);
  border-radius: 16px;
  max-height: 94vh;
  max-height: 94dvh;
  overflow: hidden;
}
dialog[open] {
  display: flex;
  flex-direction: column;
}
dialog::backdrop {
  background: #090610cc;
}
.settingsBar,
.settingsActions,
.mode,
.help {
  display: flex;
  align-items: center;
  gap: 8px;
}
h2 {
  margin: 0 auto 0 0;
  font-size: 21px;
}
button {
  background: #372e45;
  min-height: 35px;
  border-radius: 6px;
  font-weight: 650;
  padding: 0 10px;
  line-height: 1.15;
}
button:hover,
button:focus-visible {
  outline: 1px solid var(--gold);
}
.presets {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 4px;
  margin: 6px 0 10px;
}
.presets button {
  padding: 0 2px;
}
button[aria-pressed="true"],
.apply {
  background: var(--gold);
  color: #221723;
}
.mode {
  min-height: 40px;
  font-size: 14px;
}
.mode button {
  min-width: 24%;
}
.presets button[aria-pressed="true"] {
  color: var(--gold);
  background: #443347;
  box-shadow: inset 0 -2px var(--gold);
}

.help button {
  color: var(--gold);
  font-size: 12px;
  background: none;
}
small {
  color: #bcb0c8;
  font-size: 12px;
}
.mode small {
  margin-left: auto;
}
.bindingList {
  overflow: auto;
  overscroll-behavior: contain;
  min-height: 65px;
}
.bindingRow {
  display: grid;
  grid-template-columns: 1.3fr 1fr 1fr;
  gap: 8px;
  align-items: center;
  padding: 2px 8px;
  font-size: 14px;
  border-bottom: 1px solid #3a3048;
}
.bindingRow:nth-child(even) {
  background: #251e31;
}
.bindingName {
  display: flex;
  align-items: center;
  gap: 5px;
  --icon-size: 20px;
}
.bindingName:has(.wideIcon) {
  --icon-size: 17px;
}
.bindingRow small {
  color: #cbb4e8;
  font-weight: bold;
  padding-left: 4px;
}
.bindingRow button {
  --icon-size: 17px;
  min-height: 32px;
  font: 700 14px system-ui;
  overflow-wrap: anywhere;
}
.title {
  background: #14101b;
  color: #c2b4ce;
  text-align: center;
  min-height: 32px;
  font-size: 12px;
}
.title span:first-child {
  text-align: left;
}
.lit {
  background: #63eccb;
  color: #171422;
}
.listening {
  outline: 2px solid var(--gold);
  color: var(--gold);
}
.help {
  font-size: 13px;
  color: #8debd9;
  min-height: 44px;
}
.help button {
  margin-left: auto;
  flex-shrink: 0;
}
.settingsActions {
  justify-content: end;
}
.settingsActions button:first-child {
  margin-right: auto;
}
@media (max-width: 560px) {
  dialog {
    padding: 12px;
  }
  .presets button {
    white-space: nowrap;
    font-size: 11px;
  }
  .bindingRow {
    padding: 2px 4px;
    gap: 5px;
    font-size: 12px;
  }
  .bindingRow button {
    font-size: 12px;
    padding: 0 4px;
  }
  .bindingName {
    --icon-size: 16px;
    gap: 3px;
  }
  .bindingRow small {
    display: none;
  }
  button,
  .help {
    font-size: 12px;
  }
  .mode {
    font-size: 13px;
  }
}
@media (max-height: 500px) {
  dialog {
    padding: 8px;
  }
  .presets {
    margin: 4px 0;
  }
  .mode,
  .help,
  .title,
  button {
    min-height: 26px;
  }
  .bindingList {
    min-height: 40px;
  }
}
@media (min-width: 561px) and (max-height: 780px) {
  .bindingRow button {
    min-height: 28px;
  }
}
</style>
