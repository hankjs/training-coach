<script setup>
import { ref, computed, watch, shallowRef } from "vue";
import db from "./library.json";
import LabList from "./LabList.vue";
import UiIcon from "./UiIcon.vue";
import Reader from "./Reader.vue";
import Spar from "./Spar.vue";
import { plan, probes } from "./spar";
const props = defineProps(["who", "page", "session"]);
const emit = defineEmits(["go", "note"]);
const s = computed(() => props.session);
const data = shallowRef(),
  error = ref("");
const files = ["lab/coach", "lab/actors", "lab/spar", "native/shapes"];
Promise.all(files.map(async (k) => (await fetch("/" + k + ".json")).json()))
  .then(([index, actors, spar, shapes]) => {
    data.value = {
      index,
      actors,
      spar,
      shapes: Object.fromEntries(
        Object.entries(shapes).map(([k, bb]) => [
          k,
          bb.map((b) => b.slice(0, 4).map((x) => x / 65536)),
        ]),
      ),
    };
  })
  .catch(() => (error.value = "离线样本加载失败，请重新打开页面"));
const mine = ref(JSON.parse(localStorage.myMatches || "[]")),
  saved = ref(JSON.parse(localStorage.sceneStars || "[]"));
const ownKey = (c) => c.id + "/" + c.side;
const all = computed(() => data.value?.index[props.who] || []);
const pool = computed(() =>
  all.value.filter((x) => !s.value.mine || mine.value.includes(ownKey(x))),
);
const count = (xs) => new Set(xs.map((x) => x.id)).size;
const topics = {
  全部: () => true,
  对手靠近未见硬直: (x) => !x.rush && x.result === "未见硬直" && x.delta < 0,
  对手后移: (x) => !x.rush && x.delta > 0,
  己方受击: (x) => x.result === "己方受击",
  未见硬直: (x) => x.result === "未见硬直",
  绿冲起攻: (x) => x.rush,
  立回: (x) => !x.rush,
  收藏: (x) => saved.value.includes(x.key),
};
const groups = computed(() =>
  Object.entries(topics)
    .slice(1, -1)
    .map(([title, fn]) => {
      const rows = pool.value.filter(fn),
        freq = {};
      for (const x of rows) freq[x.cmd] = (freq[x.cmd] || 0) + 1;
      const top = Object.entries(freq).sort((a, b) => b[1] - a[1])[0];
      return { title, n: rows.length, top, rows };
    })
    .filter((x) => x.n),
);
const home = computed(
  () => groups.value.find((g) => g.title === "对手后移") || groups.value[0],
);
const items = computed(() =>
  pool.value.filter(
    (x) =>
      topics[s.value.topic](x) &&
      (!s.value.cmd || x.cmd === s.value.cmd) &&
      (!s.value.other || x.other === s.value.other),
  ),
);
const current = computed(
  () => items.value.find((x) => x.key === s.value.key) || items.value[0],
);
const experiments = computed(() =>
  probes(data.value.spar, data.value.shapes, props.who, current.value),
);
const example = computed(() => {
  for (const x of home.value?.rows || []) {
    if (x.result !== "未见硬直" || x.rush) continue;
    const [stand, retreat] = probes(
      data.value.spar,
      data.value.shapes,
      props.who,
      x,
    );
    if (
      stand &&
      retreat &&
      stand.text !== retreat.text &&
      stand.config.players[0].wait > 0 &&
      retreat.text.includes("再出招")
    )
      return x;
  }
});
function study(x) {
  read(home.value.title, "", x.key);
  s.value.mode = "原局";
  s.value.frame = x.t - 1;
}
function experiment(config) {
  const x = current.value;
  s.value.config = JSON.parse(JSON.stringify(config));
  s.value.source = { ...x, frame: x.t - 1 };
  emit("go", 7);
}
const pos = computed(() => items.value.indexOf(current.value));
const similar = computed(
  () =>
    items.value
      .filter(
        (x) =>
          x !== current.value &&
          x.cmd === current.value.cmd &&
          x.rush === current.value.rush,
      )
      .sort(
        (a, b) =>
          Math.abs(a.d - current.value.d) - Math.abs(b.d - current.value.d),
      )[0],
);
function select(x) {
  Object.assign(s.value, { key: x?.key, frame: null, compare: "" });
}
function read(topic = "全部", cmd = "", key = "") {
  Object.assign(s.value, {
    topic,
    cmd,
    other: "",
    mode: "预判",
    key,
    frame: null,
    compare: "",
  });
  emit("go", 6);
}
function compare() {
  const x = current.value;
  select(similar.value);
  s.value.mode = "原局";
  s.value.frame = current.value.t - 1;
  s.value.compare =
    "对照组 · " +
    x.id +
    " 第 " +
    (x.r + 1) +
    " 局 " +
    x.t +
    "F，横距 " +
    x.d +
    "，" +
    x.result;
}
function toggle(key, store, list) {
  list.value = list.value.includes(key)
    ? list.value.filter((k) => k !== key)
    : [key, ...list.value];
  localStorage[store] = JSON.stringify(list.value);
}
function mark() {
  toggle(ownKey(current.value), "myMatches", mine);
}
function star() {
  toggle(current.value.key, "sceneStars", saved);
}
function seed(c) {
  const right = c?.other || (props.who === "Luke" ? "Ryu" : "Luke");
  s.value.config = plan(
    props.who,
    right,
    c?.d,
    c && !c.hidden ? c.cmd : undefined,
  );
  if (c) s.value.config.players[1].cmd = "站立";
  s.value.source = c;
}
watch(
  () => props.page,
  (p) => {
    if (p === 7 && !s.value.config) seed(null);
  },
  { immediate: true },
);
function record(c, detail) {
  const title = detail
    ? detail.split(" · ")[0]
    : (c.hidden ? "出手前" : c.cmd) + " · " + (db.fighters[c.other] || c.other);
  const link = {
    who: c ? props.who : s.value.config.players[0].who,
    c,
    config: detail ? s.value.config : null,
  };
  emit("note", {
    c: detail ? s.value.config.players[0].who : props.who,
    tag: c?.rush ? "起攻" : "立回",
    title,
    body:
      [
        c
          ? c.id +
            " · 第 " +
            (c.r + 1) +
            " 局 · " +
            (c.side + 1) +
            "P · " +
            c.frame +
            "F · 横距 " +
            c.d
          : "",
        detail,
      ]
        .filter(Boolean)
        .join("\n") + "\n",
    link: JSON.parse(JSON.stringify(link)),
  });
}
const listFor = (k, title) => [
  ["", title],
  ...[...new Set(pool.value.map((x) => x[k]))]
    .sort()
    .map((x) => [x, db.fighters[x] || x]),
];
const scenes = computed(() =>
  items.value.map((x) => [
    x.key,
    x.id +
      " · R" +
      (x.r + 1) +
      " · " +
      x.t +
      "F · " +
      (db.fighters[x.other] || x.other),
  ]),
);
function restore() {
  const c = s.value.source;
  read("全部", "", c.key);
  s.value.mine = false;
  s.value.mode = c.whole ? "整局" : c.hidden ? "预判" : "原局";
  s.value.frame = c.frame;
}
</script>
<template>
  <section class="desk">
    <p v-if="error">{{ error }}</p>
    <p v-else-if="!data">读取本机样本…</p>
    <template v-else>
      <template v-if="page === 5">
        <div class="heading">
          <h2>今日复盘</h2>
          <button
            @click="
              s.mine = !s.mine;
              select();
            "
          >
            {{ s.mine ? "只看我的" : "全部样本" }} <UiIcon name="Repeat2" />
          </button>
        </div>
        <template v-if="home">
          <div class="hero">
            <span>{{ count(pool) }} 场 · {{ pool.length }} 次地面出手</span>
            <h2>
              {{
                home.title === "对手后移"
                  ? "对手后退时，哪一招够得着？"
                  : home.title
              }}
            </h2>
            <p v-if="home.title === '对手后移'">
              {{ home.n }} 次立回出手前对手在后移，其中
              {{ home.rows.filter((x) => x.result === "未见硬直").length }}
              次在观察窗口内未见新硬直。
            </p>
            <p v-else>
              从 {{ home.n }} 段记录中挑两次相近距离的出手，看看后续有何不同。
            </p>
            <button class="primary" @click="read(home.title)">
              从出手前看起 <UiIcon name="ArrowRight" />
            </button>
          </div>
          <div class="plate" v-if="example">
            <b>差几步能碰到？</b>
            <p>
              {{ example.cmd }} 对
              {{ db.fighters[example.other] || example.other }} · 出手前横距
              {{ example.d }}。这次未见新硬直。比较对手原地不动和后走 6F
              两种情况。
            </p>
            <button class="between link" @click="study(example)">
              {{ example.id }} · 第 {{ example.r + 1 }} 局 · {{ example.t }}F
              <UiIcon name="ArrowRight" />
            </button>
          </div>
          <div class="heading">
            <h2>按局面回看</h2>
            <button @click="read('收藏')"><UiIcon name="Star" /> 已收藏</button>
          </div>
          <div class="plate" v-for="g in groups">
            <button class="between" @click="read(g.title)">
              <b>{{ g.title }}</b><span
                >{{ g.n }} 段 <UiIcon name="ArrowRight"
              /></span>
            </button>
            <div class="meter">
              <i :style="{ width: (100 * g.n) / pool.length + '%' }" />
            </div>
            <div class="between">
              <small>最多使用 {{ g.top[0] }} · {{ g.top[1] }} 次</small
              ><button class="link" @click="read(g.title, g.top[0])">
                只看 {{ g.top[0] }}
              </button>
            </div>
          </div>
          <details>
            <summary>这些数字怎么算？</summary>
            <p>
              SFStats 离线样本。取地面普通技，前 6
              帧双方处于基础移动或待机，或己方紧接动作 #740。后移按出手前第 12
              帧到前 1 帧的对手净位移。观察至动作结束边界或最多 24
              帧，按双方首次新增硬直分类，不推断因果。各专题有重叠。
            </p>
          </details>
        </template>
        <p v-else>该范围没有可读片段。可以在录像页标记本人对局，或切换角色。</p>
        <p>
          样本身份未知。在录像页按回放和选手侧标记本人后，点右上角切换统计范围。
        </p>
      </template>
      <template v-if="page === 6">
        <div class="heading">
          <h2>实战阅读</h2>
          <button
            @click="
              s.mine = !s.mine;
              read();
            "
          >
            {{ s.mine ? "只看我的" : "全部样本" }} <UiIcon name="Repeat2" />
          </button>
        </div>
        <div class="filters">
          <LabList
            title="专题"
            v-model="s.topic"
            :items="Object.keys(topics).map((k) => [k, k])"
            @update:modelValue="select()"
          /><LabList
            title="招式"
            :items="listFor('cmd', '全部招式')"
            v-model="s.cmd"
            @update:modelValue="select()"
          /><LabList
            title="对手"
            :items="listFor('other', '全部对手')"
            v-model="s.other"
            @update:modelValue="select()"
          />
        </div>
        <div class="chips">
          <button
            v-for="m in ['预判', '原局', '整局', '盲测']"
            :class="{ chosen: s.mode === m }"
            @click="
              if (s.mode !== m) s.frame = null;
              s.mode = m;
              if (m === '盲测') {
                s.topic = '全部';
                s.cmd = '';
                s.other = '';
                select(pool[Math.floor(Math.random() * pool.length)]);
              }
            "
          >
            {{ m }}
          </button>
        </div>
        <template v-if="current">
          <LabList
            title="定位片段"
            :modelValue="current.key"
            :items="scenes"
            @update:modelValue="(k) => select(items.find((x) => x.key === k))"
          />
          <div class="between">
            <button
              @click="select(items[(pos + items.length - 1) % items.length])"
            >
              上一段</button
            ><span>{{ pos + 1 }} / {{ items.length }}</span
            ><button @click="select(items[(pos + 1) % items.length])">
              下一段</button
            ><button class="link" aria-label="收藏片段" @click="star">
              <UiIcon name="Star" :solid="saved.includes(current.key)" />
            </button>
          </div>
          <Reader
            :key="current.key + s.mode"
            :clip="current"
            :actors="data.actors"
            :session="s"
            :who="who"
            :similar="!!similar"
            :experiments="experiments"
            @experiment="experiment"
            @compare="compare"
            @sandbox="
              (c) => {
                seed(c);
                emit('go', 7);
              }
            "
            @record="(c) => record(c)"
          />
          <button class="link" @click="mark">
            {{
              mine.includes(ownKey(current))
                ? "取消本人标记"
                : "标记这场 " + (current.side + 1) + "P 为本人"
            }}
          </button>
        </template>
        <p v-else>
          当前筛选下暂无片段。<button
            class="link"
            @click="
              s.mine = false;
              read();
            "
          >
            查看全部
          </button>
        </p>
      </template>
      <Spar
        v-if="page === 7 && s.config"
        :config="s.config"
        :source="s.source"
        :data="data.spar"
        :shapes="data.shapes"
        @read="restore"
        @reset="seed(null)"
        @record="(text) => record(s.source, text)"
      />
    </template>
  </section>
</template>
<style>
.desk {
  font-size: 14px;
}
.desk p,
.desk small {
  color: var(--sub);
  line-height: 1.7;
  font-size: 13px;
}
.desk .plate,
.desk .hero {
  background: #211b2b;
  border: 1px solid #393045;
  padding: 11px 13px;
  margin: 9px 0;
  border-radius: 15px;
}
.desk .hero {
  background:
    radial-gradient(ellipse at 98% 0%, #664973, transparent 66%),
    linear-gradient(145deg, #322642, #251f32);
  padding: 20px;
}
.desk .hero h2 {
  font-size: 21px;
  margin: 13px 0 6px;
}
.desk .hero span,
.desk .link,
.desk summary {
  color: var(--gold);
}
.desk .hero p {
  color: #e0d7eb;
}
.desk .primary {
  width: auto;
  margin: 0;
  min-height: 42px;
  font-size: 14px;
  background: var(--gold);
  color: #291c17;
  font-weight: 700;
  border-radius: 10px;
  padding: 0 14px;
}
.desk .between,
.desk .duo,
.desk .filters {
  display: flex;
  align-items: center;
  gap: 6px;
  justify-content: space-between;
  width: 100%;
  min-width: 0;
}
.desk .duo > *,
.desk .filters > * {
  min-width: 0;
  flex: 1;
}
.desk .filters > :first-child {
  flex: 1.22;
}
.desk .mint {
  color: #63e2da;
}
.desk .purple {
  color: #c6a4fc;
}
.desk .meter {
  height: 4px;
  background: #42394c;
  border-radius: 5px;
  overflow: hidden;
  margin: 2px 5px;
}
.desk .meter i {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #bc99ed, #ffbd86);
}
.desk .plot {
  width: 100%;
  display: block;
  background: #15121e;
  border-radius: 10px;
  margin: 7px 0;
}
.desk input[type="range"] {
  width: 100%;
  min-width: 0;
  flex: 1;
  appearance: auto;
  -webkit-appearance: auto;
  color-scheme: dark;
  background: transparent;
  accent-color: var(--gold);
  height: 30px;
  margin: 0;
}
.desk input[type="number"] {
  width: 60px;
  color: inherit;
  border: 1px solid var(--border);
  background: #17121f;
  border-radius: 6px;
  padding: 7px;
}
.desk summary {
  padding: 9px 0;
  font-size: 13px;
}
.desk .full {
  width: 100%;
}
.desk .trigger {
  font-size: 13px;
  padding: 0 5px;
  gap: 2px;
}
</style>
