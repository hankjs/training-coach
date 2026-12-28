<script setup>
import UiIcon from "./UiIcon.vue";
import { ref, shallowRef, computed, onUnmounted, watch } from "vue";
import LabList from "./LabList.vue";
import FigureLayer from "./FigureLayer.vue";
import Body from "./Body.vue";
import db from "./library.json";
import { state, actions, normalize, measure, pokesFor, boxes } from "./lab";
const props = defineProps({ who: String, initial: Object });
defineEmits(["pick", "free"]);
const actors = shallowRef(),
  matches = shallowRef([]),
  shots = shallowRef({}),
  err = ref("");
async function load(key) {
  const res = await fetch("/lab/" + key + ".json");
  if (!res.ok) throw Error(key);
  return res.json();
}
Promise.all(["actors", "matches", "shots"].map(load))
  .then(([a, m, s]) => {
    actors.value = a;
    matches.value = m;
    shots.value = s;
    if (list.value.length) change(2);
  })
  .catch(() => (err.value = "离线资料读取失败"));
const person = computed(() => actors.value?.[props.who]);
const label = (c) => db.fighters[c] || c;
const mode = ref(0),
  style = ref("0"),
  move = ref(props.initial?.id || "f/" + props.who + "/normal/Stand HK"),
  raw = ref(""),
  motion = ref("fWalk"),
  hurt = ref(true),
  strike = ref(true);
const steps = {
  fWalk: "前走",
  bWalk: "后走",
  fDash: "前冲",
  bDash: "后撤",
  fJump: "前跳",
  bJump: "后跳",
};
const moves = computed(() => db.frames.filter((x) => x.c === props.who));
const selected = computed(() => moves.value.find((x) => x.id === move.value));
const ids = computed(() => actions(person.value, selected.value, style.value));
const pool = computed(() => person.value?.styles[style.value] || {});
const id = computed(() => raw.value || ids.value[0]);
const act = computed(() => pool.value[id.value]);
const cmd = computed(
  () =>
    normalize(person.value?.cmd[id.value]) ||
    (raw.value ? "" : selected.value?.cmd) ||
    "",
);
const stats = computed(() => person.value?.stats || {});
const walking = computed(() => motion.value.endsWith("Walk"));
const duration = computed(() =>
  walking.value ? 60 : parseInt(stats.value[motion.value]) || 0,
);
const distance = computed(() =>
  walking.value
    ? 60 * parseFloat(stats.value[motion.value])
    : parseFloat(stats.value[motion.value + "Dist"]),
);
const track = shallowRef(),
  rid = ref(""),
  round = ref(0),
  shot = ref(0),
  choice = ref(null),
  revealed = ref(false);
const list = computed(() =>
  matches.value.filter((m) => m.slice(1).includes(props.who)),
);
const scene = computed(() => list.value.find((m) => m[0] === rid.value));
const clips = computed(() => shots.value[props.who] || []);
const cut = computed(() => clips.value[shot.value]);
const replay = computed(() => mode.value >= 2);
const test = computed(() => mode.value === 3);
const range = computed(() => track.value?.rounds[round.value] || [0, 0]);
const lo = computed(() =>
  test.value && cut.value
    ? Math.max(range.value[0], cut.value[2] - 96)
    : replay.value
      ? range.value[0]
      : 0,
);
const end = computed(() => {
  if (test.value && cut.value)
    return revealed.value
      ? Math.min(range.value[1], cut.value[2] + 75)
      : cut.value[2] - 1;
  if (replay.value) return range.value[1];
  if (mode.value === 1) return duration.value;
  const a = act.value;
  const last = Math.max(0, ...(a?.strike || []).map((x) => x[1]));
  return (
    Math.max(
      1,
      last,
      a?.end > 0
        ? a.end
        : (!raw.value && Number(selected.value?.total)) ||
            Math.min(180, a?.hurt.at(-1)?.[1] || 60),
    ) - 1
  );
});
const loop = ref(false);
const t = ref(0),
  speed = ref(0.5),
  playing = ref(false);
let raf,
  prev,
  carry,
  request = 0;
function stop() {
  cancelAnimationFrame(raf);
  playing.value = false;
}
function jump(x) {
  stop();
  t.value = Math.min(end.value, Math.max(lo.value, +x));
}
function play() {
  if (playing.value) return stop();
  if (t.value >= end.value) t.value = lo.value;
  playing.value = true;
  prev = performance.now();
  carry = 0;
  function tick(now) {
    carry += Math.min(100, now - prev) * 0.06 * speed.value;
    prev = now;
    const count = Math.max(0, Math.floor(carry));
    carry -= count;
    if (loop.value && !replay.value && t.value === end.value && count > 0) {
      t.value = lo.value;
      carry = -5;
    } else t.value = Math.min(end.value, t.value + count);
    if (t.value >= end.value) {
      if (!loop.value || replay.value) return stop();
    }
    raf = requestAnimationFrame(tick);
  }
  raf = requestAnimationFrame(tick);
}
onUnmounted(() => {
  request++;
  stop();
});
function reset() {
  choice.value = null;
  revealed.value = false;
  jump(lo.value);
}
async function openMatch(key) {
  const n = ++request;
  stop();
  track.value = null;
  err.value = "";
  if (!key) return;
  rid.value = key;
  try {
    const data = await load(key);
    if (request !== n) return;
    track.value = data;
    round.value = test.value ? cut.value[1] : 0;
    reset();
    if (test.value) play();
  } catch {
    if (request === n) err.value = "该场录像读取失败";
  }
}
function change(i) {
  mode.value = i;
  request++;
  track.value = null;
  err.value = "";
  reset();
  if (i === 2) openMatch(list.value[0]?.[0]);
  if (i === 3) openMatch(cut.value?.[0]);
}
function nextShot() {
  shot.value = (shot.value + 1) % clips.value.length;
  openMatch(cut.value[0]);
}
watch([move, style], () => {
  raw.value = "";
  reset();
});
watch([raw, motion], reset);
const replayBoxes = ref(false);
const preview = computed(
  () =>
    test.value &&
    !revealed.value &&
    t.value === end.value &&
    choice.value?.when,
);
const moveItems = computed(() =>
  moves.value.map((m) => [
    m.id,
    [
      m.cmd,
      m.cn || m.name,
      m.group,
      actions(person.value, m, style.value).length ? "· 有框" : "",
    ].join(" "),
  ]),
);
const actItems = computed(() => [
  ["", "按指令匹配 " + (ids.value.join(" / ") || "· 暂无")],
  ...Object.entries(pool.value).map(([k, a]) => [
    k,
    "#" +
      k +
      " " +
      (person.value.cmd[k] || "") +
      (a.strike.some((x) => x[2]) ? " · 攻击框" : ""),
  ]),
]);
const matchItems = computed(() =>
  list.value.map(([k, a, b]) => [k, label(a) + " vs " + label(b) + " · " + k]),
);
const fighters = computed(() => {
  if (!person.value) return [];
  if (replay.value) {
    if (!track.value || !scene.value) return [];
    const pair = track.value.players.map((p) => state(p, t.value));
    if (preview.value) {
      const i = cut.value[3];
      pair[i] = { ...pair[i], id: choice.value.id, age: preview.value - 1 };
      const q = state(
        track.value.players[1 - i],
        choice.value.frozen ? t.value : t.value + preview.value,
      );
      pair[1 - i] = { ...q, hp: pair[1 - i].hp };
    }
    return pair.map((p, i) => {
      const c = scene.value[i + 1],
        profile = actors.value[c],
        code =
          normalize(profile?.cmd[p.id]) ||
          { 1: "站", 5: "蹲", 9: "前走", 13: "后走" }[p.id] ||
          "";
      return {
        ...p,
        c,
        face: p.x < pair[1 - i].x ? 1 : -1,
        act: profile?.styles[0]?.[p.id],
        cmd: code,
        walk: p.id === 9 || p.id === 13,
      };
    });
  }
  if (mode.value === 1) {
    const ratio = t.value / duration.value,
      dir = motion.value[0] === "f" ? 1 : -1;
    return [
      {
        x: dir * distance.value * ratio * 100,
        y: motion.value.endsWith("Jump") ? 125 * Math.sin(Math.PI * ratio) : 0,
        face: 1,
        age: t.value,
        walk: true,
        cmd: "",
      },
    ];
  }
  return [
    { x: 0, y: 0, face: 1, age: t.value, act: act.value, cmd: cmd.value },
  ];
});
const viewport = computed(() => {
  const ps = fighters.value;
  if (ps.length === 2) {
    const w = Math.max(500, Math.abs(ps[0].x - ps[1].x) + 235);
    return [(ps[0].x + ps[1].x - w) / 2, 28 - w * 0.53, w, w * 0.53].join(" ");
  }
  if (mode.value === 1)
    return (motion.value[0] === "f" ? "-100" : "-500") + " -290 600 318";
  const b = [...(act.value?.hurt || []), ...(act.value?.strike || [])].flatMap(
    (s) => s[2] || [],
  );
  const l = Math.min(-135, ...b.map((x) => x[0] - 15)),
    w = Math.max(
      480,
      ...b.map((x) => x[1] + 15 - l),
      ...b.map((x) => (x[3] + 48) / 0.53),
    );
  return [l, 28 - w * 0.53, w, w * 0.53].join(" ");
});
const pokes = computed(() => pokesFor(person.value, moves.value));
function attempt(m) {
  const side = cut.value[3],
    frame = cut.value[2],
    a = person.value.styles[0][actions(person.value, m, 0)[0]];
  const opponent = actors.value[scene.value[2 - side]];
  const live = measure(track.value, side, frame, a, opponent);
  const frozen = !live.when;
  const { best, when } = frozen
    ? measure(track.value, side, frame, a, opponent, true)
    : live;
  choice.value = {
    cmd: m.cmd,
    frozen,
    when,
    id: actions(person.value, m, 0)[0],
    summary: !Number.isFinite(best)
      ? "对手状态或框体不足，跳过估算"
      : (frozen ? "静止对手 · 第 " : "轨迹 · 第 ") +
        when +
        " 帧 · " +
        (best < 0
          ? "水平余量 " + (-best / 100).toFixed(2)
          : "还差 " + (best / 100).toFixed(2)),
  };
}
function reveal() {
  revealed.value = true;
  play();
}
const orig = computed(
  () =>
    normalize(
      person.value.cmd[
        track.value.players[cut.value[3]].actions.find(
          (a) => a[0] === cut.value[2],
        )?.[1]
      ],
    ) || "未标注",
);
const mannequins = computed(() =>
  fighters.value.map((p, i) => {
    const targets = [];
    for (const [l, r, bb] of p.act?.strike || []) {
      if (!bb?.length) continue;
      const b = bb.reduce((x, y) => (x[1] > y[1] ? x : y));
      for (const af of [l, r - 1]) targets.push([af, b[1], (b[2] + b[3]) / 2]);
    }
    return {
      x: p.x,
      y: p.y,
      face: p.face,
      side: i ? 0 : 1,
      state: {
        cmd: p.cmd,
        id: p.id,
        age: p.age,
        air: p.y,
        step: p.walk,
        travel: p.walk ? p.x * p.face : 0,
        hit: p.stun === "hit" ? 9 : 0,
        guard: p.stun === "block" ? 9 : 0,
        targets,
      },
    };
  }),
);
</script>
<template>
  <section class="lab">
    <header>
      <strong>角色实验室</strong
      ><button @click="$emit('pick')">
        {{ label(who) }} <UiIcon name="ChevronDown" />
      </button>
    </header>
    <div class="bar">
      <button
        v-for="(v, i) in ['招式框体', '移动', '重播', '实战选择']"
        :class="{ lit: i === mode }"
        @click="change(i)"
      >
        {{ v }}
      </button>
    </div>
    <small v-if="replay"
      >排位记录提供位置和动作编号。框体按资料表推算，试算结果仅供参考。</small
    >
    <p v-if="err">{{ err }}</p>
    <p v-else-if="!actors">正在读取离线资料…</p>
    <p v-else-if="!person">该角色还没有离线资料，请切换角色。</p>
    <template v-else>
      <template v-if="mode === 0">
        <LabList
          title="选择招式"
          :items="moveItems"
          v-model="move"
          @open="stop"
          @update:modelValue="raw = ''"
        />
        <div class="bar" v-if="Object.keys(person.styles).length">
          <LabList
            title="架势"
            v-if="Object.keys(person.styles).length > 1"
            :items="Object.keys(person.styles).map((k) => [k, '架势 ' + k])"
            v-model="style"
            @open="stop"
          />
          <LabList
            title="原始动作编号"
            :items="actItems"
            v-model="raw"
            @open="stop"
          />
        </div>
        <p v-if="!act">暂无对应判定数据。可查下方帧表或按动作编号浏览。</p>
      </template>
      <template v-if="mode === 1"
        ><div class="bar">
          <button
            v-for="(v, k) in steps"
            :class="{ lit: k === motion }"
            @click="motion = k"
          >
            {{ v }}
          </button>
        </div></template
      >
      <template v-if="mode === 2">
        <LabList
          title="选择录像"
          v-if="list.length"
          :items="matchItems"
          :modelValue="rid"
          @open="stop"
          @update:modelValue="openMatch"
        />
        <div class="bar">
          <button
            v-for="(_, i) in track?.rounds"
            :class="{ lit: i === round }"
            @click="
              round = i;
              reset();
            "
          >
            第 {{ i + 1 }} 局
          </button>
        </div>
      </template>
      <p v-if="replay && !list.length">暂无该角色的排位轨迹。</p>
      <template v-if="test"
        ><p v-if="cut">
          片段 {{ shot + 1 }} / {{ clips.length }}　看 {{ cut[3] + 1 }}P
          的距离。{{
            cut[4]
              ? "停下时试一招。"
              : pokes.length
                ? "先看静止距离。"
                : "无法估算，先判断再看原局。"
          }}
        </p>
        <p v-else>暂无可练片段。</p></template
      >
      <template
        v-if="
          mode === 0
            ? act
            : mode === 1
              ? duration && Number.isFinite(distance)
              : track
        "
      >
        <div class="labStage">
          <div class="labHud" v-if="replay">
            <span
              v-for="(p, i) in fighters"
              :style="{ color: i ? '#ffa593' : '#85e6ff' }"
              >{{ label(p.c) }}　{{ p.hp }}<br />{{ p.cmd }} #{{ p.id }}
              {{ p.stun }}</span
            >
          </div>
          <div class="scene">
            <FigureLayer :view="viewport" :actors="mannequins" /><svg
              :viewBox="viewport"
            >
              <defs>
                <pattern
                  id="gridLab"
                  width="50"
                  height="50"
                  patternUnits="userSpaceOnUse"
                >
                  <path
                    d="M50 0H0V50"
                    stroke="#847e9e"
                    stroke-opacity=".22"
                    fill="none"
                  />
                </pattern>
              </defs>
              <rect
                x="-2000"
                y="-1200"
                width="4000"
                height="1200"
                fill="url(#gridLab)"
              />
              <path d="M-2000 0H2000" stroke="#897794" stroke-width="2" />
              <path
                v-if="!replay"
                d="M0 8V-220"
                stroke="#e7ca89"
                stroke-dasharray="4 6"
              />
              <g
                v-for="(p, i) in fighters"
                :transform="
                  'translate(' + p.x + ',' + -p.y + ') scale(' + p.face + ',-1)'
                "
              >
                <Body
                  :act="p.act"
                  :t="p.age"
                  :cmd="p.cmd"
                  :color="i ? '#ffa593' : '#fff0d1'"
                  :walk="p.walk"
                  :hurt="
                    (mode === 2 && replayBoxes) ||
                    !!preview ||
                    (mode === 0 && hurt)
                  "
                  :strike="
                    (mode === 2 && replayBoxes) ||
                    !!preview ||
                    (mode === 0 && strike)
                  "
                />
              </g>
            </svg>
          </div>
          <div class="labHud">
            <span>{{
              replay
                ? preview
                  ? "试招预估"
                  : "来源帧 " + t
                : mode === 1
                  ? "经过 " + t + " F"
                  : "#" + id + "　" + cmd + "　" + (t + 1) + " F"
            }}</span>
            <span v-if="replay"
              >横距
              {{ Math.abs(fighters[0].x - fighters[1].x).toFixed(1) }}</span
            >
            <span v-else-if="mode === 1"
              >位移 {{ (fighters[0].x / 100).toFixed(3) }}</span
            >
            <span v-else
              >{{ boxes(act.strike, t).length }} 攻击 /
              {{ boxes(act.hurt, t).length }} 受击</span
            >
          </div>
        </div>
        <div v-if="mode === 0" class="strip">
          <i
            v-for="s in act.strike"
            :style="{
              left: (100 * s[0]) / (end + 1) + '%',
              width: (100 * (s[1] - s[0])) / (end + 1) + '%',
              background: s[2] ? '#ff6555' : '#837582',
            }"
          />
        </div>
        <input
          type="range"
          :min="lo"
          :max="end"
          :value="t"
          @input="jump($event.target.value)"
          aria-label="时间轴"
        />
        <div class="bar">
          <button v-if="!replay" :class="{ lit: loop }" @click="loop = !loop">
            循环</button
          ><button v-else @click="jump(lo)">重置</button
          ><button @click="jump(t - 1)" aria-label="−1F">
            <UiIcon name="StepBack" :size="17" /> 1F</button
          ><button class="lit" @click="play">
            <UiIcon :name="playing ? 'Pause' : 'Play'" :size="15" />
            {{ playing ? "暂停" : t === end ? "重播" : "播放" }}</button
          ><button @click="jump(t + 1)" aria-label="+1F">
            <UiIcon name="StepForward" :size="17" /> 1F</button
          ><button @click="speed = speed === 1 ? 0.25 : speed * 2">
            {{ speed }}×
          </button>
        </div>
        <div v-if="mode === 0" class="bar">
          <button :class="{ red: strike }" @click="strike = !strike">
            攻击框</button
          ><button :class="{ blue: hurt }" @click="hurt = !hurt">受击框</button
          ><button
            :disabled="!act.strike.some((s) => s[2])"
            @click="jump(act.strike.find((s) => s[2])[0])"
          >
            首个攻击帧
          </button>
        </div>
        <template v-if="mode === 2">
          <button
            :class="{ blue: replayBoxes }"
            @click="replayBoxes = !replayBoxes"
          >
            推定框体 · {{ replayBoxes ? "开" : "关" }}
          </button>
          <small v-if="replayBoxes"
            >按默认架势和动作开始后的来源帧推算，未还原卡肉、变速或连续高度。不能据此判定命中。</small
          >
        </template>
        <template v-if="test">
          <div v-if="t === end && !revealed && pokes.length" class="bar">
            <button
              v-for="m in pokes"
              @click="attempt(m)"
              :class="{ lit: choice?.cmd === m.cmd }"
            >
              {{ m.cmd }}
            </button>
          </div>
          <p v-if="choice">{{ choice.cmd }}　{{ choice.summary }}</p>
          <p v-if="revealed">
            原选手用了 {{ orig }}　·　{{ rid }} 第 {{ round + 1 }} 局
          </p>
          <div class="bar">
            <button v-if="!revealed" :disabled="t !== end" @click="reveal">
              看原局后续</button
            ><button
              @click="
                reset();
                play();
              "
            >
              再练一次</button
            ><button @click="nextShot">下一段</button>
          </div>
          <small
            >试招固定我方脚位，优先沿用对手轨迹。标注「静止对手」时只看暂停时的框距。假设
            100 来源单位对应 1
            格单位、来源帧与动作帧同步，未计算招式位移、反击或防御。重叠不代表必然命中。</small
          >
        </template>
      </template>
      <template v-if="mode === 0">
        <p v-if="selected && !raw">
          {{ selected.cmd }}　发生 {{ selected.start ?? "—" }}　持续
          {{ selected.active ?? "—" }}　收招 {{ selected.end ?? "—" }}
        </p>
        <small
          >Build 26450656 · 红色攻击，蓝色受击。小格
          0.5。人偶姿势为示意，框体相对动作原点绘制。指令匹配待实机核对，空白可能缺数据。投技、飞行道具和条件框未覆盖。</small
        >
      </template>
      <template v-else-if="mode === 1"
        ><p>
          {{ steps[motion] }}　{{ duration }} F　{{
            walking ? stats[motion] + " / F" : "距离 " + stats[motion + "Dist"]
          }}
        </p>
        <small
          >FAT 快照 · 小格
          0.5。步行按速度计算，冲刺和跳跃按总程匀速插值，跳高示意。</small
        ></template
      >
      <small v-else
        >SFStats ·
        {{ list.length }}
        场。按来源横坐标、动作编号、血量重播，动作名称按本地表推定。高度和姿势示意，来源时钟未与游戏逐帧校准。</small
      >
    </template>
    <button class="extra" @click="$emit('free')">
      自由走位练习 · 简化模型 <UiIcon name="ArrowRight" />
    </button>
  </section>
</template>
<style scoped>
.lab {
  padding: 12px 14px;
  font-family: system-ui;
}
header button,
.extra {
  color: var(--gold);
}
.bar {
  display: flex;
  gap: 4px;
  margin: 8px 0;
}
.bar > * {
  flex: 1;
  min-width: 0;
}
button,
select {
  background: #2c2435;
  border-radius: 9px;
  font-size: 13px;
  padding: 5px 3px;
}
header button {
  padding: 6px 12px;
}
select {
  width: 100%;
  color: #fff;
  border: 1px solid #50405a;
  padding: 10px;
  min-height: 44px;
}
.lit {
  background: #ffc983;
  color: #281828;
  font-weight: 700;
}
.red {
  color: #ff9282;
}
.blue {
  color: #77ddff;
}
.labStage {
  background: #100f19;
  border: 1px solid #433851;
  border-radius: 12px;
  overflow: hidden;
}
.scene {
  position: relative;
}
svg:not(.glyph) {
  position: relative;
  display: block;
  width: 100%;
}
.labHud {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  padding: 8px 12px;
  font-variant-numeric: tabular-nums;
}
.labHud span:last-child {
  text-align: right;
}
.strip {
  height: 6px;
  position: relative;
  background: #493f51;
  margin: 10px 8px 0;
}
.strip i {
  position: absolute;
  height: 100%;
}
input[type="range"] {
  background: linear-gradient(#524559, #524559) center / 100% 4px no-repeat;
  color-scheme: dark;
  display: block;
  padding: 0;
  width: 100%;
  margin: 0;
  height: 32px;
  accent-color: #ffcb86;
}
p {
  font-size: 14px;
  margin: 12px 0;
  color: #ffe5bd;
}
small {
  white-space: normal;
  overflow-wrap: anywhere;
  display: block;
  line-height: 1.6;
  color: #bbaec7;
  font-size: 12px;
}
.extra {
  margin: 16px 0;
  width: 100%;
}
</style>
