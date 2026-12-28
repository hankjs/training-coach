import { existsSync, readFileSync as read, writeFileSync } from "node:fs";
const pack = JSON.parse(
  read("../reframework/data/FootworkCoach/knowledge_pack.json", "utf8"),
);
const source = (s) =>
  read("../英格丽德排位复盘/英格丽德焚诀" + s + ".md", "utf8").replaceAll(
    "\r",
    "",
  );
const fighters = {
  Tifa: "蒂法",
  Ingrid: "英格丽德",
  Ryu: "隆",
  Ken: "肯",
  "Chun-Li": "春丽",
  Luke: "卢克",
  Jamie: "杰米",
  Juri: "蛛俐",
  Cammy: "嘉米",
  Akuma: "豪鬼",
  "M.Bison": "维加",
  Mai: "不知火舞",
  Terry: "特瑞",
  Sagat: "沙加特",
  Alex: "阿历克斯",
  "A.K.I.": "阿鬼",
  Arjun: "阿琼",
  Blanka: "布兰卡",
  "C.Viper": "毒蛇",
  "Dee Jay": "迪杰",
  Dhalsim: "达尔锡",
  Ed: "爱德",
  "E.Honda": "本田",
  Elena: "艾莲娜",
  Guile: "古烈",
  JP: "JP",
  Kimberly: "金伯莉",
  Lily: "莉莉",
  Manon: "曼侬",
  Marisa: "玛丽莎",
  Rashid: "拉希德",
  Yasmine: "雅丝敏",
  Zangief: "桑吉尔夫",
};
const names = { 5: "站", 2: "下", 8: "跳", 6: "前", 4: "后" },
  buttons = {
    LP: "轻拳",
    MP: "中拳",
    HP: "重拳",
    LK: "轻脚",
    MK: "中脚",
    HK: "重脚",
  };
const aliases = {};
for (const [n, dir] of Object.entries(names))
  for (const [b, key] of Object.entries(buttons)) aliases[n + b] = dir + key;
const ingrid = {
  "236LP": "轻波",
  "236MP": "中波",
  "236HP": "高波",
  "236PP": "OD波",
  "214LP": "蓄纹章",
  "214MP": "中激光",
  "214HP": "重激光",
  "214PP": "OD激光",
  "236LK": "轻芭蕾",
  "236MK": "中芭蕾",
  "236HK": "重芭蕾",
  "236KK": "OD芭蕾",
  "6KKK": "前瞬移",
  "2KKK": "上瞬移",
  "4KKK": "后瞬移",
  "22K": "当身",
  "236236K": "SA1",
  "214214P": "SA2",
  "236236P": "SA3",
};
const types = {
  normal: "普通技",
  special: "必杀技",
  super: "超必杀",
  drive: "斗气",
  throw: "投技",
  "command-grab": "投技",
  "movement-special": "必杀技",
};
const frames = pack.moves.map(({ character: c, raw: r, name, group, key }) => {
  const cmd = r.numCmd || r.plnCmd || name,
    short = cmd.split(" ")[0];
  return {
    c,
    id: "f/" + c + "/" + group + "/" + key,
    cmd,
    name,
    cn:
      aliases[cmd] ||
      (c === "Ingrid"
        ? cmd.includes("air")
          ? "空中激光"
          : ingrid[short]
        : "") ||
      "",
    tag: types[r.moveType] || "其他",
    group: group === "normal" ? "" : group,
    modern: r.ezCmd,
    start: r.startup,
    active: r.active,
    end: r.recovery,
    block: r.onBlock,
    hit: r.onHit,
    dmg: r.dmg,
    pc: r.onPC,
    cancel: r.xx,
    hitstop: r.hitstop,
    hitstun: r.hitstun,
    confirm: r.hcWinSpCa,
    rushHit: r.DRoH,
    total: r.total,
    note: r.extraInfo,
  };
});
// The gallery labels two heavy variants without a stock count. Keep their
// numeric fields empty instead of borrowing a different variant's frame data.
for (const [cmd, name, cn] of [
  ["214HP", "HP Sun Flare", "重激光"],
  ["214HP (air)", "HP Solar Burst", "空中重激光"],
]) {
  if (!frames.some((f) => f.c === "Ingrid" && f.cmd === cmd)) {
    const index = frames.findIndex(
      (f) => f.c === "Ingrid" && f.name.startsWith(name),
    );
    frames.splice(index, 0, {
      c: "Ingrid",
      id: "gallery/Ingrid/" + cmd,
      cmd,
      name,
      cn,
      tag: "必杀技",
      group: "",
      src: "sf6-moves",
    });
  }
}
for (const [file, cmd, input, variant] of JSON.parse(
  read(new URL("./src/gallery.json", import.meta.url)),
)) {
  const move = frames.find((f) => f.c === "Ingrid" && f.cmd === cmd);
  if (!move) throw Error("未匹配实录 " + file);
  (move.clips ??= []).push({ file, input, variant });
}
const byId = new Map(frames.map((f) => [f.id, f]));
for (const [id, file, input, variant] of JSON.parse(
  read(new URL("./src/fight-data.json", import.meta.url)),
)) {
  const move = byId.get(id);
  if (!move) throw Error("未匹配实录 " + id);
  if (
    !existsSync(
      new URL("./public/fight-data/" + file + ".webp", import.meta.url),
    )
  )
    continue;
  if (move.clips?.length && !move.clips[0].variant)
    move.clips[0].variant = "原版实录";
  (move.clips ??= []).push({ file, input, variant, format: "webp" });
}
function notation(input) {
  return input
    .toLowerCase()
    .replace(/\b(qcf|qcb|dp|hcf|hcb)(x2)?\s*\+\s*/g, (_, m, d) =>
      ({ qcf: "236", qcb: "214", dp: "623", hcf: "41236", hcb: "63214" })[
        m
      ].repeat(d ? 2 : 1),
    )
    .replace(
      /\b(cr|st|j)\.?\s*(?=[lmh][pk]\b)/g,
      (_, k) => ({ st: 5, cr: 2, j: 8 })[k],
    )
    .replace(
      /\b([fbdu])\s*\+\s*(?=[lmkph])/g,
      (_, k) => ({ f: 6, b: 4, d: 2, u: 8 })[k],
    )
    .replace(/\s+xx\s+/g, " × ")
    .replace(/,\s*/g, " → ")
    .toUpperCase();
}
const combos = pack.routes.map(
  ({ character: c, id, category, input, notes, damage, drive, super: sa }) => ({
    c: c.replace("C-Viper", "C.Viper"),
    id,
    tag: "FAT",
    cmd: notation(input),
    input,
    detail: [category, notes].filter(Boolean).join(" · "),
    damage,
    drive,
    sa,
  }),
);
const matches = source("-连段索引")
  .split("## 只识别")[0]
  .matchAll(
    /^- \*\*(.+?)\*\*\s+(.*?) · 伤害 (.+)\n  - (.+)\n  - 原始动作 `(.+?)`/gm,
  );
for (const [, cmd, count, damage, desc, raw] of matches)
  combos.push({
    c: "Ingrid",
    id: "r/" + raw,
    tag: "排位实录",
    cmd,
    damage,
    detail: [count, desc, raw].join(" · "),
  });
const lessons = [
  [
    "立回",
    "不知道怎么走，就先走一步停下来",
    "前走一小段，停步蹲防。\n他退了 → 拿地盘，不追着按。\n他伸脚 → 记住他出脚的位置。下次提前退半步，先让他踢空。\n他没动 → 看自己前脚到没到距离，再决定要不要按。",
  ],
  [
    "立回",
    "只练一个距离，碰到防御也算成功",
    "先让木桩全防，从远处走近，只按下中脚。盯两个人前脚之间的空隙，找出脚尖刚好能碰到的位置。\n再让木桩随机前走、后走和前走出脚。只练走路、防御和下中脚，不接连段。",
  ],
  [
    "起攻",
    "跟波以后，给自己留一拍",
    "先按熟悉的轻波 → 绿冲 → 5HK 打一次。下一次只改一件事，跟波走。\n他跳 → 停下防空。\n他提前伸手截冲 → 停在拳脚外。\n他后退 → 跟着拿地盘。\n他一直拍架 → 确认进投距再投。",
  ],
  [
    "起攻",
    "不发波，怎么碰到第一下？",
    "对方等波时偶尔裸绿冲 5HK，注意被截。后走用 2MK 截走，地面主动进身试 2HP 取消绿冲接 2HP。取消绿冲要三格，第一拳别挥空。\n还没碰到对手时，不预设自己有加帧。",
  ],
  [
    "压制",
    "第一下被防，先看距离",
    "绿冲 5HK 常规被防 +2，绿冲 2HP 常规被防 +3。贴身最速按 6 帧的 5MP 对上 4 帧抢，前者可能互杀，后者快 1 帧。补走一步就要重算。",
  ],
  [
    "训练",
    "想不过来，每局只带一个计划",
    "上一轮他怎么应对？趁回合间隙提前定下一次的选择。第一遍照常打，第二遍观察，第三遍只改一件事。原来的路线还奏效就继续。",
  ],
  [
    "训练",
    "离开游戏也能练判断",
    "暂停在双方刚进入拳脚距离的画面，先选前走、后退、蹲防或出手，再看下一秒。一次只盯一个课题，尤其注意高手停手的位置。",
  ],
  [
    "压起身",
    "击倒后，先认收尾和起身位置",
    "中芭蕾地面收尾 +38 是压起身的前提。先分版中、版边，再看原地起还是后起。后起拉远时先判断能不能碰到，别照搬版边消帧。",
  ],
];
const notes = lessons.map(([tag, title, body], i) => ({
  id: "l/" + i,
  c: [2, 3, 4, 7].includes(i) ? "Ingrid" : "*",
  tag,
  title,
  body,
  src: "实战心得",
}));
for (const suffix of ["", "-排位复盘"]) {
  let section = "",
    title = "",
    lines = [];
  function flush() {
    const body = lines
      .join("\n")
      .replace(/\*\*|`/g, "")
      .replace(/^> /gm, "")
      .replaceAll("转起攻", "转压起身")
      .trim();
    if (!body || !section) return;
    let tag = /^立回/.test(section)
      ? "立回"
      : /进身/.test(section)
        ? "起攻"
        : /压制|绿冲|第二时间/.test(section)
          ? "压制"
          : /防守/.test(section)
            ? "防守"
            : /连段|打中/.test(section)
              ? "连段"
              : /训练/.test(section)
                ? "训练"
                : /帧数|记号/.test(section)
                  ? "资料"
                  : "压起身";
    if (/被防之后|压制被防|轻拳被防|打完一轮/.test(title)) tag = "压制";
    if (section === "立回" && !title) tag = "起攻";
    if (/共用选项|其他版边压制/.test(title)) tag = "压制";
    if (section.startsWith("帧数")) tag = "资料";
    const name = (
      title || (section === "立回" ? "两条常用进身路线" : section)
    ).replace("版中起攻", "版中压起身");
    notes.push({
      id: "n/" + suffix + section + "/" + name,
      c: "Ingrid",
      tag,
      title: name,
      body,
      src: suffix ? "排位复盘" : "焚诀手记",
    });
  }
  for (const line of source(suffix).split("\n")) {
    const m = line.match(/^(##|###) (.*)/);
    if (!m) {
      lines.push(line);
      continue;
    }
    flush();
    lines = [];
    if (m[1] === "##") {
      section = m[2];
      title = "";
    } else title = m[2];
  }
  flush();
}
for (const list of [notes, frames, combos]) {
  if (new Set(list.map((x) => x.id)).size !== list.length)
    throw Error(
      "duplicate " +
        list.find((x, i) => list.findIndex((y) => y.id === x.id) !== i).id,
    );
  if (list.some((x) => x.c !== "*" && !fighters[x.c]))
    throw Error("unknown fighter");
}
if (combos.length !== pack.routes.length + 257)
  throw Error("check replay import " + combos.length);
console.log({
  notes: notes.length,
  frames: frames.length,
  combos: combos.length,
});
writeFileSync(
  "src/library.json",
  JSON.stringify({
    notes,
    frames,
    combos,
    fighters,
    aliases,
    ingrid,
    source: pack.sources.fat,
  }),
);
