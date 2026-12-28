<script setup>
import {
  computed,
  ref,
  shallowReactive,
  onMounted,
  onUnmounted,
  watch,
} from "vue";
import {
  buttons,
  parseRoute,
  routeCode,
  routesFor,
  trial,
  bounds,
  command,
  dash,
  judge,
  demoSchedule,
  motion,
} from "./combo.js";
import {
  trialKey,
  doneKey,
  readRecord,
  restoreOrder,
} from "./practiceProgress.js";
import CommandIcon from "./CommandIcon.vue";
import CustomDrills from "./CustomDrills.vue";
import ButtonSettings from "./ButtonSettings.vue";
import {
  readSettings,
  storageKey,
  modes,
  activeProfile,
  keyboardMap,
  standardPad,
  padActions,
  keyName,
  padNames,
  modernInputs,
  modernOption,
  modernCommand,
  modernButtons,
  labels,
} from "./bindings.js";
import CommandSteps from "./CommandSteps.vue";
import {
  modernChain,
  directionMatch,
  keyMatch,
  trialGlyphs,
} from "./trialInput.js";
import DrillPicker from "./DrillPicker.vue";
import { catalog, groups, orders, shuffle } from "./drillList.js";
import TrialTiming from "./TrialTiming.vue";
import trials from "./trials.json";
import UiIcon from "./UiIcon.vue";
import db from "./library.json";
defineEmits(["trials"]);
const props = defineProps({
  who: String,
  blocked: Boolean,
  initial: String,
  initialId: String,
});

const configuring = ref(false);
const settings = ref(readSettings(localStorage[storageKey]));
const profile = computed(() => activeProfile(settings.value));
const modern = computed(() => profile.value.modern);
const inputButtons = computed(() => (modern.value ? modernButtons : buttons));
const keymap = computed(() => keyboardMap(profile.value));
const device = ref("keyboard");
function hint(k) {
  return device.value === "pad"
    ? (padNames[profile.value.pad[k]] ?? "—")
    : keyName(profile.value.keyboard[k]);
}
const routes = shallowReactive(routesFor(props.who, db));
const store = "drill:" + props.who;
const progressKey = trialKey(props.who);
const checks = ref(readRecord(localStorage[progressKey + ":done"]));
function complete() {
  if (!active.value) return;
  const id = doneKey(active.value.id);
  checks.value = {
    ...readRecord(localStorage[progressKey + ":done"]),
    [id]: true,
  };
  localStorage[progressKey + ":done"] = JSON.stringify(checks.value);
}
const frames = db.frames.filter((f) => f.c === props.who);
const inputs = modernInputs(frames);
function missing(steps) {
  if (steps[0]?.source)
    return modernChain(steps, frames) ? undefined : steps[0];
  return steps.find(
    (s, i) =>
      s.cmd !== "起跳" && s.cmd !== "DRC" && !modernOption(inputs, s.cmd, i),
  );
}
const available = computed(() =>
  [...routes]
    .filter(([, steps]) => !modern.value || !missing(steps))
    .map(([k]) => k),
);
const slot = computed(() => store + (modern.value ? ":modern" : ""));
function add(text, strict = false, location) {
  const steps = parseRoute(text, frames, location);
  const unavailable = missing(steps);
  if (strict && modern.value && unavailable)
    throw Error(unavailable.cmd + " 在此位置没有可用的现代指令");
  const id = routeCode(steps);
  routes.set(id, steps);
  return id;
}
function readList(key) {
  try {
    const rows = JSON.parse(localStorage[key]);
    return Array.isArray(rows) ? rows : [];
  } catch {
    return [];
  }
}
const custom = ref(readList(store + ":routes"));
const personal = readList("personal")
  .filter((x) => x?.c === props.who && x.cmd)
  .map((x) => x.cmd);
const ranked = db.combos.filter(
  (x) => x.c === props.who && x.tag === "排位实录",
);
const catalogBase = computed(() => {
  const isModern = modern.value;
  return catalog({
    trials: trials[props.who],
    ranked,
    custom: [...custom.value, ...personal],
    frames,
    compatible: (steps) => !isModern || !missing(steps),
  });
});
const catalogRows = computed(() =>
  catalogBase.value.map((row) => ({
    ...row,
    done: !!checks.value[doneKey(row.id)],
  })),
);
for (const t of [
  ...custom.value,
  localStorage[store],
  localStorage[store + ":modern"],
]) {
  if (t)
    try {
      add(t);
    } catch {}
}
function preferred() {
  const saved = localStorage[slot.value];
  return available.value.includes(saved) ? saved : available.value[0] || "";
}
const selected = ref(preferred());
const mappingNote = ref("");
if (props.initial) {
  const requested = add(props.initial);
  if (available.value.includes(requested)) {
    selected.value = requested;
    localStorage[slot.value] = requested;
  } else {
    localStorage[store] = requested;
    mappingNote.value =
      missing(routes.get(requested)).cmd +
      " 暂无现代指令，请切换经典操作练习原连段。";
  }
}
let padReady = true;
function applySettings(next) {
  const current = selected.value;
  const switched = modern.value !== activeProfile(next).modern;
  localStorage[storageKey] = JSON.stringify(next);
  settings.value = next;
  configuring.value = false;
  if (switched) {
    const unavailable = missing(routes.get(current) || []);
    selected.value = preferred();
    mappingNote.value =
      modern.value && unavailable
        ? unavailable.cmd + " 暂无对应现代输入，已切换连段。"
        : "";
    restoreQueue();
    change();
  }
}
const chosenIds = ref([]),
  sequence = ref([]),
  position = ref(0),
  order = ref(0),
  finished = ref(false);
const active = computed(() =>
  catalogRows.value.find((r) => r.id === sequence.value[position.value]),
);
const manual = computed(() => active.value && !active.value.timed);
const route = computed(() => {
  if (manual.value) return [];
  const steps = routes.get(selected.value) || [];
  return modern.value && steps[0]?.source
    ? modernChain(steps, frames) || []
    : steps;
});
const choosing = ref(false);
let advanceAt = null;
function activate() {
  const item = active.value;
  selected.value = item.timed
    ? add(item.code, true, item.group === 0 ? item : undefined)
    : item.code;
  mappingNote.value = "";
}
function restoreQueue(requested) {
  const [mode, ids, repeated, saved] = readList(slot.value + ":queue");
  const last = readRecord(localStorage[slot.value + ":last"]);
  const rows = catalogRows.value;
  let valid = Array.isArray(ids)
    ? ids.filter((id) => rows.some((r) => r.id === id && r.code))
    : [];
  const recent = requested ?? rows.find((r) => r.id === last.id && r.code);
  chosenIds.value = recent && !valid.includes(recent.id) ? [] : valid;
  if (recent && !valid.includes(recent.id)) valid = [recent.id];
  if (!valid.length) {
    const saved = localStorage[slot.value];
    const first = saved
      ? rows.find((r) => r.timed && r.code === saved)
      : rows.find((r) => r.timed);
    if (first) valid = [first.id];
  }

  order.value = Number.isInteger(mode) && orders[mode] ? mode : 0;
  const previous =
    recent?.id ??
    repeated ??
    rows.find(
      (r) => valid.includes(r.id) && r.code === localStorage[slot.value],
    )?.id;
  const restoredOrder = restoreOrder(
    valid,
    order.value,
    previous,
    saved,
    shuffle,
  );
  sequence.value = restoredOrder.sequence;
  position.value = restoredOrder.position;
  if (valid.length) {
    activate();
    if (chosenIds.value.length) persistQueue();
  }
}
if (!props.initial) restoreQueue();
else {
  const row = catalogRows.value.find((r) =>
    props.initialId
      ? r.id === props.initialId
      : r.timed && r.code === props.initial,
  );
  if (row) restoreQueue(row);
}
watch(
  [slot, active, position, order, sequence],
  () => {
    const item = active.value;
    if (!item) return;
    localStorage[slot.value + ":last"] = JSON.stringify({
      who: props.who,
      id: item.id,
      title: item.title,
      code: item.code,
      mode: order.value,
      index: position.value,
      total: sequence.value.length,
      modern: modern.value,
    });
    localStorage["practice:last"] = slot.value;
    if (item.group === 0) localStorage[progressKey] = item.level;
  },
  { immediate: true },
);
function persistQueue() {
  const ids = chosenIds.value.length ? chosenIds.value : sequence.value;

  localStorage[slot.value + ":queue"] = JSON.stringify([
    order.value,
    ids,
    active.value?.id,
    sequence.value,
  ]);
}
function setOrder(mode) {
  if (order.value === mode) return;
  const current = active.value?.id;
  const ids = chosenIds.value.length ? chosenIds.value : sequence.value;
  order.value = mode;
  sequence.value =
    mode === 2 && current
      ? [current, ...shuffle(ids.filter((id) => id !== current))]
      : [...ids];
  position.value = Math.max(0, sequence.value.indexOf(current));
  persistQueue();
  clear();
}
function begin(ids, target) {
  choosing.value = false;
  editing.value = false;
  const added = target && !ids.includes(target);
  if (added) ids = [target, ...ids];
  chosenIds.value = ids;
  const saved = target
    ? added
      ? [target, ...sequence.value]
      : sequence.value
    : null;
  const next = restoreOrder(ids, order.value, target, saved, shuffle);
  sequence.value = next.sequence;
  position.value = next.position;
  persistQueue();
  activate();
  change();
}
function advance(skip = false) {
  if (!active.value) return;
  if (manual.value && !finished.value && !skip) complete();
  if (order.value === 3 && !skip) {
    clear();
    return;
  }
  if (position.value + 1 < sequence.value.length) position.value++;
  else if (!skip && order.value === 0 && !finished.value) {
    finished.value = true;
    advanceAt = null;
    return;
  } else {
    if (order.value === 2 && chosenIds.value.length)
      sequence.value = shuffle(chosenIds.value, active.value.id);
    position.value = 0;
  }
  activate();
  persistQueue();
  if (!manual.value) localStorage[slot.value] = selected.value;
  clear();
}
function openPicker(event) {
  event.currentTarget.blur();
  editing.value = false;
  choosing.value = true;
  clear();
  padReady = false;
}

const editing = ref(false);
const speed = ref(1),
  now = ref(0),
  run = ref(trial()),
  log = ref([]),
  held = ref([]),
  dir = ref(5);
const streak = ref(0),
  wins = ref(0),
  tries = ref(0),
  pad = ref(false);
const historyRows = ref(),
  sequencePanel = ref(),
  receiptPanel = ref();
watch(
  [() => run.value.step, route],
  ([index]) => {
    for (const panel of [sequencePanel.value, receiptPanel.value]) {
      if (!panel) continue;
      if (!index) {
        panel.scrollTop = 0;
        continue;
      }
      const row = panel.children[index + 1];
      if (
        row &&
        row.getBoundingClientRect().bottom >
          panel.getBoundingClientRect().bottom
      )
        panel.scrollTop +=
          row.getBoundingClientRect().top -
          panel.getBoundingClientRect().top -
          panel.clientHeight / 3;
    }
  },
  { flush: "post" },
);
const target = computed(() => route.value[run.value.step]);
const current = computed(() =>
  run.value.step && !run.value.result ? bounds(run.value, target.value) : null,
);
const ticks = computed(() =>
  current.value ? Math.max(0, now.value - run.value.last) : 0,
);
const range = computed(() =>
  current.value
    ? {
        a: current.value.open - run.value.last,
        b: current.value.close - run.value.last,
      }
    : null,
);
const demo = ref(null);
const beats = computed(() => demoSchedule(route.value));
const spacing = computed(() =>
  beats.value
    .slice(1)
    .map((t, i) => "+" + (t - beats.value[i]) + "F")
    .join(" · "),
);
function preview(frame) {
  const t = frame - demo.value;
  while (
    !run.value.result &&
    target.value &&
    t >= beats.value[run.value.step]
  ) {
    judge(
      run.value,
      route.value,
      demo.value + beats.value[run.value.step],
      target.value.cmd,
    );
  }
  if (t > beats.value.at(-1) + 45) reset();
}
function toggleDemo() {
  const running = demo.value !== null;
  clear();
  if (!running) demo.value = clock() + 25;
}
const status = computed(() => {
  if (demo.value !== null) return "DEMO";
  if (run.value.result === "success") return "COMBO";
  if (run.value.result === "miss") return "MISS";
  if (!current.value) return "READY";
  return now.value < current.value.open ? "WAIT" : "NOW";
});
const path = [],
  sources = new Map();
let raf,
  pending = null;
const clock = () => Math.floor(performance.now() * 0.06 * speed.value);
let chord = null;
const holding = ref(null);
function reset(clear = true) {
  chord = holding.value = null;
  advanceAt = null;
  finished.value = false;
  demo.value = null;
  run.value = trial();
  pending = null;
  path.length = 0;
  if (clear) {
    now.value = clock();
    log.value = [{ frame: now.value, dir: dir.value, attacks: held.value }];
  }
  if (dir.value !== 5) path.push({ dir: dir.value, frame: clock() });
}
function change() {
  if (!manual.value) localStorage[slot.value] = selected.value;
  streak.value = wins.value = tries.value = 0;
  reset();
}
function updateCustom(oldCode, code) {
  if (oldCode === code) return;
  const next = oldCode
    ? custom.value.map((c) => (c === oldCode ? code : c)).filter(Boolean)
    : [...custom.value, code];
  const id = "custom:" + oldCode;
  const replace = (ids) => [
    ...new Set(
      ids.flatMap((item) =>
        item !== id ? [item] : code ? ["custom:" + code] : [],
      ),
    ),
  ];
  const current = active.value?.id;
  custom.value = [...new Set(next)];
  localStorage[store + ":routes"] = JSON.stringify(custom.value);
  if (!oldCode || personal.includes(oldCode)) return;
  delete checks.value[id];
  localStorage[progressKey + ":done"] = JSON.stringify(checks.value);
  for (const key of [store, store + ":modern"]) {
    const [mode, ids, repeated, saved] = readList(key + ":queue");
    if (readRecord(localStorage[key + ":last"]).id === id)
      localStorage.removeItem(key + ":last");
    if (Array.isArray(ids) && ids.includes(id))
      localStorage[key + ":queue"] = JSON.stringify([
        mode,
        replace(ids),
        replace([repeated])[0],
        Array.isArray(saved) ? replace(saved) : null,
      ]);
    if (localStorage[key] === oldCode) {
      if (code) localStorage[key] = code;
      else localStorage.removeItem(key);
    }
  }
  if (sequence.value.includes(id)) {
    chosenIds.value = replace(chosenIds.value);
    sequence.value = replace(sequence.value);
    if (!sequence.value.length) {
      selected.value = preferred();
      restoreQueue();
    } else {
      position.value =
        current === id
          ? Math.min(position.value, sequence.value.length - 1)
          : sequence.value.indexOf(current);
      activate();
    }
    change();
  }
}
function send(frame, cmd) {
  if (run.value.result || !route.value.length) return;
  judge(run.value, route.value, frame, cmd);
  if (run.value.result) {
    tries.value++;
    if (run.value.result === "success") {
      complete();
      wins.value++;
      streak.value++;
      if (active.value) {
        if (order.value === 0 && position.value === sequence.value.length - 1)
          finished.value = true;
        else advanceAt = performance.now() + 850;
      }
    } else streak.value = 0;
  }
}
// Sampled routes consume actual button edges, not just a clock tick. Keep the
// first edge as the timestamp when a chord arrives over several frames.
function sampleInput(frame, edges, changed) {
  if (advanceAt !== null) return;
  const first = route.value[0];
  if (run.value.result) {
    if (
      !edges.length &&
      !(changed && !first.keys && directionMatch(first, path, frame))
    )
      return;
    if (
      first.keys &&
      edges.length &&
      !directionMatch(first, path, frame) &&
      first.cmd !== "DR"
    )
      return;
    const motionHistory = path.slice();
    reset(false);
    path.splice(0, path.length, ...motionHistory);
  }
  const step = target.value;
  if (!step) return;
  if (
    step.cmd === "DR" &&
    chord?.waiting &&
    changed &&
    directionMatch(step, path, frame)
  ) {
    const start = chord.frame;
    chord = null;
    send(start, step.cmd);
    return;
  }
  if (!step.keys) {
    if (changed && directionMatch(step, path, frame)) send(frame, step.cmd);
    else if (edges.length) send(frame, edges.join("+"));
    return;
  }
  if (step.cmd === "DRC" && changed && dash(path)) {
    chord = null;
    send(frame, step.cmd);
    return;
  }
  if (!edges.length) return;
  const keys = edges.flatMap((key) => (key === "DRC" ? ["MP", "MK"] : [key]));
  const count = /^(P+|K+)$/.test(step.keys)
    ? step.keys.length
    : step.keys.split("+").length;
  if (!chord)
    chord = {
      frame,
      keys: [],
      direction:
        directionMatch(step, path, frame) &&
        (!step.assist || held.value.includes("Assist")),
    };
  chord.keys.push(...keys);
  if (chord.keys.length < count) return;
  const hit = chord;
  chord = null;
  if (
    step.cmd === "DR" &&
    !hit.direction &&
    keyMatch(step.keys, hit.keys) &&
    [5, 6].includes(dir.value)
  ) {
    chord = { ...hit, waiting: true };
    return;
  }
  if (
    !hit.direction ||
    !keyMatch(step.keys, hit.keys) ||
    (count > 1 &&
      !held.value.includes("DRC") &&
      !hit.keys.every((k) => held.value.includes(k)))
  ) {
    send(hit.frame, "错键 " + dir.value + hit.keys.join("+"));
    return;
  }
  if (step.hold) holding.value = { keys: hit.keys, frame: hit.frame, step };
  else send(hit.frame, step.cmd);
}
function flushSample(frame) {
  if (chord && frame > chord.frame + (chord.waiting ? 11 : 2)) {
    const hit = chord;
    chord = null;
    send(hit.frame, hit.waiting ? "缺少前前" : "缺少同按键");
  }
  if (holding.value) {
    const h = holding.value;
    if (frame - h.frame >= h.step.hold) {
      holding.value = null;
      send(h.frame, h.step.cmd);
    } else if (!h.keys.every((key) => held.value.includes(key))) {
      holding.value = null;
      send(h.frame, "提前松开");
    }
  }
}
function press(frame, key) {
  if (manual.value || advanceAt !== null) return;
  const airborne = !run.value.result && target.value?.cmd.startsWith("j.");
  const code =
    modern.value && key !== "DRC"
      ? modernCommand(
          inputs,
          airborne ? 8 : dir.value,
          airborne ? "" : motion(path, frame),
          key,
          held.value.includes("Assist"),
          run.value.result ? 0 : run.value.step,
        )
      : command(path, frame, key, airborne);
  if (run.value.result) {
    if (code !== route.value[0]?.cmd) {
      if (run.value.reason.startsWith("超时") && code === target.value?.cmd) {
        const late = frame - bounds(run.value, target.value).close;
        run.value.reason = target.value.cmd + " 晚了 " + late + "F";
      }
      return;
    }
    reset(false);
  }
  send(frame, code);
  path.length = 0;
  if (dir.value !== 5) path.push({ dir: dir.value, frame });
}
function flush(frame) {
  if (pending && frame > pending.frame + 2) {
    const { key, frame: t } = pending;
    pending = null;
    send(t, key);
  }
}
function update(source, keys) {
  if (
    demo.value !== null ||
    editing.value ||
    configuring.value ||
    props.blocked
  )
    return;
  const frame = (now.value = clock());
  flush(frame);
  flushSample(frame);
  if (keys.length) sources.set(source, keys);
  else sources.delete(source);
  const all = [...new Set([...sources.values()].flat())];
  if (all.includes("Retry") && !retryHeld) {
    reset();
  }
  retryHeld = all.includes("Retry");
  const next =
    5 +
    Number(all.includes("R")) -
    Number(all.includes("L")) +
    3 * (Number(all.includes("U")) - Number(all.includes("D")));
  const attacks = all.filter(
    (k) => inputButtons.value.includes(k) || k === "DRC",
  );
  const edges = attacks.filter(
    (k) => k !== "Assist" && !held.value.includes(k),
  );
  if (
    next === dir.value &&
    !edges.length &&
    attacks.length === held.value.length
  )
    return;
  held.value = attacks;
  const takeoff = dir.value < 8 && next >= 8;
  const changed = dir.value !== next;
  dir.value = next;
  const last = log.value[0];
  // A tap and release within a single sample still counts as a button press.
  if (last?.frame === frame && attacks.length >= last.attacks.length)
    log.value.shift();
  log.value.unshift({ frame, dir: next, attacks });
  if (log.value.length > 16) log.value.pop();
  if (historyRows.value) historyRows.value.scrollTop = 0;
  if (changed) {
    path.push({ dir: next, frame });
    if (path.length > 64) path.shift();
    if (takeoff && route.value[0]?.cmd === "起跳" && advanceAt === null) {
      if (run.value.result) reset(false);
      if (!run.value.step) send(frame, "起跳");
    }
    if (!target.value?.source && target.value?.cmd === "DRC" && dash(path)) {
      press(frame, "DRC");
      return;
    }
  }
  if (route.value[0]?.source) {
    flushSample(frame);
    if (holding.value && edges.length) {
      holding.value = null;
      send(frame, "蓄力中误按");
    } else if (!holding.value) sampleInput(frame, edges, changed);
    return;
  }
  if (!edges.length) return;
  if (edges.includes("DRC") || (edges.includes("MP") && edges.includes("MK"))) {
    pending = null;
    press(frame, "DRC");
  } else if (
    target.value?.cmd === "DRC" &&
    !run.value.result &&
    ["MP", "MK"].includes(edges[0])
  ) {
    if (pending && pending.key !== edges[0] && attacks.includes(pending.key)) {
      pending = null;
      press(frame, "DRC");
    } else if (pending) {
      send(pending.frame, pending.key);
      pending = null;
    } else pending = { key: edges[0], frame };
  } else press(frame, edges.length > 1 ? edges.join("+") : edges[0]);
}
let retryHeld = false;
function key(e) {
  if (choosing.value || configuring.value || props.blocked || editing.value)
    return;
  if (
    e.type === "keydown" &&
    (e.ctrlKey ||
      e.altKey ||
      e.metaKey ||
      e.target.closest("textarea,input") ||
      (e.target.closest(".routes") &&
        ["Space", "Enter", "ArrowDown", "ArrowUp"].includes(e.code)))
  )
    return;
  const action = keymap.value.get(e.code);
  if (!action) return;
  e.preventDefault();
  if (e.repeat) return;
  device.value = "keyboard";
  update(e.code, e.type === "keydown" ? [action] : []);
}
watch(configuring, () => {
  clear();
  padReady = false;
});
function clear() {
  retryHeld = false;
  sources.clear();
  held.value = [];
  dir.value = 5;
  reset();
}
watch(() => props.blocked, clear);
watch(editing, clear);
function gamepad() {
  const g = standardPad();
  pad.value = !!g;
  if (!g && !sources.has("pad")) {
    padReady = true;
    return;
  }
  const keys = padActions(g, profile.value);
  if (!padReady) {
    padReady = !keys.length;
    return;
  }
  if (keys.length) device.value = "pad";
  update("pad", keys);
}
function tick() {
  if (
    !props.blocked &&
    !configuring.value &&
    !choosing.value &&
    !editing.value &&
    !document.hidden &&
    document.hasFocus()
  ) {
    if (advanceAt !== null && performance.now() >= advanceAt) advance();
    const frame = (now.value = clock());
    if (demo.value !== null) preview(frame);
    else {
      gamepad();
      flush(frame);
      flushSample(frame);
      if (current.value && !pending && !chord && !holding.value) send(frame);
    }
  }
  raf = requestAnimationFrame(tick);
}
onMounted(() => {
  reset();
  window.addEventListener("keydown", key);
  window.addEventListener("keyup", key);
  window.addEventListener("blur", clear);
  raf = requestAnimationFrame(tick);
});
onUnmounted(() => {
  cancelAnimationFrame(raf);
  window.removeEventListener("keydown", key);
  window.removeEventListener("keyup", key);
  window.removeEventListener("blur", clear);
});
const directions = [
  ["L", "U"],
  ["U"],
  ["U", "R"],
  ["L"],
  [],
  ["R"],
  ["L", "D"],
  ["D"],
  ["R", "D"],
];
function touch(e) {
  const el = e.currentTarget;
  if (e.type === "pointerdown") el.setPointerCapture(e.pointerId);
  if (!el.hasPointerCapture(e.pointerId)) return;
  const b = el.getBoundingClientRect();
  const cell = (v) => Math.min(2, Math.max(0, Math.floor(v * 3)));
  const n =
    cell((e.clientX - b.left) / b.width) +
    3 * cell((e.clientY - b.top) / b.height);
  update(e.pointerId, directions[n]);
}
function attack(e, k) {
  e.currentTarget.setPointerCapture(e.pointerId);
  update(e.pointerId, [k]);
}
function glyphs(cmd, i) {
  if (route.value[i]?.source) return trialGlyphs(route.value[i]);
  if (cmd === "起跳") return ["9"];
  if (cmd.startsWith("j.")) {
    if (!modern.value) return [cmd.slice(2)];
    const m = modernOption(inputs, cmd, i);
    return m.auto ? ["Assist", m.key] : [m.key];
  }
  if (cmd === "DRC") return modern.value ? ["DRC"] : ["MP", "MK"];
  if (modern.value) {
    const m = modernOption(inputs, cmd, i);
    if (!m) return [];
    return [...(m.auto ? ["Assist"] : m.dir.split("")), m.key];
  }
  return [...cmd.slice(0, -2)].concat(cmd.slice(-2));
}
const progress = computed(() => {
  const cmd = target.value?.cmd;
  if (target.value?.source)
    return directionMatch(target.value, path, now.value)
      ? target.value.dirs.replace(/[^1-9]/g, "").length
      : 0;
  if (!cmd || cmd === "DRC" || cmd === "起跳" || run.value.result) return 0;
  if (cmd.startsWith("j."))
    return Number(modern.value && held.value.includes("Assist"));
  if (modern.value) {
    const m = modernOption(inputs, cmd, run.value.step);
    if (!m) return 0;
    if (m.auto) return Number(held.value.includes("Assist"));
    if (m.dir.length === 1) return Number(dir.value === Number(m.dir));
  }
  if (cmd.length === 3) return dir.value === Number(cmd[0]) ? 1 : 0;
  if (motion(path, now.value) === cmd.slice(0, -2)) return 3;
  return dir.value === Number(cmd[1]) && path.at(-2)?.dir === 2
    ? 2
    : dir.value === 2
      ? 1
      : 0;
});
</script>
<template>
  <section class="practice">
    <div class="topline">
      <h2>连段练习</h2>
      <button @click="$emit('trials')">挑战记录</button>
      <button class="setKeys" @click="configuring = true" aria-label="按键设置">
        {{ modes[settings.mode] }}{{ settings.selected[settings.mode] || "" }} ·
        按键
      </button>
      <ButtonSettings
        v-if="configuring"
        :settings="settings"
        @close="configuring = false"
        @save="applySettings"
      />
      <button
        @click="
          speed = speed === 1 ? 0.5 : speed === 0.5 ? 0.75 : 1;
          clear();
          streak = 0;
        "
      >
        {{ speed }}×
      </button>
      <button @click="reset()" :title="hint('Retry')">
        <UiIcon name="RotateCcw" /> 重试
      </button>
    </div>
    <small v-if="mappingNote">{{ mappingNote }}</small>
    <DrillPicker
      v-if="choosing"
      :name="db.fighters[who]"
      :rows="catalogRows"
      :ids="chosenIds"
      :current="active?.id"
      :mode="order"
      @close="choosing = false"
      @start="begin"
      @create="
        choosing = false;
        editing = true;
      "
    />
    <CustomDrills
      v-if="editing"
      :rows="custom"
      :name="db.fighters[who]"
      :normalize="(text) => add(text, true)"
      @close="editing = false"
      @update="updateCustom"
      @practice="begin(['custom:' + $event])"
    />
    <div v-if="!route.length && !manual" class="box">
      <button @click="openPicker">选择连段</button>
      <button @click="editing = true">自定义</button>
      {{
        routes.size
          ? "当前预设没有完整的现代指令，请切换经典操作或角色。"
          : "该角色暂无可用帧表，请切换角色。"
      }}
    </div>
    <template v-else>
      <div class="choose">
        <button class="routes" aria-label="选择连段" @click="openPicker">
          <UiIcon name="Menu" /> <span>选择连段</span>
          <b>{{
            active
              ? active.group === 0
                ? groups[0] + " · " + active.title
                : active.title
              : selected.replaceAll(" ", " › ")
          }}</b>
          <small v-if="active"
            >{{ active.done ? "✓ " : "" }}{{ position + 1 }}/{{
              sequence.length
            }}</small
          >
        </button>
        <button v-if="active && sequence.length > 1" @click="advance(true)">
          下一套
        </button>
        <button v-if="finished && !manual" @click="advance(true)">
          再练一轮
        </button>
        <button v-if="!manual" @click="toggleDemo" :disabled="editing">
          {{ demo !== null ? "停止" : "节奏示范" }}
        </button>
        <div class="modeTools">
          <div class="order" role="group" aria-label="练习模式">
            <button
              v-for="i in [0, 2, 1, 3]"
              :key="i"
              :aria-pressed="order === i"
              :title="
                [
                  '按勾选顺序练完一轮',
                  '按顺序循环整组',
                  '每轮随机排序',
                  '重复练习当前连段',
                ][i]
              "
              @click="setOrder(i)"
            >
              {{ orders[i] }}
            </button>
          </div>
          <button @click="editing = true">自定义</button>
        </div>
      </div>
      <div class="layout" v-if="route.length || manual">
        <section v-if="manual" class="box sequence">
          <h3>连段面板 <span>对照练习</span></h3>
          <div v-for="(cmd, i) in active.code.split(' ')" class="step">
            <em>{{ i + 1 }}</em><b>{{ cmd }}</b>
          </div>
        </section>
        <section v-else ref="sequencePanel" class="box sequence">
          <h3>
            连段面板 <span>{{ run.step }} / {{ route.length }}</span>
          </h3>
          <div
            v-for="(step, i) in route"
            class="step"
            :class="{
              done: i < run.step,
              pulse: demo !== null && i === run.step - 1,
              live: i === run.step,
              wrong: i === run.step && run.result,
            }"
          >
            <em>{{ i < run.step ? "✓" : String(i + 1).padStart(2, "0") }}</em>
            <b>{{ step.cmd }}</b>
            <span class="glyphs"
              ><CommandIcon v-for="g in glyphs(step.cmd, i)" :code="g"
            /></span>
            <small
              >{{ step.buffered ? "TC 可预输入" : step.type }}<br v-if="i" />{{
                i
                  ? (step.estimated ? "≈" : "") +
                    step.min +
                    "–" +
                    step.max +
                    "F"
                  : ""
              }}</small
            >
          </div>
        </section>
        <section class="box history">
          <h3>输入历史 <span>帧</span></h3>
          <div ref="historyRows" class="historyRows">
            <div v-for="(row, i) in log" class="record">
              <CommandIcon :code="row.dir" />
              <span class="glyphs"
                ><CommandIcon v-for="k in row.attacks" :code="k"
              /></span>
              <small>{{
                Math.min(
                  99,
                  Math.max(1, (i ? log[i - 1].frame : now) - row.frame),
                )
              }}</small>
            </div>
          </div>
        </section>
        <section v-if="manual" class="box rhythm compare">
          <h3>{{ finished ? "本轮完成" : "对照练习" }}</h3>
          <p>
            {{ active.group === 0 ? "经典操作指令。" : ""
            }}{{
              active.group === 0 && modern
                ? "此关缺少现代按键映射，请切换经典操作计时。"
                : "本套暂不支持自动计时，请对照输入历史自行确认。"
            }}
          </p>
          <button @click="advance()">
            {{ finished ? "再练一轮" : "完成本套" }}
          </button>
        </section>
        <section v-else class="box rhythm" :class="status">
          <div class="score">
            <strong>{{ status }}</strong><span
              >成功 {{ wins }} / {{ tries }}　连胜 {{ streak }}</span
            >
          </div>
          <div
            class="beat"
            v-if="range"
            :style="{ gap: range.b > 90 ? 0 : undefined }"
          >
            <i
              v-for="n in range.b + 1"
              :class="{
                valid: n - 1 >= range.a,
                past: n - 1 < ticks,
                cursor: n - 1 === ticks,
              }"
            ></i>
          </div>
          <div v-else class="beat">
            <i v-for="n in 32" :class="{ valid: run.result === 'success' }"></i>
          </div>
          <div class="hint" aria-live="polite">
            <template v-if="demo !== null"
              >{{ run.step ? route[run.step - 1].cmd : "准备" }}　·　{{
                spacing
              }}</template
            >
            <template v-else-if="holding"
              >保持按住 {{ target.cmd }} ·
              {{ Math.max(0, target.hold - now + holding.frame) }}F</template
            >
            <template v-else-if="run.reason"
              >{{ run.reason }} · 重按起手再试</template
            >
            <template v-else-if="run.result">{{
              finished
                ? "本轮完成"
                : active && order !== 3
                  ? "连段完成 · 即将切换"
                  : "连段完成 · 再来一次"
            }}</template>
            <template v-else-if="range"
              >{{ target.cmd }}　{{
                ticks < range.a
                  ? "再等 " + (range.a - ticks) + "F"
                  : "剩 " + (range.b - ticks + 1) + "F"
              }}　·　上次按键后 {{ range.a }}–{{ range.b }}F</template
            >
            <template v-else-if="route[0].source"
              >输入 {{ route[0].cmd }} 开始 ·
              {{
                route[1]?.buffered ? "下一键可直接按" : "示范节奏 ±4F"
              }}</template
            >
            <template v-else-if="route[0].cmd === '起跳'"
              >↗ 前跳或 ↑ 垂直跳 · 按示范节奏练习，容差 ±4F</template
            >
            <template v-else
              >输入 {{ route[0].cmd }} 开始 · 绿色区域内按下一招</template
            >
          </div>
        </section>
        <section v-if="manual" class="box receipt compare">
          <h3>指令对照</h3>
          <CommandSteps :code="active.code" />
          <p v-if="active.group !== 0">{{ active.text }}</p>
          <p v-if="active.group === 0">
            CH 康特　PC 惩罚康特　j. 空中　[ ] 蓄力　~ 派生　DI 斗气迸放　DR
            绿冲　DRC 绿冲取消
          </p>
        </section>
        <section v-else ref="receiptPanel" class="box receipt">
          <h3>
            指令判定
            <span>{{ route[0]?.source ? "示范节奏 · " : "" }}1P　面向右</span>
          </h3>
          <div
            v-for="(step, i) in route"
            class="checkrow"
            :class="{ passed: i < run.step, waiting: i > run.step }"
          >
            <span class="glyphs"
              ><CommandIcon
                v-for="(g, j) in glyphs(step.cmd, i)"
                :code="g"
                :class="{ lit: i === run.step && j < progress }"
            /></span>
            <small>{{
              run.times[i] != null && i ? run.times[i] + "F" : ""
            }}</small>
            <b>{{
              i < run.step
                ? demo !== null
                  ? "DEMO"
                  : "SUCCESS"
                : i === run.step
                  ? run.result
                    ? "MISS"
                    : "NEXT"
                  : ""
            }}</b>
          </div>
        </section>
        <section
          class="box pad"
          @lostpointercapture="update($event.pointerId, [])"
          @contextmenu.prevent
        >
          <h3>
            输入控制
            <span>{{
              device === "pad" && pad
                ? "手柄已连接"
                : ["U", "L", "D", "R"].map(hint).join(" ")
            }}</span>
          </h3>
          <div class="keypad">
            <div
              class="stick"
              @pointerdown.prevent="touch"
              @pointermove="touch"
            >
              <span
                v-for="n in [7, 8, 9, 4, 5, 6, 1, 2, 3]"
                :class="{ lit: n === dir }"
                ><CommandIcon :code="n"
              /></span>
            </div>
            <div class="keys">
              <button
                v-for="k in inputButtons"
                :aria-label="labels[k]"
                :class="[k, { lit: held.includes(k) }]"
                @pointerdown.prevent="attack($event, k)"
              >
                <CommandIcon :code="k" /><small>{{ hint(k) }}</small>
              </button>
              <button
                class="rush"
                :class="{ lit: held.includes('DRC') }"
                @pointerdown.prevent="attack($event, 'DRC')"
              >
                <CommandIcon code="DRC" /> 绿冲 · {{ hint("DRC") }}
              </button>
            </div>
          </div>
        </section>
      </div>
      <TrialTiming
        v-if="active?.group === 0"
        :who="who"
        :level="active.level"
        :index="active.trialIndex"
      />
      <details>
        <summary>按键与判定规则 · 60 帧 / 秒</summary>
        <p v-if="route[0]?.source">
          标有 TC 的派生可从上一键后第 1F
          开始输入，提前按不会提前收招。其余按示范间隔前后 4F
          判定，不代表游戏取消窗口。派生按键未指定方向时可保持上一方向。P、K
          可任选强度，PP、KK 需在 2F 内按两个不同强度。方括号内方向通常提前蓄力
          30F，按键按住至提示结束。DI 同按重拳重脚，DR 前前并按双中键，DRC
          也可前前。按面向右练习，不模拟换边、命中状态或资源。
        </p>
        <p>
          {{
            modern
              ? "现代操作按角色帧表匹配轻、中、重、必杀和辅助键。辅助需按住再按攻击键，连段仍需逐步输入。"
              : "经典操作使用轻中重拳和轻中重脚。"
          }}按
          {{ hint("Retry") }} 重试。触屏可在方向盘上滑动，同时用另一只手点攻击。
        </p>
        <p>
          绿冲取消用回中或前方向加
          {{
            hint("DRC")
          }}，也可以快速前前。键盘方向键在未分配其他功能时可用，手柄左摇杆始终控制方向。
        </p>
        <p>
          连段面板相对上一招实际启动计帧，绿色节奏条相对上一按键计帧。目押可提前
          4F 缓冲。≈ 表示按 FAT
          命中停顿、确认窗口、硬直和绿冲帧差估算。绿冲攻击加
          4F。以近身、普通命中、资源充足为前提，不计算推远、浮空与特殊状态。
        </p>
        <p>
          跳攻起手先按 ↗ 或
          ↑，松开方向后仍可按空中攻击。起跳到攻击、攻击到落地技按对应示范前后各
          4F 练习，未模拟跳跃高度与碰撞。
          练习采用严格方向顺序。四分之一圈从斜方向到攻击限 12F，末方向到攻击限
          5F，前前限 11F。按键容差和取消窗口未逐招实机校准。
        </p>
      </details>
    </template>
  </section>
</template>
<style scoped>
.choose .routes {
  display: flex;
  align-items: center;
  gap: 8px;
  text-align: left;
  font: 600 14px system-ui;
}
.routes span,
.routes small {
  flex: none;
  color: var(--gold);
}
.routes b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}
.sequence .step b {
  overflow-wrap: anywhere;
  min-width: 0;
}
.compare p {
  color: var(--sub);
  line-height: 1.6;
  overflow-wrap: anywhere;
  font-size: 14px;
}
.compare button {
  background: var(--gold);
  color: #221627;
  font-weight: 700;
  border-radius: 8px;
}
@media (max-width: 700px) {
  .choose {
    flex-wrap: wrap;
  }
  .choose .routes {
    flex-basis: 100%;
  }
  .choose > button:not(.routes) {
    flex: 1;
  }
}

.practice {
  --aqua: #68efcf;
  --line: #41384e;
  --ink: #14101e;
  font-variant-numeric: tabular-nums;
  margin-top: 18px;
}
.topline,
.choose,
.score,
.record,
.step,
.checkrow,
h3 {
  display: flex;
  align-items: center;
  gap: 10px;
}
h2,
h3 {
  margin: 0;
}
h2 {
  font-size: 21px;
  margin-right: auto;
}
.topline button,
.choose button:not(.routes) {
  color: var(--gold);
  padding: 0 10px;
  background: #2e243a;
  border-radius: 9px;
  min-height: 36px;
}
.choose > button:not(.routes) {
  flex-shrink: 0;
}
.choose {
  margin: 12px 0;
}
.modeTools {
  display: flex;
  align-items: center;
  gap: inherit;
}
.order {
  display: flex;
  gap: 2px;
  border: 1px solid #51415f;
  border-radius: 9px;
  padding: 2px;
  background: var(--ink);
}
.choose .order button:not(.routes) {
  background: transparent;
  color: var(--sub);
  border-radius: 6px;
  min-height: 30px;
  padding: 0 8px;
  font-size: 13px;
  white-space: nowrap;
}
.choose .order button:hover {
  color: white;
}
.choose .order button[aria-pressed="true"] {
  color: #21172a;
  background: var(--gold);
  font-weight: 700;
}
.choose :deep(.routes) {
  min-width: 0;
  flex: 1 1 0;
  background: #231d30;
  color: #fff;
  border: 1px solid #534163;
  padding: 12px;
  border-radius: 9px;
  font:
    bold 15px ui-monospace,
    monospace;
}
.layout {
  display: grid;
  grid-template-columns: 0.65fr 1.3fr 1.25fr;
  grid-template-areas: "history sequence rhythm" "receipt receipt pad";
  gap: 12px;
  align-items: stretch;
}
.box {
  background: linear-gradient(125deg, #282033, #1d1827);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 14px;
  min-width: 0;
}
.history {
  display: flex;
  flex-direction: column;
  height: 305px;
  overflow: hidden;
  grid-area: history;
  background: #191422;
}
.historyRows {
  overflow-y: auto;
  overscroll-behavior: contain;
}
.sequence {
  grid-area: sequence;
}
.receipt {
  grid-area: receipt;
}
.pad {
  grid-area: pad;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}
h3 {
  font-size: 14px;
  letter-spacing: 1px;
  justify-content: space-between;
  margin-bottom: 10px;
}
h3 span,
.score span,
small {
  font-size: 12px;
  color: #bcb0c9;
  font-weight: 500;
  letter-spacing: 0;
}
.step {
  border: 1px solid transparent;
  min-height: 54px;
  padding: 5px 8px;
  margin: 3px 0;
  border-radius: 3px;
  background: #181420;
  color: #d0c6dd;
}
.step em {
  font: bold 12px monospace;
  color: #9485a8;
}
.step b {
  font:
    800 17px ui-monospace,
    monospace;
  min-width: 50px;
}
.step small {
  text-align: right;
  margin-left: auto;
  line-height: 1.45;
}
.live {
  color: #ffcd83;
  border-color: currentColor;
  background: linear-gradient(100deg, #5d3f29, #312531);
}
.step.pulse {
  background: #195548;
  color: white;
}
.done em,
.done b,
.passed b {
  color: var(--aqua);
}
.done {
  border-color: var(--aqua);
}
.wrong,
.miss,
.MISS strong,
.MISS .hint {
  color: #ff8995;
}
.glyphs {
  display: flex;
  align-items: center;
  gap: 3px;
}
.glyphs .lit {
  background: #147466;
  outline: 2px solid var(--aqua);
  border-radius: 4px;
}
.record {
  --icon-size: 20px;
  height: 26px;
  gap: 6px;
}
.record small,
.checkrow small {
  margin-left: auto;
}
.record:first-of-type {
  color: var(--gold);
}
.rhythm {
  grid-area: rhythm;
  display: flex;
  flex-direction: column;
  justify-content: center;
  background: #292235;
}
.score {
  justify-content: space-between;
  flex-wrap: wrap;
}
.score strong {
  font: italic 900 clamp(26px, 3vw, 42px)/1 system-ui;
  letter-spacing: -1px;
}
.READY strong,
.WAIT strong {
  color: var(--gold);
}
.DEMO strong,
.NOW strong,
.COMBO strong {
  color: var(--aqua);
}
.beat {
  display: flex;
  gap: 2px;
  margin: 22px 0 15px;
  height: 38px;
}
.beat i {
  background: #524660;
  flex: 1;
  transform: skew(-6deg);
  border-radius: 2px;
}
.beat .valid {
  background: var(--aqua);
}
.beat .past {
  opacity: 0.5;
}
.beat .cursor {
  background: white;
  outline: 1px solid #15111c;
  transform: skew(-6deg) scaleY(1.32);
}
.hint {
  font-size: 13px;
  line-height: 1.6;
}
.checkrow {
  height: 41px;
  padding: 0 10px;
  background: #16131e;
  border-bottom: 1px solid #372f42;
}
.checkrow b {
  min-width: 74px;
  text-align: right;
  font: italic 900 15px system-ui;
  color: var(--gold);
}
.passed {
  background: linear-gradient(100deg, #1d242d, #19403e);
}
.passed b {
  color: var(--aqua);
}
.waiting {
  opacity: 0.48;
}
.lit {
  color: var(--aqua);
}
.keypad {
  display: flex;
  justify-content: center;
  gap: 14px;
  align-items: center;
}
.stick,
.keys {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px;
  flex: 1;
}
.stick {
  padding: 5px;
  aspect-ratio: 1;
  border-radius: 20px;
  background: #130f1c;
  max-width: 170px;
  cursor: crosshair;
}
.stick > span {
  --icon-size: clamp(18px, 3vw, 25px);
  display: grid;
  place-items: center;
  font-size: 21px;
  border-radius: 10px;
}
.stick .lit {
  background: #214344;
}
.keys button {
  --icon-size: clamp(25px, 3.5vw, 36px);
  display: grid;
  justify-items: center;
  align-content: center;
  gap: 2px;
  background: #15111d;
  border: 1px solid #4b4159;
  border-radius: 10px;
  padding: 3px 0;
  min-height: 0;
}
.keys small {
  display: block;
  font-size: 11px;
  color: #e3dceb;
}
.keys .rush {
  --icon-size: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--aqua);
  grid-column: 1/-1;
  min-height: 36px;
}
.keys .lit {
  outline: 2px solid white;
  transform: translateY(2px);
  filter: brightness(1.25);
}
details {
  color: var(--sub);
  font-size: 13px;
  margin-top: 15px;
  cursor: pointer;
}
@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr 1fr;
    grid-template-areas: "sequence history" "rhythm rhythm" "receipt pad";
  }
  .rhythm {
    padding: 12px 16px;
  }
  .beat {
    height: 22px;
    margin: 10px 0;
  }
}
@media (max-width: 690px) {
  .practice {
    margin-top: 8px;
  }
  .topline,
  .choose {
    gap: 5px;
  }
  h2 {
    font-size: 17px;
  }
  .topline button,
  .choose button:not(.routes) {
    font-size: 12px;
    padding: 0 7px;
  }
  .choose {
    margin: 7px 0;
  }
  .choose :deep(.routes) {
    font-size: 13px;
    padding: 9px;
  }
  .layout {
    grid-template-columns: minmax(0, 1fr) 103px;
    grid-template-areas: "sequence history" "rhythm rhythm" "receipt receipt" "pad pad";
    gap: 7px;
  }
  .box {
    padding: 9px;
  }
  h3 {
    font-size: 12px;
    margin-bottom: 6px;
  }
  .step {
    min-height: 39px;
    gap: 5px;
    padding: 2px 4px;
  }
  .step b {
    font-size: 14px;
    min-width: 0;
  }
  .step small {
    font-size: 10px;
  }
  .step .glyphs {
    --icon-size: 18px;
    gap: 1px;
  }
  .record {
    --icon-size: 16px;
    gap: 2px;
    height: 18px;
    font-size: 13px;
  }
  .record .glyphs {
    gap: 1px;
  }

  .record small {
    font-size: 10px;
  }
  .beat {
    height: 17px;
    margin: 7px 0;
  }
  .hint {
    font-size: 12px;
  }
  .checkrow {
    height: 29px;
  }
  .checkrow b {
    font-size: 13px;
  }
  .stick,
  .keys {
    max-width: 138px;
  }
  .pad {
    position: relative;
    background: #241e2e;
    z-index: 1;
  }
  .receipt {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 2px;
  }
  .receipt h3 {
    grid-column: 1/-1;
  }
  .checkrow {
    gap: 1px;
    padding: 0 4px;
  }
  .checkrow b {
    min-width: 0;
    font-size: 11px;
  }
  .checkrow small {
    font-size: 10px;
    margin-right: 4px;
  }
  .checkrow .glyphs {
    gap: 0;
  }
  .checkrow {
    --icon-size: 18px;
  }
  .history {
    height: 188px;
  }
  .pad h3 {
    display: none;
  }
}
.keys .Assist {
  grid-column: span 2;
  aspect-ratio: auto;
  border-radius: 12px;
}
.topline {
  flex-wrap: wrap;
}
.setKeys {
  border: 1px solid #765776;
}
.keys button small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 46px;
  margin: auto;
}
@media (max-width: 520px) {
  .topline h2 {
    font-size: 15px;
  }
  .topline button {
    font-size: 11px;
    padding: 0 5px;
  }
}
@media (max-width: 420px) {
  .receipt {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 400px) {
  .choose {
    flex-wrap: wrap;
  }
  .choose :deep(.routes) {
    flex-basis: 100%;
  }
  .choose > button:not(.routes) {
    flex: 1;
  }
}

@media (max-width: 470px) {
  .step {
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 2px 5px;
    padding: 4px;
  }
  .step em {
    grid-row: span 2;
  }
  .step .glyphs {
    grid-area: 2/2;
  }
  .step small {
    grid-area: 1/3/3/4;
  }
}
@media (min-width: 901px) and (max-height: 800px) {
  .practice {
    margin-top: 8px;
  }
  .choose {
    margin: 7px 0;
  }
  .box {
    padding: 10px;
  }
  .step {
    min-height: 45px;
  }
  .record {
    height: 23px;
  }
  .keys button {
    --icon-size: 28px;
  }
  .keys .rush {
    --icon-size: 19px;
  }
  .stick {
    max-width: 150px;
  }
}
@media (max-width: 910px) {
  .choose {
    gap: 5px;
  }
  .choose .order button:not(.routes) {
    padding: 0 5px;
    font-size: 12px;
  }
}
@media (max-width: 700px) {
  .choose .routes {
    flex: 1 0 100%;
  }
}
@media (max-width: 460px) {
  .modeTools {
    flex: 1 0 245px;
  }
  .order {
    flex: 1;
  }
  .choose .order button:not(.routes) {
    flex: 1;
  }
  .choose button:not(.routes) {
    white-space: nowrap;
  }
}
.sequence,
.receipt {
  max-height: 305px;
  overflow: auto;
}
@media (min-width: 691px) and (max-height: 800px) {
  .history {
    height: 224px;
  }
  .sequence,
  .receipt {
    max-height: 224px;
  }
}
.step .glyphs,
.checkrow .glyphs {
  flex-wrap: wrap;
  min-width: 0;
}
.step b {
  overflow-wrap: anywhere;
}
.step small {
  flex: none;
}
.checkrow {
  height: auto;
  min-height: 36px;
}
</style>
