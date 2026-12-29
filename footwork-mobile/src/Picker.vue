<script setup>
import UiIcon from "./UiIcon.vue";
import { ref, computed, onMounted, onUnmounted } from "vue";
import { card, lineup } from "./roster";
const props = defineProps({
  mode: String,
  initial: String,
  names: Object,
  options: Array,
  title: String,
});
const emit = defineEmits(["choose", "close"]);
const current = ref(props.initial);
const focused = ref("");
const query = ref("");
const normalize = (s) => s.replace(/[.\s-]/g, "").toLowerCase();
const matches = computed(() =>
  lineup.filter((c) =>
    normalize(c + props.names[c]).includes(normalize(query.value)),
  ),
);
const root = ref();
const previous = document.activeElement;
onMounted(() => {
  root.value.focus({ preventScroll: true });
  root.value.querySelector(".selected")?.scrollIntoView({ block: "center" });
});
onUnmounted(() => previous?.focus({ preventScroll: true }));
function trap(e) {
  const items = root.value.querySelectorAll("button:not([disabled]),input");
  const first = items[0],
    last = items[items.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    last.focus();
    e.preventDefault();
  } else if (!e.shiftKey && document.activeElement === last) {
    first.focus();
    e.preventDefault();
  }
}
</script>
<template>
  <div class="pickerLayer" @click.self="emit('close')">
    <section
      class="picker"
      ref="root"
      :class="{ gallery: mode === 'characters' }"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
      tabindex="-1"
      @keydown.tab="trap"
    >
      <div class="pickerHead">
        <div>
          <small v-if="mode === 'characters'">CHARACTER SELECT</small
          ><b>{{ title }}</b>
        </div>
        <button type="button" @click="emit('close')" aria-label="关闭选择">
          <UiIcon name="X" />
        </button>
      </div>
      <template v-if="mode === 'characters'">
        <div class="lookup">
          <input
            v-model="query"
            autocomplete="off"
            placeholder="搜索中文名或英文名"
            aria-label="搜索角色"
          /><button v-if="query" @click="query = ''" aria-label="清空搜索">
            <UiIcon name="X" /></button
          ><span>{{ matches.length }} / {{ lineup.length }}</span>
        </div>
        <div class="cardScroll" :key="query">
          <div class="cast">
            <div class="slot" v-for="c in matches" :key="c">
              <button
                type="button"
                :aria-label="names[c] + ' ' + c"
                :aria-pressed="current === c"
                class="fighterCard"
                :class="{ selected: current === c }"
                @focus="focused = c"
                @blur="focused = ''"
                @click="current = c"
              >
                <img :src="card(c)" alt="" draggable="false" />
                <img
                  v-if="current === c || focused === c"
                  class="activeArt"
                  :src="card(c, true)"
                  alt=""
                  draggable="false"
                />
              </button>
            </div>
          </div>
          <p v-if="!matches.length">没有匹配的角色</p>
        </div>
        <div class="accept">
          <div aria-live="polite">
            <b>{{ names[current] }}</b><small
              >{{ current }}
              {{ current === "Tifa" ? "· 暂无内置数据" : "" }}</small
            >
          </div>
          <button
            type="button"
            :disabled="!matches.includes(current)"
            @click="emit('choose', current)"
          >
            确认选择　<UiIcon name="ArrowRight" />
          </button>
        </div>
      </template>
      <div v-else class="options">
        <button
          type="button"
          v-for="s in options"
          :key="s"
          :aria-pressed="s === initial"
          @click="emit('choose', s)"
        >
          {{ s }}<span><UiIcon v-if="s === initial" name="Check" /></span>
        </button>
      </div>
    </section>
  </div>
</template>
<style scoped>
.pickerLayer {
  position: fixed;
  inset: 0;
  background: #090514ce;
  display: flex;
  align-items: flex-end;
  z-index: 12;
}
.picker {
  width: 100%;
  max-width: 660px;
  margin: 0 auto;
  background: #211b2c;
  display: flex;
  flex-direction: column;
  max-height: 94%;
  border-radius: 20px 20px 0 0;
  outline: none;
  overflow: hidden;
  box-shadow: 0 -12px 55px #00000080;
}
.pickerHead,
.accept,
.options button {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.pickerHead,
.accept {
  padding: 12px 18px;
  flex: none;
}
.pickerHead small,
.accept small {
  display: block;
  color: #c9afd6;
  font: 700 10px/1.6 system-ui;
  letter-spacing: 1.3px;
}
.pickerHead b,
.accept b {
  font-size: 19px;
}
.pickerHead button {
  width: 42px;
  border-radius: 50%;
  background: #ffffff10;
}
.options {
  overflow: auto;
  padding: 0 16px 16px;
}
.options button {
  width: 100%;
  border-top: 1px solid #ffffff18;
  font-size: 16px;
  min-height: 52px;
}
.options [aria-pressed="true"] {
  color: var(--gold);
  font-weight: 700;
}
.gallery {
  height: 96%;
  max-height: 96%;
  background: #1e1728;
}
.gallery .lookup {
  width: auto;
  margin: 0 15px 12px;
  background: #0a061881;
  flex: none;
  padding: 0 12px;
  height: 42px;
}
.lookup span {
  font-size: 12px;
  color: #cbbacf;
  white-space: nowrap;
}
.cardScroll {
  flex: 1;
  overflow: auto;
  overscroll-behavior: contain;
  background: repeating-linear-gradient(
    110deg,
    transparent 0 35px,
    #be80f40a 36px 37px
  );
  padding: 10px 6px 16px;
  scrollbar-width: thin;
}
.cardScroll p {
  text-align: center;
}
.cast {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  width: 82%;
  margin: auto;
  row-gap: 5px;
}
.slot {
  position: relative;
  min-width: 0;
  aspect-ratio: 575/987.5;
}
.fighterCard {
  position: absolute;
  top: 0;
  left: -29%;
  width: 158%;
  height: 100%;
  padding: 0;
  clip-path: polygon(40.87% 0, 100% 0, 59.13% 100%, 0 100%);
  background: #302540;
}
.fighterCard img {
  width: 100%;
  height: 100%;
  display: block;
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.activeArt {
  opacity: 0;
}
.fighterCard:is(.selected, :active, :focus-visible) .activeArt {
  opacity: 1;
}
.fighterCard:focus-visible {
  outline: 0;
}
.fighterCard.selected::after,
.fighterCard:focus-visible::after {
  content: "";
  position: absolute;
  inset: 0;
  clip-path: polygon(
    40.87% 0,
    100% 0,
    59.13% 100%,
    0 100%,
    40.87% 0,
    41.9% 1.6%,
    2.5% 98.4%,
    58% 98.4%,
    97.5% 1.6%,
    41.9% 1.6%
  );
  background: var(--gold);
}
.accept {
  border-top: 1px solid #483851;
  background: #21192f;
  gap: 6px;
}
.accept button {
  border-radius: 10px;
  color: #241121;
  font-weight: 800;
  padding: 0 15px;
  background: var(--gold);
}
@media (min-width: 520px) {
  .cast {
    width: 86%;
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
@media (max-height: 520px) {
  .pickerHead,
  .accept {
    padding: 5px 12px;
  }
  .pickerHead small {
    display: none;
  }
  .gallery {
    height: 100%;
    max-height: 100%;
  }
}
</style>
