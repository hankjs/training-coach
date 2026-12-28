import { readFileSync, writeFileSync } from "node:fs";
import assert from "node:assert/strict";
import { parseRoute } from "../footwork-mobile/src/combo.js";
import { exceptions, sources } from "../docs/官方连段/特例.mjs";
const file = (name) => new URL("../docs/官方连段/" + name, import.meta.url);
const read = (name) =>
  JSON.parse(
    readFileSync(
      new URL("../footwork-mobile/src/" + name + ".json", import.meta.url),
    ),
  );
const { frames, fighters, source } = read("library"),
  trials = read("trials"),
  beats = read("trialBeats");
const label = (l, n) => ["初", "中", "高"][l - 1] + n;
const details = new Map(),
  notes = [],
  rows = [],
  roster = [],
  totals = {},
  buffered = new Set();
let count = 0,
  pairs = 0,
  broad = 0;
for (const [who, l, n, i, pair, tag, id, reason] of exceptions) {
  const k = [who, l, n, i].join("/");
  assert(!details.has(k), k);
  const a = beats[who][l - 1][n - 1];
  assert(i >= 2 && i <= a.length, k);
  assert.equal(
    a
      .slice(i - 2, i)
      .map((b) => b[1])
      .join(" "),
    pair,
    k,
  );
  const src = sources[id];
  assert(src, k);
  const url = src.startsWith("https")
    ? src
    : /^20/.test(src)
      ? "https://hanhans.hatenablog.com/entry/" + src
      : null;
  const ref = url ? "[攻略](" + url + ")" : src;
  const text = pair.replace(" ", " → ");
  details.set(k, tag);
  notes.push(
    "|" +
      [
        fighters[who],
        label(l, n) + " 第" + i + "步",
        "`" + text + "`",
        tag,
        a[i - 1][0] + "F",
        reason,
        ref,
      ].join("|") +
      "|",
  );
}
const normal = /^(?:j\.|[1-9])?[LMH][PK]$/;
const key = (x) => x.replace(/^~/, "").split(":")[0];
const norm = (x) => x.replace(/^j\./, "8").replace(/^5(?=[LMH][PK]$)/, "");
function classify(a, i, fs, step) {
  const raw = a[i][1],
    x = key(raw),
    prev = key(a[i - 1][1]),
    f = fs.get(prev);
  if (raw.includes(":")) return "按";
  if (x.startsWith("[")) return "蓄";
  if (raw.startsWith("~")) {
    let j = i;
    while (j > 0 && a[j][1].startsWith("~")) j--;
    const chain = a.slice(j, i + 1).map((b) => key(b[1]));
    if (chain.every((c) => normal.test(c))) {
      const cmd = chain.map(norm).join(">");
      return fs.chains.has(cmd) ? "串" : "派";
    }
    return "派";
  }
  if (x === "DRC") return "绿";
  if (
    prev === "DR" ||
    prev === "DRC" ||
    x === "DR" ||
    /^\d+$/.test(x) ||
    /^\d+$/.test(prev)
  )
    return "移";
  if (prev === "DI") return "倒";
  if (prev.startsWith("j.") || x.startsWith("j.")) return "空";
  if (/^SA|^(?:236236|214214|720|4646)/.test(x)) return "超";
  if (/^(?:[1-9]?[PK]|[LMH][PK]|[1-9]?[PK]{2,3})$/.test(x)) return "派?";
  if (a[i - 1][1].startsWith("~")) return "后";

  if (
    f?.cancel?.includes("ch") &&
    /^[25]L[PK]$/.test(prev) &&
    /^[25]L[PK]$/.test(x)
  ) {
    const list = [f.note].flat().find((n) => /^Chains into /.test(n));
    const target = (x[0] === "5" ? "stand " : "crouch ") + x.slice(1);
    if (list?.includes(target)) return "连";
    if (!list) return "连?";
  }
  if (step?.cmd === x && step.type === "目押衔接") return "目";
  if (normal.test(prev) && normal.test(x)) {
    const next = fs.get(x);
    if (
      Number.isInteger(f?.hit) &&
      Number.isInteger(next?.start) &&
      f.hit >= next.start &&
      !f.cancel?.includes("tc")
    )
      return "目";
    return "目?";
  }
  if (f?.cancel?.includes("sp") && /^(?:236|214|623|22|63214)/.test(x))
    return "消";
  if (/^(?:236|214|623|22|63214|SA)/.test(prev)) return "追";
  return "核";
}
assert.deepEqual(Object.keys(trials).sort(), Object.keys(beats).sort());
for (const [who, levels] of Object.entries(trials)) {
  const name = fighters[who],
    fs = frames.filter((f) => f.c === who && !f.group);
  const moves = new Map(fs.map((f) => [f.cmd, f]));
  moves.chains = new Set(
    fs
      .filter((f) => f.cmd.includes(" > "))
      .map((f) => f.cmd.split(" > ").map(norm).join(">")),
  );
  const enabled = new Set(),
    slow = [],
    links = new Set(),
    rest = [];
  assert.equal(levels.length, 3);
  assert.equal(beats[who].length, 3);
  rows.push(
    "",
    "## " + name + " · " + who,
    "",
    "关卡 | 官方挑战指令 | 示范输入顺序与间隔 | 现版允许从上一键后 1F 输入的 TC 目标步",
    "---|---|---|---",
  );
  levels.forEach((list, l) => {
    assert.equal(list.length, beats[who][l].length);
    list.forEach((code, j) => {
      const a = beats[who][l][j],
        trial = label(l + 1, j + 1);
      const r = parseRoute(code, fs, { level: l, trialIndex: j });
      assert.equal(a[0][0], 0);
      count++;
      const open = [];
      const text = a
        .map(([gap, raw], i) => {
          if (!i) return raw;
          assert(Number.isInteger(gap) && gap > 0, who + trial);
          pairs++;
          const k = [who, l + 1, j + 1, i + 1].join("/");
          const tag =
            details.get(k) ??
            classify(a, i, moves, r.length === a.length ? r[i] : null);
          totals[tag] = (totals[tag] || 0) + 1;
          const pair = key(a[i - 1][1]) + "→" + key(raw);
          if (r[i]?.buffered) {
            assert.equal(r[i].cmd, key(raw));
            open.push(i + 1);
            broad++;
            buffered.add(who);
            enabled.add(pair);
          }

          if (["延", "晚", "段"].includes(tag)) slow.push(trial + " " + pair);
          if (tag === "目") links.add(pair);
          if (tag === "核") rest.push(pair);
          return tag + gap + " " + raw;
        })
        .join(" ｜ ");
      rows.push(
        "|" +
          [
            trial,
            "`" + code + "`",
            "`" + text + "`",
            open.join("、") || "—",
          ].join("|") +
          "|",
      );
    });
  });
  roster.push(
    "|" +
      [
        name,
        levels.map((a) => a.length).join("/"),
        [...enabled].join("、") || "—",
        slow.join("、") || "—",
        [...links].join("、") || "—",
        rest.length,
      ].join("|") +
      "|",
  );
}
const output = [
  "# 官方经典连段逐关索引",
  "",
  "由 `node tools/trial_rules.mjs` 生成。维护方式见[判定规则](规则.md)。仅统计经典操作，FAT 快照 `" +
    source.revision.slice(0, 10) +
    "`。",
  "",
  Object.keys(trials).length +
    " 人，" +
    count +
    " 关，" +
    pairs +
    " 个相邻输入。人工特例 " +
    details.size +
    " 条。现版 " +
    buffered.size +
    " 人共 " +
    broad +
    " 处开启 TC 快按。",
  "",
  "**读法**　`4MK ｜ 快15 ~HP` 表示后中脚后，示范过了 15F 按重拳。快表示可以直接接按。所有数字均为示范间隔，不能直接拿来当判定上下限。最后一列按展开后的输入从 1 开始编号，包含起跳、移动等动作。",
  "",
  "快＝有直接接按反馈，串＝帧表能匹配的普通技串，是否可从 1F 接按待测。目＝攻略、练习器或地面普通命中帧差支持的目押路径，目?＝疑似目押。连＝帧表列出的连打方向，连?＝仅有连打标志，消＝必杀取消候选，绿＝绿冲取消，超＝超杀，派＝派生待分型，派?＝简写或多键分支待核，后＝派生后续，追＝必杀或超杀后续，需区分取消与追击。",
  "",
  "延＝攻略提示要放帧，段＝等指定命中，抢＝尽早，早／晚＝指定分支，分＝需区分输入与动作窗口。蓄＝方向蓄力指令，按＝有按住采样，移＝移动或绿冲出招，空＝空中或落地，倒＝冲击后追击，核＝未分类。每步只标最需注意的一项，条件可叠加。",
  "",
  "各类出现次数　" +
    Object.entries(totals)
      .map(([t, num]) => t + " " + num)
      .join(" · "),
  "",
  "## 角色速查",
  "",
  "第三列列出现版开放 1F 的动作，与第四列重叠时优先核查特例。第四列只列有明确放帧、晚分支或命中段提示的关卡。第五列省略目?。空栏表示尚未收录对应证据。末列仅统计核，其他候选也仍需实测。",
  "",
  "角色 | 初/中/高 | 现版开放 1F 的 TC | 放帧或等命中 | 目押 | 核",
  "---|---|---|---|---|---",
  ...roster,
  "",
  "## 特例与证据",
  "",
  "攻略是社区的操作经验，帧表是本地 FAT 快照。关卡版本和位置变化时需要复核。",
  "",
  "角色 | 位置 | 衔接 | 分类 | 示范 | 操作与验收 | 依据",
  "---|---|---|---|---|---|---",
  ...notes,
  ...rows,
  "",
].join("\n");
if (process.argv.includes("--check"))
  assert(
    readFileSync(file("逐关索引.md"), "utf8") === output,
    "索引已过期，请运行 node tools/trial_rules.mjs",
  );
else writeFileSync(file("逐关索引.md"), output);
console.log({
  count,
  pairs,
  totals,
  broad,
  without: [...Object.keys(trials)].filter((n) => !buffered.has(n)),
});
