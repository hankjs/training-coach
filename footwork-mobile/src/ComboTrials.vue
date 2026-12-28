<script setup>
import { computed, ref } from "vue";
import { trialKey, readRecord, lastSession } from "./practiceProgress.js";
import UiIcon from "./UiIcon.vue";
import CommandSteps from "./CommandSteps.vue";
import db from "./library.json";
import { parseRoute } from "./combo.js";
import TrialTiming from "./TrialTiming.vue";
import trials from "./trials.json";

const props = defineProps({ who: String });
defineEmits(["practice"]);
const names = ["初级", "中级", "高级"];
const key = trialKey(props.who);
const level = ref(
  [1, 2].includes(Number(localStorage[key])) ? Number(localStorage[key]) : 0,
);
const checks = ref(readRecord(localStorage[key + ":done"]));
const last = lastSession(localStorage) ?? {};
const levels = trials[props.who];
const partial = levels?.some((list) => list.includes(null));
const frames = db.frames.filter((f) => f.c === props.who);
function setLevel(i) {
  level.value = i;
  localStorage[key] = i;
}
function toggle(id) {
  checks.value[id] = !checks.value[id];
  localStorage[key + ":done"] = JSON.stringify(checks.value);
}
function supported(code) {
  if (!code) return false;
  try {
    parseRoute(code, frames);
    return true;
  } catch {
    return false;
  }
}
const rows = computed(() =>
  levels[level.value].map((code, i) => ({
    id: level.value + "-" + i,
    code,
    can: supported(code),
  })),
);
const done = computed(
  () => rows.value.filter((r) => checks.value[r.id]).length,
);
</script>
<template>
  <section class="trials" v-if="levels">
    <div class="summary">
      <strong>{{ db.fighters[who] }} · 经典操作</strong
      ><span>{{ names[level] }} 已完成 {{ done }} / {{ rows.length }}</span>
    </div>
    <div class="levels">
      <button
        v-for="(label, i) in names"
        :aria-pressed="level === i"
        @click="setLevel(i)"
      >
        {{ label }} <b>{{ levels[i].length }}</b>
      </button>
    </div>
    <p v-if="partial">
      按玩家攻略和通关演示整理，关数待复核。已收录
      {{ levels[level].filter(Boolean).length }} / {{ rows.length }} 关指令。
    </p>
    <p v-else>
      经典操作全关可计时。标有「示范节奏」的练习按示范间隔 ±4F 判定。
    </p>
    <details>
      <summary>指令说明</summary>
      <p>
        练习通过后自动记录，也可点左侧手动修改，带「练习」的关卡支持输入计时。CH
        康特，PC 惩罚康特。数字按小键盘方向，5 回中，j. 空中，[ ] 蓄力，~
        派生，+ 同按。P 拳、K 脚，未标强度时请按游戏提示。DI 斗气迸放，DR
        绿冲，DRC 绿冲取消，SA 超必杀。部分蓄力时长、资源和站位需对照游戏。
      </p>
    </details>
    <div class="trialRow" v-for="(r, i) in rows" :key="r.id">
      <button
        class="tick"
        :aria-label="names[level] + (i + 1) + ' 完成'"
        :aria-pressed="!!checks[r.id]"
        @click="toggle(r.id)"
      >
        <UiIcon v-if="checks[r.id]" name="Check" :size="17" /><template
          v-else
          >{{ String(i + 1).padStart(2, "0") }}</template
        >
      </button>
      <div v-if="r.code" class="route">
        <small v-if="last.who === who && last.id === 'trial:' + level + ':' + i"
          >上次练习</small
        >
        <span class="notation">{{ r.code.replaceAll(" ", " › ") }}</span>
        <CommandSteps :code="r.code" />
        <TrialTiming :who="who" :level="level" :index="i" />
      </div>
      <template v-else
        ><strong>{{ names[level] }} {{ i + 1 }}</strong
        ><small>待补指令</small></template
      >
      <button
        class="play"
        v-if="r.can"
        @click="$emit('practice', r.code, 'trial:' + level + ':' + i)"
      >
        练习
      </button>
    </div>
  </section>
  <p v-else>{{ db.fighters[who] }} 的经典操作连段挑战尚无可核对的关卡记录。</p>
</template>
<style scoped>
.summary,
.levels,
.trialRow,
.tick {
  display: flex;
  align-items: center;
}
.summary {
  justify-content: space-between;
  margin: 18px 0 12px;
  flex-wrap: wrap;
  gap: 4px;
}
small {
  margin-left: auto;
  color: var(--sub);
}
.summary span,
p,
details {
  font-size: 12px;
  color: var(--sub);
  line-height: 1.7;
}
details {
  margin-bottom: 10px;
}
summary {
  cursor: pointer;
  color: var(--gold);
}
.levels,
.trialRow {
  gap: 8px;
}
button {
  background: var(--card);
  border-radius: 8px;
  color: inherit;
  font-weight: 700;
  min-height: 36px;
}
.levels button {
  flex: 1;
}
.levels b {
  font-size: 12px;
  margin-left: 4px;
  opacity: 0.8;
}
.levels [aria-pressed="true"] {
  background: var(--gold);
  color: #261c23;
}
.trialRow {
  padding: 8px 0;
  border-bottom: 1px solid var(--border);
  font-size: 14px;
}
.tick {
  justify-content: center;
  width: 36px;
  flex: none;
  font-variant-numeric: tabular-nums;
  color: var(--sub);
}
.tick[aria-pressed="true"] {
  background: #88e7da;
  color: #142221;
}
.route {
  flex: 1;
  min-width: 0;
}
.notation {
  font:
    600 13px/1.6 ui-monospace,
    monospace;
  overflow-wrap: anywhere;
}
.play {
  color: var(--gold);
  padding: 0 10px;
  flex: none;
}
</style>
