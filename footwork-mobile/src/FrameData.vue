<script setup>
import { computed, ref, watch } from "vue";
import db from "./library.json";
import FrameStats from "./FrameStats.vue";
import MoveFilm from "./MoveFilm.vue";
import LabList from "./LabList.vue";
import UiIcon from "./UiIcon.vue";
const props = defineProps({ who: String, initial: Object });
const films = db.frames
  .filter((f) => f.c === props.who)
  .sort((a, b) => Number(!!b.clips) - Number(!!a.clips));
const filmId = ref(
  props.initial?.id ??
    (films.find((f) => f.cmd === "5HK" && f.clips) || films[0])?.id,
);
const film = computed(() => films.find((f) => f.id === filmId.value));
watch(film, (move) => {
  if (!move?.clips && location.hash.startsWith("#film/"))
    history.replaceState(null, "", location.pathname + location.search);
});
const filmOptions = films.map((f) => [
  f.id,
  [
    f.cmd,
    f.cn,
    f.name,
    f.group,
    f.clips && f.clips[0].input !== f.cmd ? f.clips[0].input : "",
    f.clips ? "· 动图" : "",
  ].join(" "),
]);
const search = ref("");
const filteredFilms = computed(() =>
  filmOptions.filter(([, text]) =>
    text.toLowerCase().includes(search.value.trim().toLowerCase()),
  ),
);
</script>
<template>
  <h2>帧数据</h2>
  <div class="gallery" v-if="film">
    <aside>
      <div class="lookup">
        <UiIcon name="Search" />
        <input
          v-model="search"
          enterkeyhint="search"
          type="text"
          placeholder="搜索指令、招式或别名"
          aria-label="筛选帧数据"
        />
        <button
          type="button"
          v-if="search"
          aria-label="清除关键词"
          @click="search = ''"
        >
          <UiIcon name="X" />
        </button>
      </div>
      <div class="film-list">
        <button
          v-for="[id, title] in filteredFilms"
          :key="id"
          :aria-pressed="id === filmId"
          @click="filmId = id"
        >
          {{ title }}
        </button>
        <p v-if="!filteredFilms.length">没有匹配的招式</p>
      </div>
    </aside>
    <div class="screen">
      <div class="mobile-select">
        <LabList title="选择招式" :items="filmOptions" v-model="filmId" />
      </div>
      <MoveFilm v-if="film.clips" :move="film" :key="filmId" standalone />
      <template v-else>
        <h3>{{ film.cmd }} {{ film.cn || film.name }}</h3>
        <p>此招暂无判定动图。</p>
      </template>
      <FrameStats v-if="film.src !== 'sf6-moves'" :item="film" />
      <p v-else>此版本暂无独立帧表。</p>
    </div>
  </div>
  <p v-else>这个角色暂时没有帧数据，请切换角色。</p>
</template>
<style scoped>
button {
  background: #292232;
  border: 1px solid #3c3346;
  border-radius: 9px;
  padding: 6px 3px;
  font-size: 13px;
}
.gallery aside {
  display: none;
}
@media (min-width: 900px) {
  .gallery {
    display: grid;
    grid-template-columns: minmax(275px, 32%) 1fr;
    gap: 24px;
  }
  .gallery aside {
    display: flex;
    flex-direction: column;
    gap: 8px;
    height: calc(100dvh - 262px);
    min-height: 360px;
  }
  .gallery .lookup {
    min-height: 46px;
    padding-block: 0;
  }
  .film-list {
    overflow: auto;
    scrollbar-color: #594669 transparent;
  }
  .film-list button {
    display: block;
    text-align: left;
    width: 100%;
    padding: 10px 12px;
    margin-bottom: 4px;
  }
  .film-list button:hover {
    border-color: var(--gold);
  }
  .film-list button[aria-pressed="true"] {
    background: var(--gold);
    color: #211929;
  }
  .mobile-select {
    display: none;
  }
  .screen {
    min-width: 0;
  }
}
</style>
