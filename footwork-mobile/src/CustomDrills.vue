<script setup>
import { ref, onMounted } from "vue";
import UiIcon from "./UiIcon.vue";
import CommandSteps from "./CommandSteps.vue";

const props = defineProps({ rows: Array, name: String, normalize: Function });
const emit = defineEmits(["close", "update", "practice"]);
const dialog = ref(),
  input = ref();
const original = ref(""),
  draft = ref(""),
  error = ref(""),
  deleting = ref("");
onMounted(() => dialog.value.showModal());
function edit(code = "") {
  original.value = draft.value = code;
  error.value = deleting.value = "";
  input.value.focus();
}
function save(start) {
  try {
    const code = props.normalize(draft.value);
    if (
      props.rows.includes(code) &&
      code !== original.value &&
      (original.value || !start)
    )
      throw Error("已保存这套连段，可直接点练习。");
    emit("update", original.value, code);
    if (start) emit("practice", code);
    else edit();
  } catch (e) {
    error.value = e.message;
  }
}
</script>
<template>
  <dialog
    ref="dialog"
    aria-label="管理自定义连段"
    @cancel.prevent="emit('close')"
    @click.self="emit('close')"
  >
    <div class="customSheet">
      <header>
        <strong>自定义连段</strong><small>{{ name }}</small>
        <button aria-label="关闭" @click="emit('close')">
          <UiIcon name="X" />
        </button>
      </header>
      <form @submit.prevent="save(false)">
        <label for="drill-code">{{ original ? "编辑连段" : "添加连段" }}</label>
        <input
          id="drill-code"
          ref="input"
          v-model="draft"
          aria-label="输入连段"
          placeholder="2MP > DRC, 5MK, 2HP"
          @input="error = ''"
        />
        <small
          >输入 2～12 步，支持有示范时点的跳攻起手（如 j.HP）、站蹲普通技和
          DRC，末招可接 214 或 236 必杀技。</small
        >
        <small v-if="error" role="alert">{{ error }}</small>
        <div class="drillActions">
          <button v-if="original" type="button" @click="edit()">
            取消编辑
          </button>
          <button>{{ original ? "保存修改" : "添加" }}</button>
          <button type="button" class="saveStart" @click="save(true)">
            保存并练习
          </button>
        </div>
      </form>
      <b>已保存 · {{ rows.length }}</b>
      <div class="list">
        <p v-if="!rows.length">还没有为{{ name }}添加连段。</p>
        <article v-for="code in rows" :key="code">
          <div class="code">{{ code }}<CommandSteps :code="code" /></div>
          <div v-if="deleting === code" class="drillActions">
            <button @click="deleting = ''">取消</button>
            <button
              class="danger"
              @click="
                emit('update', code, '');
                deleting = '';
                if (original === code) edit();
              "
            >
              确认删除
            </button>
          </div>
          <div v-else class="drillActions">
            <button @click="edit(code)">编辑</button>
            <button @click="deleting = code">删除</button>
            <button class="play" @click="emit('practice', code)">练习</button>
          </div>
        </article>
      </div>
    </div>
  </dialog>
</template>
<style scoped>
dialog {
  width: min(580px, 95vw);
  max-width: none;
  max-height: none;
  margin: auto;
  padding: 0;
  background: #211a2b;
  border: 1px solid #594968;
  color: #faf4ff;
  border-radius: 16px;
}
dialog::backdrop {
  background: #090611ca;
}
.customSheet,
form {
  display: grid;
  gap: 10px;
}
.customSheet {
  max-height: 92dvh;
  overflow: auto;
  padding: 18px;
  font-size: 14px;
  grid-template-columns: minmax(0, 1fr);
}
header,
.drillActions,
article {
  display: flex;
  gap: 7px;
  align-items: center;
}
strong {
  font-size: 19px;
}
header button,
.drillActions {
  margin-left: auto;
}
.drillActions {
  flex-wrap: wrap;
  justify-content: flex-end;
}
form .drillActions {
  width: 100%;
}
form {
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
@media (max-width: 440px) {
  .customSheet {
    padding: 12px;
  }
  .drillActions button {
    font-size: 12px;
    padding: 0 7px;
  }
}
input {
  width: 100%;
  min-width: 0;
  color: white;
  background: #16111d;
  border-radius: 8px;
  border: 1px solid #594968;
  padding: 11px;
  font: bold 15px monospace;
}
small,
p {
  color: var(--sub);
}
button {
  white-space: nowrap;
  background: #392f46;
  color: inherit;
  border-radius: 7px;
  min-height: 34px;
  padding: 0 10px;
  font-weight: 650;
}
button:hover {
  background: #504060;
}
button.saveStart {
  background: var(--gold);
  color: #201725;
}
.play {
  color: var(--gold);
}
.danger,
[role="alert"] {
  color: #ff9ba7;
}
article {
  flex-wrap: wrap;
  border-top: 1px solid #43364f;
  padding: 12px 0;
}
.code {
  flex: 1 1 225px;
  min-width: 0;
  overflow-wrap: anywhere;
  font: 600 14px monospace;
}
.list {
  overflow: auto;
  min-height: 60px;
}
</style>
