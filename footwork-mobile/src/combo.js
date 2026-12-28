import { sampledRoute } from "./trialInput.js";
import { jumpTimings } from "./jumpTimings.js";
// All intervals include both endpoints. Frame zero is the first input.
// Buffered inputs do not advance the next move's actual execution time.
export const examples = ["2LK 2LP 5LP 214LK", "2MP DRC 5MK 2HP"];
export const buttons = ["LP", "MP", "HP", "LK", "MK", "HK"];
const buffer = 4;
const first = (value) =>
  /^\d+(?:\(\d+\))*$/.test(value) ? parseInt(value, 10) : NaN;
// The extra takeoff beat is implicit in the saved j. notation.
export function routeCode(steps) {
  if (steps[0]?.source) return steps[0].source;
  return steps
    .filter((s) => s.cmd !== "起跳")
    .map((s) => s.cmd)
    .join(" ");
}
export function parseRoute(text, frames, location) {
  try {
    return frameRoute(text, frames);
  } catch (error) {
    const sample = sampledRoute(text, frames, location);
    if (sample) return sample;
    throw error;
  }
}
function frameRoute(text, frames) {
  const codes = text
    .trim()
    .toUpperCase()
    .split(/[\s,，→×>＞]+/)
    .filter(Boolean);
  if (codes.length < 2 || codes.length > 12)
    throw Error("请输入 2 到 12 步指令");
  codes[0] = codes[0].replace(/^[89](?=[LMH][PK]$)/, "J.");
  const jumping = /^J\.[LMH][PK]$/.test(codes[0]);
  if (jumping) codes[0] = "j." + codes[0].slice(2);
  const sample =
    jumping && jumpTimings[frames[0]?.c]?.[codes.slice(0, 2).join(" ")];
  if (jumping && !sample) throw Error("暂无这组跳攻和落地技的示范时点");
  const moves = codes.map((cmd, i) => {
    if (!i && jumping) return { cmd };
    if (cmd === "DRC" && i > 0 && i < codes.length - 1) return { cmd };
    const m = frames.find((x) => x.cmd === cmd && !x.group);
    if (
      !m ||
      !/^(2|5|214|236)[LMH][PK]$/.test(cmd) ||
      !Number.isInteger(m.start)
    )
      throw Error(cmd + " 暂无可用的地面输入数据");
    if (cmd.length > 3 && (i !== codes.length - 1 || m.tag !== "必杀技"))
      throw Error("目前只支持用 214 或 236 必杀技收尾");
    return m;
  });
  const steps = moves.map((m, i) => {
    if (jumping && i < 2) {
      // Demo timings are samples, not frame advantage or true combo limits.
      const centre = sample[i];
      return {
        cmd: m.cmd,
        type: i ? "落地" : "空中",
        min: centre - 4,
        max: centre + 4,
        ready: 0,
        estimated: true,
      };
    }
    if (!i) return { cmd: m.cmd, type: "起手", min: 0, max: 0, ready: 0 };
    const prev = moves[i - 1],
      from = prev.cmd;
    function window(type, min, max, ready, estimated = false) {
      if (![min, max, ready].every(Number.isInteger) || max < min)
        throw Error(from + " → " + m.cmd + " 缺少时序数据或无法衔接");
      return { cmd: m.cmd, type, min, max, ready, estimated };
    }
    if (from === "DRC") {
      if (m.cmd === "DRC") throw Error("绿冲后需要普通技");
      const advantage = first(moves[i - 2].rushHit);
      if (
        !Number.isFinite(advantage) ||
        advantage < m.start ||
        m.cmd.length !== 3
      )
        throw Error("绿冲后的帧差不足或缺少数据");
      return window("绿冲出招", 0, 9 + advantage - m.start, 9, true);
    }
    const hit = prev.start - 1,
      stop = first(prev.hitstop),
      resume = hit + stop + 1;
    if (m.cmd === "DRC" || m.cmd.length > 3) {
      if (!prev.cancel?.includes("sp")) throw Error(from + " 不能必杀取消");
      const last = hit + first(prev.confirm) - 1;
      if (m.cmd === "DRC")
        return window(
          "绿冲取消",
          Math.max(1, hit - buffer),
          last,
          resume,
          true,
        );
      const stun = first(prev.hitstun) + (moves[i - 2]?.cmd === "DRC" ? 4 : 0);
      if (stun < m.start) throw Error("命中硬直不足以接 " + m.cmd);
      return window(
        "必杀取消",
        Math.max(1, hit - buffer),
        Math.min(last, resume + stun - m.start),
        resume,
        true,
      );
    }
    if (
      prev.cancel?.includes("ch") &&
      /^2L[PK]$/.test(m.cmd) &&
      /^2L[PK]$/.test(from)
    ) {
      return window(
        "连打取消",
        Math.max(1, hit - buffer),
        resume +
          Math.min(first(prev.active) - 1, first(prev.hitstun) - m.start),
        resume,
        true,
      );
    }
    const ready = first(prev.total) + stop;
    const advantage =
      (typeof prev.hit === "number" ? prev.hit : NaN) +
      (moves[i - 2]?.cmd === "DRC" ? 4 : 0);
    if (advantage < m.start) throw Error(from + " 命中帧差不足以接 " + m.cmd);
    return window(
      "目押衔接",
      ready - buffer,
      ready + advantage - m.start,
      ready,
    );
  });
  if (jumping)
    steps.unshift({ cmd: "起跳", type: "起手", min: 0, max: 0, ready: 0 });
  return steps;
}
export function routesFor(who, db) {
  const frames = db.frames.filter((f) => f.c === who);
  const routes = new Map();
  const candidates = [
    ...(who === "Elena" ? examples : []),
    ...db.combos.filter((c) => c.c === who).map((c) => c.cmd),
    "2LK 2LP",
    "2LP 2LP",
    "5MP 2LP",
    "5LP 2LP",
  ];
  for (const text of candidates) {
    try {
      const route = parseRoute(text, frames);
      routes.set(routeCode(route), route);
    } catch {
      /* Library also contains air, stance and target combos. */
    }
  }
  return routes;
}
export function trial() {
  return { step: 0, base: 0, last: null, result: "", reason: "", times: [] };
}
export function bounds(run, step) {
  return {
    open: step.buffered ? run.last + 1 : Math.max(run.last + 1, run.base + step.min),
    close: run.base + step.max,
  };
}
export function judge(run, route, frame, cmd) {
  if (run.result) return;
  const step = route[run.step];
  const { open, close } = bounds(run, step);
  function fail(reason) {
    run.reason = reason;
    run.result = "miss";
  }
  if (run.step && frame > close)
    return fail(
      cmd ? "晚了 " + (frame - close) + "F" : "超时 · 未输入 " + step.cmd,
    );
  if (!cmd) return;
  if (cmd !== step.cmd) return fail("需要 " + step.cmd + "，输入了 " + cmd);
  if (run.step && frame < open) return fail("早了 " + (open - frame) + "F");
  run.times.push(run.step ? frame - run.base : 0);
  run.base = Math.max(frame, run.base + step.ready);
  run.last = frame;
  run.step++;
  if (run.step === route.length) run.result = "success";
}

// Direction changes are separate from button edges. Holding down before a
// quarter circle is valid; the time limit starts when leaving down.
export function motion(path, frame) {
  const dirs = path.filter((p) => p.dir !== 5).slice(-3);
  if (
    dirs.length !== 3 ||
    frame - dirs[1].frame > 12 ||
    frame - dirs[2].frame > 5
  )
    return "";
  const code = dirs.map((p) => p.dir).join("");
  return ["214", "236"].includes(code) ? code : "";
}
export function command(path, frame, button, airborne = false) {
  if (airborne) return "j." + button;
  const dir = path.at(-1)?.dir ?? 5;
  if (button === "DRC") return [5, 6].includes(dir) ? "DRC" : dir + "+DRC";
  return (
    (motion(path, frame) ||
      ([1, 2, 3].includes(dir) ? 2 : [4, 5, 6].includes(dir) ? 5 : dir)) +
    button
  );
}
export function dash(path) {
  const [a, b, c] = path.slice(-3);
  return (
    a?.dir === 6 && b?.dir === 5 && c?.dir === 6 && c.frame - a.frame <= 11
  );
}

// Sample the centre of each legal window using the same buffer as live play.
export function demoSchedule(route) {
  const r = trial();
  return route.map((step) => {
    const { open, close } = bounds(r, step);
    const frame = step.source
      ? (r.last ?? 0) + step.gap
      : r.step
        ? Math.round((open + close) / 2)
        : 0;
    judge(r, route, frame, step.cmd);
    return frame;
  });
}
