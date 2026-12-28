import { parseRoute } from "./combo.js";

export const groups = ["官方", "排位数据", "自定义"];
export const levels = ["初级", "中级", "高级"];
export const orders = ["顺序", "循环", "随机", "重复"];
export function catalog({ trials, ranked, custom, frames, compatible }) {
  const rows = [];
  const names = new Map();
  for (const f of frames)
    if (f.cn && !f.group && !names.has(f.cn)) names.set(f.cn, f.cmd);
  function append(id, group, title, text, level, trialIndex) {
    const tokens =
      text
        ?.trim()
        .split(/[\s,，→×>＞]+/)
        .filter(Boolean) || [];
    const code = tokens.map((s) => names.get(s) || s).join(" ");
    let timed = false;
    if (code) {
      try {
        timed = compatible(parseRoute(code, frames));
      } catch {
        /* 仅支持对照练习 */
      }
    }
    const grade =
      level ?? (tokens.length <= 3 ? 0 : tokens.length <= 5 ? 1 : 2);
    rows.push({ id, group, title, code, text, level: grade, timed, trialIndex });
  }
  trials?.forEach((list, l) =>
    list.forEach((code, i) =>
      append("trial:" + l + ":" + i, 0, levels[l] + " " + (i + 1), code, l, i),
    ),
  );
  ranked.forEach((row, i) =>
    append(
      row.id,
      1,
      "排位 " + (i + 1) + " · " + row.detail.split(" · ")[0],
      row.cmd,
    ),
  );
  [...new Set(custom)].forEach((text, i) =>
    append("custom:" + text, 2, "自定义 " + (i + 1), text),
  );
  return rows;
}
export function filterRows(rows, group, level, query, timed) {
  const simplify = (s) => s.toLowerCase().replace(/[\s,，→×›>＞]/g, "");
  const keyword = simplify(query);
  return rows.filter(
    (r) =>
      (group === -1 || r.group === group) &&
      (level === -1 || r.level === level) &&
      (!timed || r.timed) &&
      simplify([r.title, r.text, r.code].join(" ")).includes(keyword),
  );
}
// Shuffle each round without repeating the last item at the boundary.
export function shuffle(ids, last) {
  const a = [...ids];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  if (a.length > 1 && a[0] === last) [a[0], a[1]] = [a[1], a[0]];
  return a;
}
