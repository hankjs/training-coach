<script setup>
import { ref } from "vue";
import "./style.css";
import "./book.css";
import db from "./library.json";
import { lastSession } from "./practiceProgress.js";
import { card } from "./roster.js";
import UiIcon from "./UiIcon.vue";
import Picker from "./Picker.vue";
import ComboPractice from "./ComboPractice.vue";
import ComboTrials from "./ComboTrials.vue";
import FrameData from "./FrameData.vue";
import license from "./FAT.txt?raw";
import icons from "./Lucide.txt?raw";

const link = db.frames.find((f) =>
  f.clips?.some((v) => location.hash === "#film/" + v.file),
);
const last = lastSession(localStorage)?.who;
const who = ref(
  link?.c || (db.fighters[last] && last) || localStorage.fighter || "Ingrid",
);
const screen = ref(link ? "films" : "practice");
const picking = ref(false);
const initial = ref("");
const initialId = ref("");
function show(page, code = "", id = "") {
  if (page !== "films" && location.hash.startsWith("#film/"))
    history.replaceState(null, "", location.pathname + location.search);
  initial.value = code;
  initialId.value = id;
  screen.value = page;
  window.scrollTo(0, 0);
}
function choose(c) {
  picking.value = false;
  if (c === who.value) return;
  who.value = c;
  localStorage.fighter = c;
  if (location.hash.startsWith("#film/"))
    history.replaceState(null, "", location.pathname + location.search);
  show(screen.value);
}
</script>
<template>
  <div
    class="book"
    :class="{
      practiceBook: screen === 'practice',
      frameBook: screen === 'films',
    }"
  >
    <div class="mast">
      <div class="logo">
        <img src="/ingrid.png" alt="" />
        <div><b>街霸练习</b><small>COMBO LAB</small></div>
      </div>
      <button class="switch" @click="picking = true">
        <img
          v-if="screen === 'practice'"
          :src="card(who, true)"
          alt=""
          draggable="false"
        />
        <span>{{ db.fighters[who] }} <UiIcon name="ChevronDown" /></span>
      </button>
    </div>
    <ComboPractice
      v-if="screen === 'practice'"
      :key="who"
      :who="who"
      :initial="initial"
      :initial-id="initialId"
      :blocked="picking"
      @trials="show('trials')"
    />
    <template v-else-if="screen === 'trials'">
      <button class="back" @click="show('practice')">
        <UiIcon name="ArrowLeft" /> 返回练习
      </button>
      <ComboTrials
        :key="who"
        :who="who"
        @practice="(code, id) => show('practice', code, id)"
      />
    </template>
    <template v-else>
      <FrameData
        :key="who"
        :who="who"
        :initial="link?.c === who ? link : undefined"
      />
    </template>
    <details class="credits">
      <summary>资料来源与许可</summary>
      <p>
        Street Fighter 6 角色及游戏画面 © CAPCOM。判定动图来自 sf6-moves 和
        Fight Data Arena（Ultimate Frame Data）。帧表和参考连段来自
        D4RKONION/FAT（GPL-3.0），图标来自 Lucide。
      </p>
      <pre>{{ license }}</pre>
      <pre>{{ icons }}</pre>
    </details>
  </div>
  <nav>
    <button :class="{ gold: screen !== 'films' }" @click="show('practice')">
      <UiIcon name="Dumbbell" :size="21" />练习
    </button>
    <button :class="{ gold: screen === 'films' }" @click="show('films')">
      <UiIcon name="Clapperboard" :size="21" />帧数据
    </button>
  </nav>
  <Picker
    v-if="picking"
    mode="characters"
    title="切换角色"
    :initial="who"
    :names="db.fighters"
    @close="picking = false"
    @keydown.esc="picking = false"
    @choose="choose"
  />
</template>
<style scoped>
.back {
  color: var(--gold);
  margin: 12px 0;
}
.credits {
  color: var(--sub);
  font-size: 12px;
  margin-top: 22px;
}
.credits summary {
  cursor: pointer;
}
.credits pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
