import { buttons } from "./combo.js";

export const storageKey = "combo.mapping.v1";
export const modes = ["经典", "现代"];
export const slots = ["默认", "自定义 1", "自定义 2", "自定义 3", "自定义 4"];
export function activeProfile(settings) {
  const { mode, selected, profiles } = settings;
  return profiles[mode][selected[mode]];
}
export const padNames = [
  "A",
  "B",
  "X",
  "Y",
  "LB",
  "RB",
  "LT",
  "RT",
  "View",
  "Menu",
  "LS",
  "RS",
  "↑",
  "↓",
  "←",
  "→",
];
export const labels = {
  U: "上",
  D: "下",
  L: "左",
  R: "右",
  LP: "轻拳",
  MP: "中拳",
  HP: "重拳",
  LK: "轻脚",
  MK: "中脚",
  HK: "重脚",
  Light: "轻攻击",
  Medium: "中攻击",
  Heavy: "重攻击",
  SP: "必杀技",
  Assist: "辅助",
  DRC: "斗气格挡 / 绿冲",
  Retry: "重试",
};
export const short = { Light: "L", Medium: "M", Heavy: "H", Assist: "辅助" };
export const modernButtons = ["Light", "Medium", "Heavy", "SP", "Assist"];
export const actions = (modern) => [
  "U",
  "D",
  "L",
  "R",
  ...(modern ? modernButtons : buttons),
  "DRC",
  "Retry",
];
export function defaults(modern) {
  const keyboard = {
    U: "KeyW",
    D: "KeyS",
    L: "KeyA",
    R: "KeyD",
    DRC: "Space",
    Retry: "KeyR",
  };
  const pad = { U: 12, D: 13, L: 14, R: 15, Retry: 8 };
  if (modern) {
    Object.assign(keyboard, {
      Light: "KeyU",
      Medium: "KeyI",
      Heavy: "KeyO",
      SP: "KeyJ",
      Assist: "KeyK",
    });
    Object.assign(pad, {
      Light: 2,
      Medium: 0,
      Heavy: 1,
      SP: 3,
      Assist: 7,
      DRC: 5,
    });
  } else {
    Object.assign(keyboard, {
      LP: "KeyU",
      MP: "KeyI",
      HP: "KeyO",
      LK: "KeyJ",
      MK: "KeyK",
      HK: "KeyL",
    });
    Object.assign(pad, { LK: 0, MK: 1, LP: 2, MP: 3, DRC: 4, HP: 5, HK: 7 });
  }
  return { modern, keyboard, pad };
}
function validProfile(p, modern) {
  if (p?.modern !== modern) return false;
  const keys = actions(modern);
  const valid = (device, test) => {
    const codes = keys.map((k) => p[device]?.[k]).filter((v) => v !== null);
    return codes.every(test) && new Set(codes).size === codes.length;
  };
  return (
    valid("keyboard", (v) => typeof v === "string" && !!v) &&
    valid("pad", (v) => Number.isInteger(v) && !!padNames[v])
  );
}
export function readSettings(raw) {
  const result = {
    version: 2,
    mode: 0,
    selected: [0, 0],
    profiles: modes.map((_, mode) => slots.map(() => defaults(mode === 1))),
  };
  let saved;
  try {
    saved = JSON.parse(raw);
  } catch {
    return result;
  }
  if (!Array.isArray(saved?.profiles)) return result;
  if (saved.version === 2) {
    result.mode = saved.mode === 1 ? 1 : 0;
    result.profiles.forEach((group, mode) => {
      const selected = saved.selected?.[mode];
      if (Number.isInteger(selected) && group[selected])
        result.selected[mode] = selected;
      group.forEach((_, slot) => {
        const p = saved.profiles[mode]?.[slot];
        if (validProfile(p, mode === 1)) group[slot] = p;
      });
    });
  } else {
    // Old slots 0/1 were classic/modern. The shared custom slots stored their own mode.
    saved.profiles.slice(0, 6).forEach((p, i) => {
      const mode = i < 2 ? i : Number(p?.modern === true);
      const slot = i < 2 ? 0 : i - 1;
      if (!validProfile(p, mode === 1)) return;
      result.profiles[mode][slot] = p;
      if (i === saved.active) {
        result.mode = mode;
        result.selected[mode] = slot;
      }
    });
  }
  return result;
}
export function bind(map, action, code) {
  const other = Object.keys(map).find((k) => map[k] === code && k !== action);
  if (code != null && other) map[other] = map[action];
  map[action] = code;
  return code != null ? other : null;
}
export const keyName = (code) =>
  ({
    Space: "空格",
    ArrowUp: "↑",
    ArrowDown: "↓",
    ArrowLeft: "←",
    ArrowRight: "→",
    ShiftLeft: "左 Shift",
    ShiftRight: "右 Shift",
  })[code] ||
  code?.replace(/^(Key|Digit)/, "") ||
  "—";
export function keyboardMap(profile) {
  const map = new Map();
  for (const k of actions(profile.modern)) {
    const code = profile.keyboard[k];
    if (code) map.set(code, k);
  }
  for (const [action, arrow] of Object.entries({
    U: "ArrowUp",
    D: "ArrowDown",
    L: "ArrowLeft",
    R: "ArrowRight",
  })) {
    if (profile.keyboard[action] && !map.has(arrow)) map.set(arrow, action);
  }
  return map;
}
export function standardPad() {
  try {
    return Array.from(navigator.getGamepads?.() || []).find(
      (p) => p?.mapping === "standard",
    );
  } catch {
    return null;
  }
}
export function padActions(g, profile) {
  if (!g) return [];
  const keys = actions(profile.modern).filter(
    (k) => profile.pad[k] != null && g.buttons[profile.pad[k]]?.pressed,
  );
  if (Math.abs(g.axes[0]) > 0.5) keys.push(g.axes[0] > 0 ? "R" : "L");
  if (Math.abs(g.axes[1]) > 0.5) keys.push(g.axes[1] > 0 ? "D" : "U");
  return keys;
}

// Translate only the supported ground inputs in this character's FAT snapshot.
export function modernInputs(frames) {
  const inputs = new Map();
  for (const f of frames) {
    if (!f.group && /^8[LMH][PK]$/.test(f.cmd)) {
      const air = /^(?:Auto )?u\+(?:Auto )?([LMH])$/.exec(f.modern);
      if (air)
        inputs.set("j." + f.cmd.slice(1), [
          {
            dir: "8",
            auto: f.modern.includes("Auto"),
            key: { L: "Light", M: "Medium", H: "Heavy" }[air[1]],
          },
        ]);
      continue;
    }
    if (f.group || !f.modern || !/^(2|5|214|236)[LMH][PK]$/.test(f.cmd))
      continue;
    const options = [];
    for (const token of f.modern.split(" / ")) {
      const match =
        /^(?:(Auto )|(?:(d|df|db|b|f|qcf|qcb)\+))?(L|M|H|SP)( \(chain\))?$/.exec(
          token,
        );
      if (!match) continue;
      const [, auto, dir, key, chain] = match;
      options.push({
        auto: !!auto,
        dir:
          { d: "2", df: "3", db: "1", b: "4", f: "6", qcf: "236", qcb: "214" }[
            dir
          ] || "5",
        key: { L: "Light", M: "Medium", H: "Heavy" }[key] || key,
        chain: !!chain,
      });
    }
    if (options.length) inputs.set(f.cmd, options);
  }
  return inputs;
}
export function modernOption(inputs, cmd, index) {
  return inputs.get(cmd)?.find((m) => !m.chain || index > 0);
}
export function modernCommand(inputs, dir, quarter, key, assist, index) {
  const matches = [];
  for (const [cmd, options] of inputs) {
    for (const m of options) {
      if (m.auto !== assist || m.key !== key || (m.chain && !index)) continue;
      if (quarter && m.dir === quarter) return cmd;
      if (m.dir === String(dir)) {
        if (m.chain) return cmd;
        matches.push(cmd);
      }
    }
  }
  return matches[0] || (assist ? "辅助 + " : "") + dir + (short[key] || key);
}
