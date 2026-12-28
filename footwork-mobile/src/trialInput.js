import trials from "./trials.json" with { type: "json" };
import beats from "./trialBeats.json" with { type: "json" };

// Each beat stores frames since the previous input and a direction/button
// expression. ~ marks a follow-up, :N a sampled hold (capped at 40F).
const index = new Map();
for (const [who, levels] of Object.entries(trials)) {
  const entries = new Map();
  levels.forEach((list, l) =>
    list.forEach((code, i) => {
      entries.set(code.toUpperCase(), { code, data: beats[who][l][i] });
    }),
  );
  index.set(who, entries);
}

function superInputs(frames) {
  const supers = [
    ...new Set(
      frames
        .filter((f) => !f.group && f.tag === "超必杀")
        .map((f) => f.cmd.split(" ")[0])
        .filter((c) => /^\d+[PK]$/.test(c)),
    ),
  ];
  if (frames[0].c === "Dee Jay") supers.splice(1, 0, "236236HP");
  return supers.map((s) =>
    s.replace(/^4646/, "[4]646").replace("42684268", "720"),
  );
}
export function sampledRoute(text, frames, location) {
  const who = frames[0]?.c;
  const entry = index.get(who)?.get(
    text
      .trim()
      .replace(/[\s,，→×>＞]+/g, " ")
      .toUpperCase(),
  );
  if (!entry) return;
  const data = location
    ? beats[who][location.level][location.trialIndex]
    : entry.data;
  const supers = superInputs(frames);
  let normalChain = false;
  return data.map(([gap, raw], i) => {
    const [label, duration] = raw.split(":");
    const cmd = label.replace(/^~/, "");
    // Only normal strings accept early taps. Special and stance follow-ups
    // also use ~, but may require a delay.
    const follow = label.startsWith("~");
    normalChain = (!follow || normalChain) && /^(?:j\.|[1-9])?[LMH][PK]$/.test(cmd);
    const buffered = follow && normalChain;
    const clean = cmd
      .replace(/^j\./, "")
      .replace(/\[([A-Z0-9]+)\]/g, (s, v) => (/^\d+$/.test(v) ? s : v))
      .replace(/SA([123])/, (_, n) => supers[n - 1]);
    const input = { DI: "HP+HK", DR: "66MP+MK", DRC: "MP+MK" }[clean] || clean;
    const [, dirs, keys] = /^(\[\d\]\d+|\d*)(.*)$/.exec(input);
    const hold = duration
      ? Math.max(1, Math.min(+duration - 4, (data[i + 1]?.[0] ?? 99) - 4))
      : 0;
    return {
      source: entry.code,
      cmd,
      dirs,
      keys,
      gap,
      hold,
      charge:
        dirs.startsWith("[") &&
        gap &&
        data[i - 1][1] === "5HP" &&
        dirs.startsWith("[2]")
          ? Math.min(30, gap - 4)
          : 30,
      type: hold
        ? "按住 " + hold + "F"
        : label.startsWith("~")
          ? "派生"
          : !i
            ? "起手"
            : cmd.startsWith("j.")
              ? "空中"
              : dirs.includes("[")
                ? "蓄力"
                : !keys
                  ? "移动"
                  : "示范",
      buffered,
      min: buffered ? 1 : gap ? Math.max(1, gap - 4) : 0,
      max: gap ? gap + 4 : 0,
      ready: buffered ? gap : 0,
      estimated: true,
    };
  });
}

export function keyMatch(expected, pressed) {
  if (new Set(pressed).size !== pressed.length) return false;
  if (/^(P+|K+)$/.test(expected))
    return (
      pressed.length === expected.length &&
      pressed.every((k) => k.endsWith(expected[0]))
    );
  const keys = expected.split("+");
  return (
    keys.length === pressed.length && keys.every((k) => pressed.includes(k))
  );
}

function charged(path, frame, dir, minimum) {
  const valid = dir === "4" ? [1, 4, 7] : [1, 2, 3];
  let start;
  for (const p of path) {
    if (valid.includes(p.dir)) start ??= p.frame;
    else {
      if (
        start !== undefined &&
        p.frame - start >= minimum &&
        frame - p.frame <= 22
      )
        return true;
      start = undefined;
    }
  }
  return false;
}
export function directionMatch(step, path, frame) {
  const dir = path.at(-1)?.dir ?? 5;
  let pattern = step.dirs;
  if (step.cmd === "DRC") return dir === 5 || dir === 6;
  if (!pattern) return true;
  if (pattern.startsWith("[")) {
    if (!charged(path, frame, pattern[1], step.charge ?? 30)) return false;
    pattern = pattern.slice(3);
    if (pattern === "8") return dir >= 7;
    if (pattern === "6") return [3, 6, 9].includes(dir);
  }
  if (pattern.length === 1) {
    if (pattern === "2") return dir <= 3;
    if (pattern === "5") return dir === 5 || dir === 4 || dir === 6;
    if (pattern === "9" && !step.keys) return dir >= 8;
    return dir === +pattern;
  }
  const recent = path.filter((p) => p.dir !== 5 && frame - p.frame <= 40);
  const seq = recent.map((p) => p.dir).join("");
  if (pattern === "360" || pattern === "720") {
    const ring = "63214789";
    let sum = 0;
    for (let i = 1; i < seq.length; i++) {
      const delta = (ring.indexOf(seq[i]) - ring.indexOf(seq[i - 1]) + 8) % 8;
      if (delta === 4) sum = 0;
      else sum += delta > 4 ? delta - 8 : delta;
    }
    return Math.abs(sum) >= (pattern === "360" ? 6 : 14);
  }
  if (pattern === "29") return /[123][1-9]*[789]$/.test(seq);
  if (pattern === "66" || pattern === "22") {
    const end = path.slice(-3);
    return (
      end.length === 3 &&
      end[0].dir === +pattern[0] &&
      end[1].dir === 5 &&
      end[2].dir === end[0].dir &&
      end[2].frame - end[0].frame <= 12 &&
      frame - end[2].frame <= 5
    );
  }
  const suffix = seq.replace(/[789]$/, "");
  return (
    frame - (recent.at(-1)?.frame ?? -100) <= 6 &&
    (suffix.endsWith(pattern) || (pattern === "623" && /63?236?$/.test(suffix)))
  );
}

export function trialGlyphs(step) {
  const keys = step.keys;
  const buttons = /^(P+|K+)$/.test(keys)
    ? ["L", "M", "H"].slice(0, keys.length).map((s) => s + keys[0])
    : keys.split("+").filter(Boolean);
  const motion = step.dirs
    .replace(/[\[\]]/g, "")
    .replace("360", "6321478")
    .replace("720", "632147896321478");
  return [...motion, ...(step.assist ? ["Assist"] : []), ...buttons];
}

// Only expose a modern target combo when the character's move list specifies
// the full string. A follow-up often uses a different key from the normal.
export function modernChain(steps, frames) {
  if (!steps[0]?.source || !steps.some((s) => s.type === "派生")) return;
  const moves = steps.filter((s) => s.keys);
  const normalize = (s) =>
    s.replace(/^j\./, "8").replace(/^[58](?=[LMH][PK]$)/, "");
  const name = moves.map((s) => normalize(s.cmd)).join(">");
  const match = frames.find(
    (f) =>
      !f.group &&
      f.modern &&
      f.cmd.split(" > ").map(normalize).join(">") === name,
  );
  if (!match) return;
  const tokens = match.modern.split(" > ");
  if (tokens.length !== moves.length) return;
  const out = [];
  for (const step of steps) {
    if (!step.keys) {
      out.push(step);
      continue;
    }
    const m = /^(?:(b|f|u|d|df|db)\+)?(Auto )?([LMH])$/.exec(tokens.shift());
    if (!m) return;
    const dirs = { b: "4", f: "6", d: "2", df: "3", db: "1" }[m[1]] || "";
    const keys = { L: "Light", M: "Medium", H: "Heavy" }[m[3]];
    out.push({
      ...step,
      dirs,
      keys,
      assist: !!m[2],
      cmd: (m[2] ? "助+" : dirs) + m[3],
    });
  }
  return out;
}
