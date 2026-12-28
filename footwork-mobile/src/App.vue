<script setup>
import { card } from "./roster.js";
import UiIcon from "./UiIcon.vue";
import lucideLicense from "./Lucide.txt?raw";
import license from "./FAT.txt?raw";
import { ref, computed, watch, onMounted, onUnmounted } from "vue";
import Picker from "./Picker.vue";
import { parseRoute, routeCode } from "./combo.js";

import {lastSession} from "./practiceProgress.js";
import ComboTrials from "./ComboTrials.vue";
import ComboPractice from "./ComboPractice.vue";
import Desk from "./Desk.vue";
import MoveFilm from "./MoveFilm.vue";
import Trace from "./Trace.vue";
const legacy = ref(false);
import Lab from "./Lab.vue";
const free = ref(false),
  labMove = ref(null);
import Training from "./Training.vue";
import db from "./library.json";
import "./book.css";
const training = ref(null);
const tabs = ["首页", "练习", "沙盘", "资料", "我的"];
const pages = [5, 6, 7, 0, 4];
const icons = [
  "House",
  "Dumbbell",
  "SlidersHorizontal",
  "BookOpen",
  "UserRound",
];
function session() {
  return { config: null };
}
const desk = ref(session());
function switchSession() {
  desk.value = session();
}
function record(note) {
  edit();
  Object.assign(draft.value, note);
}
function reopen(link) {
  who.value = link.who;
  localStorage.fighter = who.value;
  desk.value = { config: JSON.parse(JSON.stringify(link.config)) };
  go(7);
}
const requestedDrill = ref("");
const requestedId=ref("");
const lastPractice=ref(lastSession(localStorage));
const challenges = ref(true);
function practice(c, text, id="") {
  who.value = c;
  localStorage.fighter = c;
  switchSession();
  go(6);
  requestedDrill.value = text;
  requestedId.value=id;
}
const stages = [
  "立回",
  "起攻",
  "压制",
  "连段",
  "压起身",
  "防守",
  "训练",
  "资料",
];
const startFilm = db.frames.find((f) =>
  f.clips?.some((v) => location.hash === "#film/" + v.file),
);
labMove.value = startFilm || null;
const tab = ref(startFilm ? 3 : 5),
  who = ref(startFilm?.c || localStorage.fighter || "Ingrid"),
  term = ref(""),
  filter = ref("全部"),
  order = ref("默认"),
  limit = ref(30);
const stars = ref(JSON.parse(localStorage.stars || "[]")),
  personal = ref(JSON.parse(localStorage.personal || "[]"));
const modal = ref(""),
  item = ref(null),
  draft = ref({}),
  picker = ref(null),
  formError = ref(""),
  showLicense = ref(false),
  remove = ref(false);
const practiceRoute = computed(() => {
  const x = item.value;
  if (!x || !isCombo(x)) return "";
  try {
    return routeCode(parseRoute(
      x.cmd,
      db.frames.filter((f) => f.c === x.c),
    ));
  } catch {
    return "";
  }
});
const fighter = computed(() => db.fighters[who.value]);
const plus = (v) => (typeof v === "number" && v > 0 ? "+" + v : (v ?? "—"));
const tint = (v) =>
  typeof v === "number" ? (v > 0 ? "adv" : v < 0 ? "dis" : "") : "";
const all = computed(() => [
  ...personal.value,
  ...db.notes,
  ...db.combos,
  ...db.frames,
]);
const isFrame = (x) => !!x.name && !!x.cmd;
const isCombo = (x) => !!x.cmd && !isFrame(x);
const saved = (x) => stars.value.includes(x.id);
function favorite(x) {
  stars.value = saved(x)
    ? stars.value.filter((id) => id !== x.id)
    : [x.id, ...stars.value];
  localStorage.stars = JSON.stringify(stars.value);
}
const base = computed(() => {
  if (tab.value === 4)
    return [...personal.value, ...all.value.filter((x) => saved(x) && !x.own)];
  const rows =
    tab.value === 0
      ? [...personal.value.filter((x) => !x.cmd), ...db.notes]
      : tab.value === 1
        ? [...personal.value.filter(isCombo), ...db.combos]
        : db.frames;
  return rows.filter((x) => x.c === "*" || x.c === who.value);
});
const chips = computed(() => [
  "全部",
  ...(tab.value === 4
    ? ["我记录的", "收藏", "焚诀", "连段", "帧表"]
    : tab.value === 0
      ? stages.filter((t) => base.value.some((x) => x.tag === t))
      : tab.value === 1
        ? ["不耗绿", "无气", ...new Set(base.value.map((x) => x.tag))]
        : [
            ...(base.value.some((x) => x.clips) ? ["判定实录"] : []),
            "被防有利",
            "4帧",
            ...new Set(base.value.map((x) => x.tag)),
          ]),
]);
const clean = (s) => s.toUpperCase().replace(/[\s.]/g, "");
function index(x) {
  const words = [
    isCombo(x) ? starter(x) : "",
    x.clips?.map((v) => v.input + " " + v.variant).join(" "),
    x.title,
    x.body,
    x.cmd,
    x.name,
    x.cn,
    x.detail,
    x.input,
    x.modern,
    x.group,
    x.tag,
    x.src,
    db.fighters[x.c],
  ].join(" ");
  let codes = words.replaceAll("中足", "下中脚");
  for (const [key, val] of Object.entries(
    x.c === "Ingrid" ? { ...db.aliases, ...db.ingrid } : db.aliases,
  ))
    codes = codes.replaceAll(val, key);
  return clean(words + codes);
}
const cached = new WeakMap();
function match(x) {
  const f = filter.value;
  if (f !== "全部") {
    const check =
      tab.value === 4
        ? {
            我记录的: x.own,
            收藏: saved(x),
            焚诀: !x.cmd,
            连段: isCombo(x),
            帧表: isFrame(x),
          }
        : {
            不耗绿: String(x.drive) === "0",
            无气: String(x.sa) === "0",
            判定实录: !!x.clips,
            被防有利: Number(x.block) > 0,
            "4帧": Number(x.start) === 4,
          };
    if (!(f in check ? check[f] : x.tag === f)) return false;
  }
  if (!term.value.trim()) return true;
  if (!cached.has(x)) cached.set(x, index(x));
  return term.value
    .trim()
    .split(/\s+/)
    .every((s) => {
      const q = clean(s.replaceAll("中足", "下中脚")),
        line = cached.get(x);
      if (!q) return false;
      if (line.includes(q)) return true;
      const aliases =
        x.c === "Ingrid" ? { ...db.aliases, ...db.ingrid } : db.aliases;
      return Object.entries(aliases).some(
        ([k, v]) => v.includes(q) && line.includes(k),
      );
    });
}
const results = computed(() => {
  const a = base.value.filter(match);
  if (order.value === "伤害高")
    a.sort((x, y) => (parseInt(y.damage) || 0) - (parseInt(x.damage) || 0));
  if (order.value === "发生快")
    a.sort((x, y) => (parseInt(x.start) || 999) - (parseInt(y.start) || 999));
  if (order.value === "被防优")
    a.sort((x, y) => parseFloat(y.block ?? -999) - parseFloat(x.block ?? -999));
  return a;
});
watch([filter, term, order], () => {
  limit.value = 30;
});
function go(i, q = "") {
  requestedDrill.value = "";
  requestedId.value="";
  if(i===5)lastPractice.value=lastSession(localStorage);
  challenges.value = !q;
  if (location.hash.startsWith("#film/"))
    history.replaceState(null, "", location.pathname + location.search);
  free.value = false;
  legacy.value = false;
  labMove.value = null;
  tab.value = i;
  term.value = q;
  filter.value = "全部";
  order.value = "默认";
  limit.value = 30;
  modal.value = "";
  window.scrollTo(0, 0);
}
function openCharacters(inForm = false) {
  picker.value = {
    mode: "characters",
    title: inForm ? "记录所属角色" : "切换角色",
    initial: inForm ? draft.value.c : who.value,
    inForm,
  };
}
function sortBy() {
  picker.value = {
    title: "排序方式",
    initial: order.value,
    mode: "sort",
    options:
      tab.value === 1 ? ["默认", "伤害高"] : ["默认", "发生快", "被防优"],
  };
}
function choose(c) {
  const pick = picker.value;
  picker.value = null;
  if (pick.mode === "sort") {
    order.value = c;
    return;
  }
  if (pick.mode === "stage") {
    draft.value.tag = c;
    formError.value = "";
    return;
  }
  if (pick.inForm) {
    draft.value.c = c;
    return;
  }
  who.value = c;
  localStorage.fighter = c;

  desk.value = session();
  go(tab.value);
}
function show(x) {
  item.value = x;
  modal.value = "detail";
}
function related(i, q) {
  if (item.value.c !== "*") {
    if (who.value !== item.value.c) desk.value = session();
    who.value = item.value.c;
    localStorage.fighter = who.value;
  }
  go(i, q);
}
function starter(x) {
  const first = x.cmd
    .split(/ → | × |,|>|→/)[0]
    .trim()
    .replace(/\s*\(.*?\)$/, "");
  if (/^[LMH][PK]$/.test(first)) return "5" + first;
  return first;
}
function edit(x) {
  remove.value = false;
  formError.value = "";
  draft.value = x
    ? { ...x }
    : {
        id: "u/" + Date.now(),
        own: true,
        src: "我的记录",
        c: who.value,
        tag:
          tab.value === 1
            ? "连段"
            : stages.includes(filter.value)
              ? filter.value
              : "立回",
        title: "",
        body: "",
        cmd: "",
        damage: "",
      };
  modal.value = "edit";
}
function persist(del = false) {
  let d = { ...draft.value };
  if (!del) {
    if (d.tag === "连段") {
      d.title = "";
      if (!d.cmd.trim()) {
        formError.value = "请填写连段指令";
        return;
      }
      d.detail = d.body;
      d.tag = "自录";
    } else {
      if (!d.title.trim()) {
        formError.value = "请填写发现标题";
        return;
      }
      d.cmd = "";
      delete d.detail;
    }
  }
  const rest = personal.value.filter((x) => x.id !== d.id);
  personal.value = del ? rest : [d, ...rest];
  localStorage.personal = JSON.stringify(personal.value);
  if (del && saved(d)) favorite(d);
  if (!del && d.c !== "*") {
    if (who.value !== d.c) desk.value = session();
    who.value = d.c;
    localStorage.fighter = d.c;
  }
  go(del ? 4 : d.cmd ? 1 : 0);
  if (!del && d.cmd) challenges.value = false;
}
watch([modal, picker], ([m, p]) => {
  document.body.style.overflow = m || p ? "hidden" : "";
  if (m !== "info") showLicense.value = false;
});
function back(e) {
  if (picker.value) {
    e.preventDefault();
    picker.value = null;
    return;
  }
  if (modal.value) {
    e.preventDefault();
    modal.value = "";
  }
}
onMounted(() => {
  window.addEventListener("keydown", escape);
  window.fenBack = () => {
    const dialog = document.querySelector("dialog[open]");
    if (dialog) {
      dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
      return true;
    }
    if (picker.value) {
      picker.value = null;
      return true;
    }
    if (document.querySelector(".overlay")) {
      document.querySelector(".overlay").click();
      return true;
    }
    if (tab.value === 3 && training.value?.back()) return true;
    if (tab.value === 3 && free.value) {
      free.value = false;
      return true;
    }
    if (tab.value === 3 && legacy.value) {
      legacy.value = false;
      return true;
    }
    if (modal.value) {
      modal.value = "";
      return true;
    }
    if (term.value || filter.value !== "全部") {
      go(tab.value);
      return true;
    }
    if (document.querySelector(".pickerLayer")) {
      document.querySelector(".pickerLayer").click();
      return true;
    }
    if (tab.value !== 5) {
      go(5);
      return true;
    }
    return false;
  };
});
function escape(e) {
  if (e.key === "Escape") back(e);
}
onUnmounted(() => window.removeEventListener("keydown", escape));
</script>
<template>
  <div class="book" :class="{ practiceBook: tab === 6 }" v-show="tab !== 3">
    <div class="mast">
      <div class="logo">
        <img src="/ingrid.png" alt="" />
        <div><b>街霸练习</b><small>COMBO LAB</small></div>
      </div>
      <button class="switch" v-if="tab !== 4" @click="openCharacters()">
        <img v-if="tab === 6" :src="card(who, true)" alt="" draggable="false" />
        <span>{{ fighter }} <UiIcon name="ChevronDown" /></span>
      </button>
      <button v-else @click="modal = 'info'">
        资料来源 <UiIcon name="ArrowUpRight" />
      </button>
    </div>
    <button
      v-if="tab === 5 && db.frames.some((f) => f.c === who && f.clips)"
      class="film-link"
      @click="go(3)"
    >
      <UiIcon name="Clapperboard" /> {{ fighter }} · 判定实录
      <UiIcon name="ArrowRight" />
    </button>
    <section v-if="tab === 5" class="practiceHome">
      <small>COMBO LAB　 /　60 FPS</small>
      <h2>连段输入练习</h2>
      <p>跟着帧条练取消和目押，检查每一次输入的时机。</p>
      <template v-if="lastPractice && db.fighters[lastPractice.who]">
        <p>上次练习 · {{db.fighters[lastPractice.who]}} · {{lastPractice.title}} · {{lastPractice.index+1}}/{{lastPractice.total}}</p>
        <button @click="practice(lastPractice.who,'')"><UiIcon name="Dumbbell" /> 继续练习</button>
      </template>
      <button v-if="lastPractice?.who!==who" @click="go(6)">
        <UiIcon name="Dumbbell" /> {{ fighter }} · 开始练习
      </button>
    </section>
    <ComboPractice
      v-else-if="tab === 6"
      :who="who"
      :key="who"
      :initial="requestedDrill"
      :initial-id="requestedId"
      @trials="go(1)"
      :blocked="!!picker || !!modal"
    />
    <Desk
      v-else-if="tab === 7"
      :key="who"
      :session="desk"
      :who="who"
      @note="record"
    />
    <template v-else-if="tab !== 3">
      <div class="chips" v-if="tab !== 4">
        <button
          v-for="(v, i) in ['焚诀', '连段', '帧表', '逐帧实测']"
          :class="{ chosen: tab === i }"
          @click="go(i)"
        >
          {{ v }}
        </button>
      </div>
      <div class="heading">
        <h2>{{ ["实战焚诀", "连段库", "招式帧表", "", "记录与收藏"][tab] }}</h2>
        <button v-if="tab !== 2" @click="edit()">
          <UiIcon name="Plus" /> {{ tab === 1 ? "记连段" : "记发现" }}
        </button>
        <button v-else class="sortTrigger" @click="sortBy">
          {{ order === "默认" ? "默认排序" : order }}
          <UiIcon name="ChevronDown" />
        </button>
      </div>
      <div v-if="tab === 1" class="sources">
        <button :aria-pressed="challenges" @click="go(1)">连段挑战</button>
        <button :aria-pressed="!challenges" @click="challenges = false">参考与自录</button>
      </div>
      <ComboTrials v-if="tab === 1 && challenges" :key="who" :who="who" @practice="(code,id)=>practice(who,code,id)" />
      <template v-else>
      <div class="lookup">
        <UiIcon name="Search" />
        <input
          type="text"
          enterkeyhint="search"
          autocomplete="off"
          v-model="term"
          :placeholder="
            tab === 0
              ? '搜索走位、骗拆、+38…'
              : tab === 4
                ? '搜索所有角色的记录和收藏'
                : '搜招式、指令，如 5HK、下中脚'
          "
        />
        <button
          v-if="term"
          class="clearField"
          aria-label="清除关键词"
          @click="term = ''"
        >
          <UiIcon name="X" />
        </button>
      </div>
      <div class="chips" :key="tab + who">
        <button
          v-for="s in chips"
          :class="{ chosen: filter === s }"
          @click="filter = s"
        >
          {{ s }}
        </button>
      </div>
      <div class="count">
        <span
          >{{ tab === 4 ? "全部角色" : fighter }} ·
          {{ results.length }} 条</span
        >
        <button v-if="tab === 1" class="sortTrigger" @click="sortBy">
          {{ order === "默认" ? "默认排序" : order }}
          <UiIcon name="ChevronDown" />
        </button>
        <button v-else @click="modal = 'info'">数据说明 ⓘ</button>
      </div>
      <p class="caution" v-if="tab === 1 && who === 'Ingrid'">
        排位实录可能缺招。× 表示取消，→ 表示衔接。
      </p>
      <div v-if="tab === 2" class="grid labels">
        <span>指令 / 招式</span><span>发生</span><span>命中</span
        ><span>被防</span><span></span>
      </div>
      <div v-for="x in results.slice(0, limit)" :key="x.id" class="entry">
        <button class="entrybody" @click="show(x)">
          <div v-if="isFrame(x)" class="grid">
            <div>
              <strong
                >{{ x.cmd }}
                <UiIcon v-if="x.clips" name="Play" :size="13" /></strong
              ><small>{{ x.cn || x.name }} {{ x.group }}</small>
            </div>
            <b>{{ x.start ?? "—" }}</b><b :class="tint(x.hit)">{{
              plus(x.hit)
            }}</b
            ><b :class="tint(x.block)">{{ plus(x.block) }}</b>
          </div>
          <template v-else-if="x.cmd">
            <div class="meta">
              <span
                >{{ tab === 4 ? db.fighters[x.c] + " · " : ""
                }}{{ x.tag }}</span
              ><b>{{ x.damage || "—" }} 伤害</b>
            </div>
            <strong>{{ x.cmd }}</strong><small
              >{{
                x.drive != null
                  ? "斗气 " + x.drive + "　SA " + x.sa + "　"
                  : ""
              }}{{ x.detail }}</small
            ></template
          >
          <template v-else
            ><div class="meta">
              <span>{{ x.tag }}</span>{{
                tab === 4 ? db.fighters[x.c] || "通用" : x.src
              }}
            </div>
            <strong>{{ x.title }}</strong><small>{{ x.body }}</small></template
          >
        </button>
        <button
          class="star"
          :class="{ gold: saved(x) }"
          @click="favorite(x)"
          :aria-label="saved(x) ? '取消收藏' : '收藏'"
        >
          <UiIcon name="Star" :size="21" :solid="saved(x)" />
        </button>
      </div>
      <p v-if="who === 'Tifa' && [1, 2].includes(tab) && !base.length">
        当前离线快照尚未收录蒂法的{{
          tab === 1 ? "连段，可点「记连段」自行记录。" : "帧表。"
        }}
      </p>
      <p v-else-if="!results.length">
        {{
          tab === 4
            ? "点击星标收藏，或用「记发现」写下今天的收获。"
            : "没有匹配项，试试换个关键词或筛选条件。"
        }}
      </p>
      <button class="wide" v-if="limit < results.length" @click="limit += 30">
        再看 30 条 <UiIcon name="ArrowDown" />
      </button>
      <footer>FAT · GPL-3.0　/　离线快照，未核对当前补丁</footer>
      </template>
    </template>
  </div>
  <div
    class="drills"
    :class="{ expanded: !free && !legacy }"
    v-show="tab === 3"
  >
    <button v-if="tab === 3 && !free && !legacy" @click="go(0)">
      <UiIcon name="ArrowLeft" /> 返回资料
    </button>
    <Trace
      v-if="tab === 3 && !free && !legacy"
      :key="who"
      :who="who"
      :initial="labMove"
      @pick="openCharacters()"
      @legacy="legacy = true"
    />
    <button v-if="tab === 3 && legacy && !free" @click="legacy = false">
      <UiIcon name="ArrowLeft" /> 返回逐帧实测
    </button>
    <Lab
      v-if="tab === 3 && !free && legacy"
      :key="who"
      :who="who"
      :initial="labMove"
      @pick="openCharacters()"
      @free="free = true"
    />
    <template v-if="tab === 3 && free"
      ><button @click="free = false">
        <UiIcon name="ArrowLeft" /> 角色实验室</button
      ><Training ref="training"
    /></template>
  </div>
  <nav>
    <button
      v-for="(name, i) in tabs"
      @click="go(pages[i])"
      :class="{ gold: tab === pages[i] || (i === 3 && tab < 4) }"
    >
      <UiIcon :name="icons[i]" :size="21" />{{ name }}
    </button>
  </nav>
  <div class="veil" v-if="modal" @click.self="modal = ''">
    <section class="panel" :key="modal" role="dialog">
      <div class="paneltop">
        <b>{{
          {
            detail: db.fighters[item?.c] || "通用",
            edit: "实战记录",
            info: "数据与记号",
          }[modal]
        }}</b><button @click="modal = ''">关闭 <UiIcon name="X" /></button>
      </div>
      <template v-if="modal === 'detail'">
        <div class="meta">{{ item.tag }}　{{ item.src }}</div>
        <h2>{{ item.title || item.cmd }}</h2>
        <template v-if="isFrame(item)">
          <MoveFilm v-if="item.clips" :key="item.id" :move="item" />
          <small v-else>这招暂无本地动图。</small>
          <button
            class="switch"
            @click="
              if (who !== item.c) switchSession();
              who = item.c;
              go(3);
              labMove = item;
            "
          >
            {{ item.clips ? "浏览全部判定实录" : "查看采集数据" }}
            <UiIcon name="ArrowRight" />
          </button>
          <p>{{ item.cn }} {{ item.name }} {{ item.group }}</p>
          <small v-if="item.clips">{{
            item.src === "sf6-moves" ? "此版本暂无独立帧表" : "帧表 · FAT"
          }}</small>
          <div v-if="item.src !== 'sf6-moves'" class="stats">
            <div
              v-for="(v, k) in {
                发生: item.start,
                持续: item.active,
                收招: item.end,
                命中: plus(item.hit),
                被防: plus(item.block),
                惩罚康: plus(item.pc),
                伤害: item.dmg,
                总帧: item.total,
                取消: item.cancel?.join?.(' / '),
              }"
            >
              <small>{{ k }}</small>{{ v ?? "—" }}
            </div>
          </div>
          <p
            v-if="
              item.c === 'Ingrid' &&
              /^[25][LMH][PK]$/.test(item.cmd) &&
              typeof item.block === 'number'
            "
          >
            绿冲被防约 {{ plus(item.block + 4) }}　·　常规接触按 +4 估算
          </p>
          <p v-if="item.modern">现代指令　{{ item.modern }}</p>
          <button class="wide" @click="related(1, item.cmd.split(' ')[0])">
            查相关连段 <UiIcon name="ArrowRight" />
          </button>
          <p v-for="line in [].concat(item.note || [])">{{ line }}</p>
        </template>
        <template v-else-if="item.cmd">
          <p>
            伤害 {{ item.damage || "—" }}　<span v-if="item.drive != null"
              >斗气 {{ item.drive }}　SA {{ item.sa }}</span
            >
          </p>
          <p>{{ item.detail }}</p>
          <p v-if="item.input">原记号　{{ item.input }}</p>
          <p v-if="item.tag === '排位实录'">
            实录可能漏掉绿冲或夹带移动。† 表示强度存疑，# 表示未识别动作。
          </p>
          <button
            v-if="practiceRoute"
            class="wide"
            @click="practice(item.c, practiceRoute)"
          >
            <UiIcon name="Dumbbell" /> 练习这套连段
          </button>
          <button class="wide" @click="related(2, starter(item))">
            查起手帧表 <UiIcon name="ArrowRight" /></button
        ></template>
        <p v-else class="prose">{{ item.body }}</p>
        <div class="actions" v-if="item.link?.config">
          <button @click="reopen(item.link)">恢复实验</button>
        </div>
        <button
          v-if="isFrame(item)"
          class="wide"
          @click="related(0, item.cmd.split(' ')[0])"
        >
          查实战笔记 <UiIcon name="ArrowRight" />
        </button>
        <div class="actions">
          <button @click="favorite(item)">
            <UiIcon name="Star" :solid="saved(item)" />
            {{ saved(item) ? "已收藏" : "收藏" }}
          </button>
          <button
            v-if="item.own"
            @click="edit({ ...item, tag: item.cmd ? '连段' : item.tag })"
          >
            编辑
          </button>
          <button
            v-else
            @click="
              edit();
              draft.tag = '立回';
              draft.c = item.c === '*' ? who : item.c;
              draft.body = (item.cmd || item.title) + '\n';
            "
          >
            <UiIcon name="Plus" /> 记发现
          </button>
        </div>
      </template>
      <form novalidate v-if="modal === 'edit'" @submit.prevent="persist()">
        <button class="pickField" type="button" @click="openCharacters(true)">
          角色 <b>{{ db.fighters[draft.c] }} <UiIcon name="ChevronDown" /></b>
        </button>
        <button
          class="pickField"
          type="button"
          @click="
            picker = {
              title: '记录分类',
              mode: 'stage',
              initial: draft.tag,
              options: stages,
            }
          "
        >
          分类 <b>{{ draft.tag }} <UiIcon name="ChevronDown" /></b>
        </button>
        <template v-if="draft.tag === '连段'"
          ><input
            required
            v-model.trim="draft.cmd"
            placeholder="输入连段，如 5HK → 5MP → MK" /><input
            v-model="draft.damage"
            placeholder="伤害（可选）"
        /></template>
        <input
          v-else
          required
          v-model.trim="draft.title"
          placeholder="这次发现了什么？"
        />
        <textarea
          rows="5"
          v-model="draft.body"
          placeholder="什么距离？对方做了什么？下次试什么？"
        ></textarea>
        <p role="alert" v-if="formError">{{ formError }}</p>
        <button class="wide" type="submit">保存到本机</button>
        <button
          v-if="personal.some((x) => x.id === draft.id)"
          type="button"
          @click="remove ? persist(true) : (remove = true)"
        >
          {{ remove ? "确认删除此条？" : "删除记录" }}
        </button>
      </form>
      <template v-if="modal === 'info'"
        ><h2>街霸练习 · 1.8.0</h2>
        <p>
          英格丽德头像取自 CAPCOM《Street Fighter 6》官方 Steam 公告
          520870654839357869。拳脚、方向及现代操作图标取自 CAPCOM 官网指令表。©
          CAPCOM。本应用为个人训练手册。
        </p>
        <p>
          判定动图来自 LoweKeyFlexin/sf6-moves 和 Fight Data Arena（标注来源为
          Ultimate Frame Data）。©
          CAPCOM。仅供非商业学习。片段帧号不代表招式发生或总帧。
        </p>
        <p>经典操作连段挑战按 Street Fighter 6 Command and Combo List 与玩家通关演示整理。关卡进度由本机手动记录。</p>
        <p>
          帧表和参考连段来自 D4RKONION/FAT，GPL-3.0。仓库快照 2026-12-22，版本
          {{
            db.source.revision.slice(0, 10)
          }}。尚未在当前游戏版本核验。角色中文名用于检索，以英文名为准。
        </p>
        <p>
          帧差从出招方看。正数有利，负数不利，—
          表示没有数据。持续栏的括号可表示多段间隔。取消记号 sp 必杀、su
          超必杀、tc 目标连段、ch 连打。
        </p>
        <p>
          经典记号按朝右方向。2 下、5 站、6 前、4 后、8 跳，L/M/H 为轻中重，P
          拳、K 脚。FAT 连段做了部分记号转换，点开可看原文。实录来自英格丽德 91
          盘样本。逐帧实测来自训练场采集，骨架为示意。
        </p>
        <p>记录和收藏仅在本机保存，清除应用数据会丢失。</p>
        <p>
          选角卡片取自 CAPCOM 街霸 6 官网简中角色页，普通和激活图均为官方素材。©
          CAPCOM
        </p>
        <button
          @click="showLicense = !showLicense"
          :aria-expanded="showLicense"
        >
          {{ showLicense ? "收起" : "展开" }} GPL-3.0 许可全文
        </button>
        <details>
          <summary>Lucide 图标许可</summary>
          <pre>{{ lucideLicense }}</pre>
        </details>
        <pre v-if="showLicense">{{ license }}</pre>
      </template>
    </section>
  </div>
  <Picker
    v-if="picker"
    v-bind="picker"
    :names="db.fighters"
    @close="picker = null"
    @choose="choose"
  />
</template>
