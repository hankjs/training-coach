<script setup>
import { publicAsset } from "./publicAsset.js";
import MoveFilm from "./MoveFilm.vue";
import FigureLayer from "./FigureLayer.vue";
import { nativeRig } from "./rig";
import UiIcon from "./UiIcon.vue";
import { ref, computed, shallowRef, onUnmounted, watch } from "vue";
import LabList from "./LabList.vue";
import db from "./library.json";
import { decode, camera, decompress, moveName, fixed, scale } from "./native";
import { normalize } from "./lab";
const props = defineProps({ who: String, initial: Object });
defineEmits(["pick", "legacy"]);
const meta = shallowRef(),
  data = shallowRef(),
  shapes = shallowRef(),
  actors = shallowRef(),
  frames = shallowRef([]);
const films = db.frames.filter((f) => f.c === props.who && f.clips);
const filmId = ref(
  props.initial?.clips
    ? props.initial.id
    : (films.find((f) => f.cmd === "5HK") || films[0])?.id,
);
const film = computed(() => films.find((f) => f.id === filmId.value));
const filmOptions = films.map((f) => [
  f.id,
  [
    f.cmd,
    f.cn,
    f.name,
    f.group,
    f.clips[0].input !== f.cmd ? f.clips[0].input : "",
  ].join(" "),
]);
const gallery = ref(
  !!films.length && (!props.initial || !!props.initial.clips),
);
const search = ref("");
const filteredFilms = computed(() =>
  filmOptions.filter(([, text]) =>
    text.toLowerCase().includes(search.value.trim().toLowerCase()),
  ),
);
function nativeMode(i) {
  gallery.value = false;
  if (location.hash.startsWith("#film/"))
    history.replaceState(null, "", location.pathname + location.search);
  mode.value = i;
  if (meta.value) change(i);
  else if (!loading) load();
}
const mode = ref(0),
  selected = ref(""),
  error = ref(""),
  t = ref(0),
  speed = ref(0.5),
  playing = ref(false),
  loop = ref(true);
const solo = ref(true),
  showH = ref(false),
  showS = ref(true),
  figure = ref(true),
  details = ref(false);
const kinds = {
  block: "防御",
  counter: "反击测试",
  air: "空中",
  defend: "防守",
  dash: "冲刺",
  impact: "冲击",
  measure: "距离",
  special: "特殊动作",
  normals: "普通技",
  motion: "移动",
};
const buttons = [
  "5LP",
  "5MP",
  "5HP",
  "5LK",
  "5MK",
  "5HK",
  "2LP",
  "2MP",
  "2HP",
  "2LK",
  "2MK",
  "2HK",
  "8LP",
  "8MP",
  "8HP",
  "8LK",
  "8MK",
  "8HK",
];
const person = computed(() => actors.value?.[props.who]);
function label(w, id) {
  return normalize(actors.value?.[w]?.cmd?.[id]) || "";
}
const clips = computed(() => {
  const list = [];
  for (const c of meta.value || []) {
    const [cid, kind, , , n, segments, a, b] = c;
    if (mode.value < 2) {
      if (kind !== ["normals", "motion"][mode.value]) continue;
      for (const [segment, l, r] of segments) {
        const name = moveName(segment);
        if (list.some((x) => x.name === name)) continue;
        list.push({
          c,
          key: cid + "-" + l,
          l,
          r,
          name,
          title: name + " · " + (db.aliases[name] || ""),
        });
      }
    } else {
      const desc = (who, ids) =>
        ids.map((id) => label(who, id) + " #" + id).join(" / ");
      list.push({
        c,
        key: String(cid),
        l: 0,
        r: n - 1,
        title:
          kinds[kind] +
          "　" +
          (desc(props.who, b) || "—") +
          "　对 " +
          (desc("Ingrid", a) || "待机") +
          " · " +
          cid,
      });
    }
  }
  if (mode.value === 0)
    list.sort((a, b) => buttons.indexOf(a.name) - buttons.indexOf(b.name));
  return list;
});
const anchor = ref([0, 0]);
const picked = computed(() =>
  clips.value.find((v) => v.key === selected.value),
);
const options = computed(() => clips.value.map((v) => [v.key, v.title]));
const cur = computed(() => frames.value[t.value]);
const view = computed(() =>
  frames.value.length ? camera(frames.value, solo.value) : "0 0 1 1",
);
const last = computed(() => frames.value.length - 1);
const names = computed(() => ["Ingrid", props.who]);
const events = computed(() =>
  frames.value
    .map((v, i) => ({ ...v, i }))
    .filter((v, i) => v.impact || (v.attack && !frames.value[i - 1]?.attack)),
);
let req = 0,
  raf,
  then,
  carry;
function pause() {
  playing.value = false;
  cancelAnimationFrame(raf);
}
function seek(n) {
  pause();
  t.value = Math.max(0, Math.min(last.value, Number(n)));
}
function play() {
  if (playing.value) return pause();
  if (t.value === last.value) t.value = 0;
  playing.value = true;
  then = performance.now();
  carry = 0;
  function tick(now) {
    carry += Math.min(now - then, 100) * 0.06 * speed.value;
    then = now;
    if (carry >= 1) {
      const advance = Math.floor(carry);
      carry -= advance;
      if (t.value === last.value) {
        if (!loop.value) return pause();
        t.value = 0;
      } else t.value = Math.min(last.value, t.value + advance);
    }
    raf = requestAnimationFrame(tick);
  }
  raf = requestAnimationFrame(tick);
}
function hide() {
  if (document.hidden) pause();
}
document.addEventListener("visibilitychange", hide);
onUnmounted(() => {
  req++;
  pause();
  document.removeEventListener("visibilitychange", hide);
});
function change(i, initial) {
  pause();
  mode.value = i;
  solo.value = i !== 2;
  const target = initial?.cmd || ["5HK", "前走", ""][i];
  const ids = initial
    ? person.value?.links?.[initial.id.split("/").slice(2).join("/")]
    : null;
  const hit =
    i < 2
      ? clips.value.find((x) => x.name === target)
      : clips.value.find((x) =>
          x.c[7].some(
            (id) => ids?.includes(id) || label(props.who, id) === target,
          ),
        );
  selected.value = (hit || (initial ? null : clips.value[0]))?.key || "";
}
let previewKey = "";
function demonstrate(key) {
  if (selected.value === key) {
    seek(0);
    play();
    return;
  }
  previewKey = key;
  selected.value = key;
}
watch(selected, async () => {
  pause();
  const ticket = ++req;
  frames.value = [];
  t.value = 0;
  error.value = "";
  if (!picked.value) return;
  const { c, l, r } = picked.value;
  try {
    const rows = await decompress(data.value.slice(c[2], c[3]));
    if (ticket !== req) return;
    if (rows.length !== c[4]) throw Error("采集帧数不符");
    anchor.value = rows[Math.max(0, l - 1)].slice(1).map((p) => p[0]);
    frames.value = decode(rows.slice(l, r + 1), shapes.value);
    if (previewKey === selected.value && !document.hidden) play();
    previewKey = "";
  } catch (e) {
    error.value = "无法读取实测帧 · " + e.message;
  }
});
let loading = false;
async function load(initial) {
  loading = true;
  error.value = "";
  try {
    const get = async (key) => {
      const r = await fetch(publicAsset(key));
      if (!r.ok) throw Error(key);
      return r;
    };
    const index = await (await get("native/index.json")).json();
    const record = index[props.who];
    if (!record) {
      meta.value = [];
      return;
    }
    const [id, clips] = record;
    [data.value, shapes.value, actors.value] = await Promise.all([
      get("native/" + id + ".bin").then((r) => r.arrayBuffer()),
      get("native/shapes.json").then((r) => r.json()),
      get("lab/actors.json").then((r) => r.json()),
    ]);
    meta.value = clips;
    if (gallery.value) return;
    change(mode.value, initial);
  } catch (e) {
    error.value = "实测文件读取失败 · " + e.message;
  } finally {
    loading = false;
  }
}
if (!gallery.value) {
  mode.value = props.initial && !buttons.includes(props.initial.cmd) ? 2 : 0;
  load(props.initial);
}
const u = (x) => x / 65536;
const colors = ["#ffa58f", "#86e5ff"];
const status = (p) =>
  p.block ? "防御硬直 " + p.block : p.hit ? "受击硬直 " + p.hit : "";
const grid = computed(() => view.value.split(" ").map(Number));
const rigs = computed(() =>
  names.value.map((w, i) =>
    nativeRig(
      frames.value,
      i,
      (id) =>
        label(w, id) ||
        (i === 1 && mode.value === 0 && id >= 600 && id < 700
          ? picked.value?.name
          : ""),
      w,
    ),
  ),
);
const sizes = computed(() =>
  names.value.map((w) => {
    const idle = actors.value?.[w]?.styles?.[0]?.[1]?.hurt?.[0]?.[2] || [];
    return [
      Math.max(40, ...idle.map((b) => b[1])) / 40,
      Math.max(166, ...idle.map((b) => b[3])) / 166,
    ];
  }),
);
const people = computed(() =>
  cur.value.pair.map((p, i) =>
    solo.value && !i
      ? null
      : {
          x: u(p.x),
          y: u(p.y),
          face: p.right ? 1 : -1,
          side: i,
          state: rigs.value[i][t.value],
          size: sizes.value[i],
        },
  ),
);
</script>
<template>
  <section class="trace">
    <header>
      <strong>逐帧实测</strong
      ><button
        @click="
          pause();
          $emit('pick');
        "
      >
        {{ db.fighters[who] }} <UiIcon name="ChevronDown" />
      </button>
    </header>
    <div class="line">
      <button
        v-if="films.length"
        :class="{ lit: gallery }"
        @click="
          pause();
          gallery = true;
        "
      >
        判定实录
      </button>
      <button
        v-for="(v, i) in ['普通技数据', '移动', '双人采集']"
        :class="{ lit: !gallery && i === mode }"
        @click="nativeMode(i)"
      >
        {{ v }}
      </button>
    </div>
    <small v-if="!films.length">该角色暂无本地判定动图。</small>
    <div class="gallery" v-if="gallery">
      <aside>
        <div class="lookup">
          <UiIcon name="Search" />
          <input
            v-model="search"
            enterkeyhint="search"
            type="text"
            placeholder="搜索指令、招式或别名"
            aria-label="筛选判定实录"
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
          <LabList title="选择实录招式" :items="filmOptions" v-model="filmId" />
        </div>
        <MoveFilm :move="film" :key="filmId" standalone />
        <p v-if="film.src !== 'sf6-moves'">
          FAT · 发生 {{ film.start ?? "—" }}　持续
          {{ film.active ?? "—" }}　收招 {{ film.end ?? "—" }}
        </p>
        <p v-else>此版本暂无独立帧表。</p>
      </div>
    </div>
    <p v-else-if="error">{{ error }}</p>
    <p v-else-if="!meta">读取训练场记录…</p>
    <p v-else-if="!meta.length">该角色暂无训练场逐帧采集。</p>
    <template v-else>
      <div v-if="mode !== 2" :class="['keys', { motion: mode === 1 }]">
        <button
          v-for="v in clips"
          :class="{ on: selected === v.key }"
          @click="demonstrate(v.key)"
        >
          {{ v.name }}
        </button>
      </div>
      <LabList
        v-else
        v-model="selected"
        title="按动作编号或指令找采集"
        :items="options"
        @open="pause"
      />
      <p v-if="!selected">没有找到这招的对应实测片段。</p>
      <template v-if="cur">
        <div class="mat">
          <div class="labels">
            <span
              v-for="(p, i) in cur.pair"
              v-show="!solo || i === 1"
              :style="{ color: colors[i] }"
              >{{ i + 1 }}P {{ db.fighters[names[i]] }}　{{
                label(names[i], p.id)
              }}
              #{{ p.id }}<br />动作帧 {{ p.af }} ·
              {{ rigs[i][t].track ? "分招示意" : "通用示意" }}　{{
                p.stop ? "卡肉 " + p.stop : status(p)
              }}</span
            >
          </div>
          <div class="scene">
            <FigureLayer v-if="figure" :view="view" :actors="people" /><svg
              :viewBox="view"
              aria-label="世界坐标实测碰撞框"
            >
              <defs>
                <pattern
                  id="world"
                  width="50"
                  height="50"
                  patternUnits="userSpaceOnUse"
                >
                  <path
                    d="M50 0H0V50"
                    fill="none"
                    stroke="#978dad"
                    stroke-opacity=".22"
                    stroke-width="1"
                  />
                </pattern>
              </defs>
              <rect
                :x="grid[0]"
                :y="grid[1]"
                :width="grid[2]"
                :height="grid[3]"
                fill="url(#world)"
              />
              <path d="M-3000 0H3000" stroke="#b2a4ad" stroke-width="1.5" />
              <g transform="scale(1,-1)">
                <g v-for="(p, i) in cur.pair" v-show="!solo || i === 1">
                  <line
                    :x1="u(anchor[i])"
                    :x2="u(anchor[i])"
                    y1="-15"
                    y2="500"
                    :stroke="colors[i]"
                    opacity=".45"
                    stroke-dasharray="4 5"
                  />
                  <g
                    v-for="(rows, j) in [
                      showH ? p.hurt : [],
                      showS ? p.strike : [],
                    ]"
                    :stroke="j ? '#ff6354' : '#52ddff'"
                    :fill="j ? '#ff5143' : '#35ccff'"
                    :fill-opacity="figure ? 0.09 : 0.15"
                  >
                    <rect
                      v-for="[l, r, b, h] in rows"
                      :x="u(l)"
                      :y="u(b)"
                      :width="u(r - l)"
                      :height="u(h - b)"
                      vector-effect="non-scaling-stroke"
                      stroke-width="1.3"
                    />
                  </g>
                  <path
                    :d="
                      'M' +
                      u(p.x) +
                      ' ' +
                      u(p.y) +
                      'h' +
                      (p.right ? 14 : -14) +
                      'm' +
                      (p.right ? -14 : 14) +
                      ' -7v14'
                    "
                    :stroke="colors[i]"
                    stroke-width="2.5"
                  />
                </g>
              </g>
            </svg>
          </div>
          <div class="labels">
            <span>采集帧 {{ cur.f }}</span
            ><span>{{
              solo
                ? "位移 " + fixed(cur.pair[1].x - anchor[1])
                : "横距 " + fixed(Math.abs(cur.pair[0].x - cur.pair[1].x))
            }}</span
            ><span>{{ t + 1 }} / {{ frames.length }}</span>
          </div>
        </div>
        <div class="timeline">
          <i
            v-for="f in frames"
            :style="{
              background: f.impact
                ? '#fff'
                : f.freeze
                  ? '#ffc980'
                  : f.attack
                    ? '#f76557'
                    : '#473d54',
            }"
          />
        </div>
        <input
          type="range"
          :value="t"
          :max="last"
          min="0"
          @input="seek($event.target.value)"
          aria-label="实测时间轴"
        />
        <div class="line">
          <button @click="seek(0)" aria-label="回首帧">
            <UiIcon name="SkipBack" /></button
          ><button @click="seek(t - 1)" aria-label="−1F">
            <UiIcon name="StepBack" :size="17" /> 1F</button
          ><button class="lit" @click="play">
            <UiIcon :name="playing ? 'Pause' : 'Play'" :size="15" />
            {{ playing ? "暂停" : "播放" }}</button
          ><button @click="seek(t + 1)" aria-label="+1F">
            <UiIcon name="StepForward" :size="17" /> 1F</button
          ><button @click="speed = speed === 1 ? 0.125 : speed * 2">
            {{ speed }}×
          </button>
        </div>
        <div class="line">
          <button :class="{ on: loop }" @click="loop = !loop">
            <UiIcon name="Repeat2" :size="15" /> 循环</button
          ><button @click="solo = !solo">
            {{ solo ? "看双方" : "聚焦 2P" }}</button
          ><button
            :disabled="!events.length"
            @click="seek((events.find((x) => x.i > t) || events[0]).i)"
          >
            下一事件
          </button>
        </div>
        <div class="line">
          <button :class="{ red: showS }" @click="showS = !showS">攻击框</button
          ><button :class="{ blue: showH }" @click="showH = !showH">
            受击框</button
          ><button :class="{ on: figure }" @click="figure = !figure">
            人偶</button
          ><button @click="details = !details">
            数值 <UiIcon :name="details ? 'Minus' : 'Plus'" :size="14" />
          </button>
        </div>
        <div v-if="details" class="numbers">
          <div v-for="(p, i) in cur.pair">
            <b
              >{{ i + 1 }}P　X {{ fixed(p.x) }}　Y {{ fixed(p.y) }}　{{
                p.right ? "朝右" : "朝左"
              }}</b
            ><br />
            HP {{ p.hp }}　斗气 {{ p.drive }}　SA {{ p.superMeter }}　输入
            {{ p.input }}<br />
            卡肉 {{ p.stop }}　受击 {{ p.hit }}　防御 {{ p.block }}
            <template v-for="(rows, j) in [p.hurt, p.strike]"
              ><div v-for="box in rows">
                {{ j ? "攻" : "受" }}　{{
                  box.slice(0, 4).map(fixed).join("　")
                }}
              </div></template
            >
          </div>
          采集 #{{ picked.c[0] }} · SHA256 {{ picked.c[8] }}
        </div>
        <small
          >训练场 26450656 · 2P 输入分段，动作帧从 0 起。每格
          0.5，虚线为起点。时间条红色为攻击框，金色为卡肉，白色为受击或防御变化。框坐标按左、右、下、上排列。指令名按本地表匹配，动作姿态为示意，位置和框体取自实测。未显示独立飞行道具。</small
        >
      </template>
    </template>
    <button
      class="legacy"
      @click="
        pause();
        $emit('legacy');
      "
    >
      招式框体与移动 <UiIcon name="ArrowRight" />
    </button>
  </section>
</template>
<style scoped>
.trace {
  padding: 10px 14px;
  font-family: system-ui;
  font-variant-numeric: tabular-nums;
}
button {
  background: #292232;
  border: 1px solid #3c3346;
  border-radius: 9px;
  padding: 6px 3px;
  font-size: 13px;
}
header button {
  padding: 6px 12px;
  color: var(--gold);
}
.line,
.labels {
  display: flex;
  gap: 5px;
  margin: 8px 0;
}
.line button {
  flex: 1;
}
.keys {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 4px;
  margin: 9px 0;
}
.motion {
  grid-template-columns: repeat(5, 1fr);
}
.keys button {
  min-height: 34px;
}
.on {
  color: #ffd294;
  border-color: #b08758;
  background: #392d2a;
}
.lit {
  background: #ffce8a;
  color: #251d19;
  font-weight: 700;
}
.mat {
  background: #100e19;
  border: 1px solid #42354f;
  border-radius: 13px;
  overflow: hidden;
}
.labels {
  justify-content: space-between;
  font-size: 12px;
  padding: 0 10px;
  color: #d3c7d9;
}
.labels span:last-child {
  text-align: right;
}
.scene {
  position: relative;
  background: #211b2c;
}
svg:not(.glyph) {
  position: relative;
  display: block;
  width: 100%;
}
.timeline {
  display: flex;
  height: 7px;
  margin: 10px 7px 0;
}
.timeline i {
  flex: 1;
}
.blue {
  color: #6adeff;
}
.red {
  color: #ff8177;
}
small,
.numbers {
  display: block;
  white-space: normal;
  color: #b7aac1;
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.numbers {
  color: #eddfed;
  background: #211b2c;
  padding: 10px;
}
.numbers > div {
  margin-bottom: 9px;
}
.legacy {
  margin-top: 16px;
  color: #ffce8a;
  width: 100%;
}
</style>

<style scoped>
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
