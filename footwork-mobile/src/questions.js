// Coordinates are illustrative. Reach is measured from stance center to center.
export const reach = 186;
export const topics = ["立回", "距离", "起攻", "读习惯", "排位"];
export const moves = {
  walk: "前走占地",
  guard: "停步蹲防",
  back: "后退半步",
  low: "下中脚  2MK",
  check: "站中脚  5MK",
  rush: "绿冲站重脚",
  throw: "贴身投",
  wave: "发轻波",
  anti: "防空",
  wait: "停步观察",
  feint: "走近再退",
  block: "原地防御",
};
const items = [];
function add(type, scene, gap, title, choices, note, record = "") {
  items.push({
    id: items.length,
    type,
    scene,
    gap,
    title,
    choices: choices.split(" "),
    note,
    record,
  });
}
add(
  0,
  "retreat",
  312,
  "他连续后退，你想把他逼向版边。",
  "walk low back",
  "他让出了地面。走到他的拳脚范围外先停一下，别追着原来的位置踢。",
);
add(
  0,
  "kick",
  214,
  "他每次都在这里出脚。想诱他再踢空？",
  "back walk wave",
  "刚进入他的出脚距离就退半步。先练让他挥空，下一次再练差和。",
);
add(
  0,
  "approach",
  171,
  "他又向前走，想截住这一步。",
  "low back wave",
  "他走进下中脚范围了。盯他的前脚，站着走路时防不住下段。",
);
add(
  0,
  "jump",
  208,
  "他已经离地，先处理什么？",
  "anti rush low",
  "先看落点，用练熟的防空招。地面拳脚留到他落地以后。",
);
add(
  0,
  "kick",
  177,
  "这次已经来不及退，想稳稳防住下段。",
  "guard walk check",
  "停步拉下后。记住他开始伸脚的位置，下次早点停。",
);
add(
  0,
  "whiff",
  168,
  "他刚踢空，想用可取消的站立拳脚差和。",
  "check wave back",
  "盯收脚动作，用站中脚碰伸出来的腿。若已经收完，就别追按。",
);
for (const gap of [163, 228, 180, 198, 148, 253, 172, 212]) {
  const close = gap <= reach;
  add(
    1,
    gap % 3 ? "approach" : "retreat",
    gap,
    "双方定住。现在原地按 2MK 够得到吗？",
    close ? "low wait" : "wait low",
    close
      ? "能碰到。记住两人前脚的间隔，下一次在这个位置停步。"
      : "还差一点。先前走缩短距离，别让脚落在对手身前。",
  );
}
add(
  2,
  "parry",
  140,
  "他习惯原地拍架，已进投距。怎么抓？",
  "throw rush low",
  "让他继续等打击，贴身投抓拍架。距离不够时别硬投。",
);
add(
  2,
  "retreat",
  178,
  "他习惯后走躲投，这次用下段起攻。",
  "low throw back",
  "趁后走没出范围，2MK 截住。绿量够时可取消绿冲。",
);
add(
  2,
  "kick",
  243,
  "他提前伸脚截绿冲，先让这脚落空。",
  "wait rush walk",
  "留在攻击范围外。看清挥空，再判断够不够差和。",
);
add(
  2,
  "still",
  272,
  "他只在等你发波，想突然加速进身。",
  "rush wave back",
  "偶尔省掉发波，直接绿冲站重脚。如果他开始截冲，就放慢节奏。",
);
add(
  3,
  "hops",
  264,
  "他连跳两次。下次发波前想先确认他会不会跳。",
  "wait wave low",
  "站在能防空的位置等一拍。两次只是线索，别提前空放升龙。",
);
add(
  3,
  "parry",
  136,
  "两次近身他都拍架，想直接惩罚这个习惯。",
  "throw check low",
  "拍架挡得住打击，贴身投可以抓住它。下一轮再观察他是否改成拆投。",
);
add(
  3,
  "kicks",
  221,
  "他连续两次伸脚，想让下一脚打空。",
  "back rush walk",
  "走到他上次出脚的位置前就退。对方若停手，你也可以重新占地。",
);
add(
  3,
  "retreat",
  279,
  "你一走他就退，想不花绿拿到更多空间。",
  "walk rush low",
  "跟着走，别急着按。对手退到版边后可能跳出，记得留意空中。",
);
add(
  4,
  "blocked",
  137,
  "5HK 被防 +2，投距内。读他死守，怎么抓？",
  "throw guard back",
  "投距内直接投。这里只练抓防守，遇到跳或后退要重新判断。",
  "E94AW3LW3 · R2 · 4951F｜实战选择投，投中。",
);
add(
  4,
  "blocked",
  138,
  "5HK 被防 +2。读他要凹无敌技，怎么应对？",
  "block throw low",
  "停手防御，确认无敌技收招再确反。",
  "4F6UE4G3C · R2 · 3298F｜实战选择防御，挡住反击。",
);
add(
  4,
  "blocked",
  140,
  "5HK 被防 +2。想防住对方抢出的下段。",
  "guard walk throw",
  "拉下后防下段。这里的目标是防守，实战也可以选择主动压抢。",
  "E94AW3LW3 · R2 · 5158F｜实战记录为防御，对手抢招命中。",
);
export default items;

// Missed questions are due immediately. Correct answers double the interval.
export function reviewDays(previous, correct) {
  return correct ? Math.max(1, Math.min(14, previous * 2)) : 0;
}
