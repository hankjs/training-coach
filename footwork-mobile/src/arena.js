import { mannequin } from "./mannequin";
import { reach } from "./questions";
const { sin, cos, PI } = Math,
  clamp = (x) => Math.max(0, Math.min(1, x));
export function arena(canvas) {
  const c = canvas.getContext("2d");
  const rect = (f, ...p) => {
    c.fillStyle = f;
    c.fillRect(...p);
  };
  function line(f, w, ...p) {
    c.beginPath();
    c.moveTo(p[0], p[1]);
    for (let i = 2; i < p.length; i += 2) c.lineTo(p[i], p[i + 1]);
    if (w) {
      c.lineWidth = w;
      c.strokeStyle = f;
      c.stroke();
    } else {
      c.fillStyle = f;
      c.fill();
    }
  }
  function oval(f, x, y, a, b = a) {
    c.fillStyle = f;
    c.beginPath();
    c.ellipse(x, y, a, b, 0, 0, PI * 2);
    c.fill();
  }
  function gradient(y, h, ...colors) {
    let g = c.createLinearGradient(0, y, 0, h);
    colors.forEach((f, i) => g.addColorStop(i / (colors.length - 1), f));
    return g;
  }
  const ink = "#101127",
    lime = "#bcff52",
    red = "#ff714f";
  rect(
    gradient(0, 300, "#21234a", "#985484", "#ff9170", "#ffd698"),
    0,
    0,
    720,
    450,
  );
  oval("#ffdf9b", 476, 162, 74);
  for (let i = 0; i < 6; i++) rect("#f69881", 400, 151 + i * 10, 152, i + 1);
  let seed = 17;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 55; i++)
    rect("#ffd7d329", rand() * 720, rand() * 180, rand() * 120, 2);
  for (let j = 0; j < 2; j++)
    for (let x = -5; x < 720;) {
      const w = 14 + rand() * 50,
        y = 248 - rand() * 115 + j * 55,
        f = j ? "#403154" : "#985677";
      rect(f, x, y, w, 300 - y);
      rect(f, x + 5, y - 10, 7, 11);
      for (let k = 0; k < 9; k++)
        rect("#ffc49294", x + rand() * (w - 4), y + rand() * 70, 4, 2);
      x += w + 2;
    }
  for (let x of [65, 655]) {
    for (let i = -6; i <= 6; i++) line("#34213e", 2, x, 79, x + i * 40, 252);
    rect("#291f40", x - 7, 70, 14, 218);
    rect(red, x - 4, 66, 8, 5);
  }
  rect("#251f40", 0, 246, 720, 10);
  rect(gradient(260, 327, "#bf6576", "#493451"), 0, 260, 720, 70);
  for (let i = 0; i < 150; i++)
    rect("#ffd09366", rand() * 720, 265 + rand() * 60, rand() * 38, 2);
  for (let x = 0; x < 730; x += 72) rect(ink, x, 272, 6, 60);
  for (let y of [272, 290, 308]) rect(ink, 0, y, 720, 5);
  rect(gradient(326, 450, "#65415d", "#30283f", "#16182a"), 0, 326, 720, 125);
  for (let x = -900; x < 1700; x += 110)
    line("#191931", 2, 360 + (x - 360) * 0.31, 326, x, 450);
  for (let y of [330, 342, 362, 394, 442]) rect("#ffac8344", 0, y, 720, 2);
  for (let x = 0; x < 720; x += 24) rect("#ffda9e88", x, 345, 14, 3);
  const bg = document.createElement("canvas");
  bg.width = 720;
  bg.height = 450;
  bg.getContext("2d").drawImage(canvas, 0, 0);
  function fighter(x, side, t, step, kick, duck, jump, press, shield) {
    oval("#0d0a20aa", x, 376, 80, 8);
    c.save();
    c.translate(x, 374 - jump);
    c.scale(side * 1.24, -1.24);
    const amount = clamp(Math.max(kick, press));
    mannequin(
      c,
      {
        age: amount ? amount * 5 : Math.round(t * 60),
        cmd: press ? "5HP" : "2MK",
        id: amount ? 640 : 1,
        air: jump / 1.24,
        step: !!step,
        travel: step * 20,
        guard: shield ? 10 : 0,
        duck: clamp(duck + kick * 0.8),
        targets: amount ? [[5, 96, press ? 113 : 19]] : [],
      },
      side === 1 ? 1 : 0,
    );
    c.restore();
    c.save();
    c.translate(x, 374 - jump - 155);
    c.scale(side, 1);
    if (shield) {
      c.shadowBlur = 20;
      c.shadowColor = "#69ddff";
      c.beginPath();
      c.ellipse(20, 32, 52, 83, 0, -1.35, 1.35);
      c.lineWidth = 7;
      c.strokeStyle = "#9df7ff";
      c.stroke();
    }
    c.restore();
  }
  return (q, u, result = 0) => {
    c.drawImage(bg, 0, 0);
    if (q.live) {
      const s = q.live,
        t = s.t / 60;
      const gait = (n) => sin(n * 0.095) * 0.55;
      const contact =
        s.done === "ok" || s.done === "near" || s.done === "guard";
      fighter(
        s.y,
        -1,
        t * 1.1,
        q.m === 1 ? gait(s.other) : 0,
        s.enemy,
        q.m === 0 ? 0.2 : 0,
        0,
        0,
        q.m === 0 && contact,
      );
      fighter(
        s.x,
        1,
        t,
        s.dir ? gait(s.foot) : 0,
        s.kick,
        q.m === 2 && !s.dir ? 0.68 : 0,
        0,
        0,
        s.done === "guard",
      );
      if (contact || s.done === "hit") {
        const cx = q.m === 2 ? s.y - 118 : s.x + 118;
        for (let i = 0; i < 12; i++) {
          const a = (i * PI) / 6;
          line(
            contact ? "#8aefff" : "#ff9d60",
            3,
            cx + 8 * cos(a),
            350 + 8 * sin(a),
            cx + (23 + (i % 3) * 6) * cos(a),
            350 + (23 + (i % 3) * 6) * sin(a),
          );
        }
      }
      if (q.guide) {
        const base = q.m === 2 ? s.y : s.x,
          sign = q.m === 2 ? -1 : 1;
        const target = q.m === 2 ? s.x + 68 : s.y - 68;
        const end = base + sign * (q.range - 68);
        const col = q.m === 2 ? red : lime;
        rect("#08091cbb", 0, 382, 720, 68);
        rect(col, base, 411, end - base, 4);
        if (q.m !== 2)
          rect(
            "#baff5470",
            end - (q.range - q.edge),
            387,
            q.range - q.edge,
            45,
          );
        rect(col, end - 2, 387, 4, 45);
        rect("#fff", target - 3, 382, 6, 55);
        line("#fff", 0, target - 9, 381, target + 9, 381, target, 392);
      }
      for (const [px, label, f] of [
        [s.x, "你", lime],
        [s.y, "对手", red],
      ]) {
        c.fillStyle = f;
        c.font = "bold 23px sans-serif";
        c.textAlign = "center";
        c.fillText(label, px, 133);
        line(f, 0, px - 7, 141, px + 7, 141, px, 149);
      }
      return;
    }
    let s = q.scene,
      t = u * 2.25,
      p = clamp(u * 1.45),
      w = (1 - cos(p * PI)) / 2;
    let x = 360 - q.gap / 2,
      y = x + q.gap,
      k = 0,
      j = 0,
      shield = false,
      hit = 0,
      step = sin(p * PI * 4);
    if (s === "approach") y += 135 * (1 - w);
    if (s === "retreat") {
      y -= 120 * (1 - w);
      x -= q.type === 1 ? 104 * (1 - w) : 56 * (1 - w);
    }
    if (s === "jump") {
      y += 100 * (1 - u);
      j = 128 * sin(clamp((u - 0.47) * 1.21) * PI);
    }
    if (s === "hops") j = 115 * Math.abs(sin(2 * PI * u));
    if (s === "parry") shield = u > 0.7 || (u > 0.17 && u < 0.46);
    if (["kick", "kicks", "whiff"].includes(s)) {
      k = Math.pow(Math.max(0, sin((u - 0.18) * PI * 3)), 2);
      if (s === "whiff")
        k = Math.pow(Math.max(0, sin((u - 0.5) * PI * 1.7)), 2);
      else if (s === "kick") k += clamp((u - 0.89) * 3);
    }
    if (s === "blocked") {
      x -= 160 * (1 - w);
      hit = sin(PI * clamp((u - 0.55) * 2.5));
      shield = u > 0.6;
    }
    const action = q.type === 1 ? "low" : q.choices[0];
    const r = clamp(result),
      power = 1 - (1 - r) ** 3;
    let pose = 0,
      press = 0,
      cover = false;
    if (result) {
      k = 0;
      shield = false;
      if (action === "walk" || action === "back") {
        x += power * (action === "walk" ? 85 : -55);
        step = sin(PI * 4 * r);
      }
      if (action === "guard" || action === "block") {
        pose = action === "guard" ? power : 0;
        cover = true;
        k = power;
      }
      if (action === "throw") {
        x += power * 34;
        press = power;
      }
      if (action === "check" || action === "low") hit = power;
      if (action === "anti") {
        press = power;
        x += power * 82;
        y -= power * 40;
        j += power * 20;
      }
      if (action === "rush") {
        x += power * 135;
        hit = power;
      }
      if ((action === "wait" && s === "kick") || action === "back") k = power;
    }
    if ((s === "blocked" && p < 1) || (result && action === "rush"))
      for (let i = 0; i < 8; i++)
        rect("#73ffa288", x - 140 + i * 6, 222 + 17 * i, 120, 4);
    fighter(
      y,
      -1,
      t,
      !result && ["approach", "retreat"].includes(s) ? step : 0,
      k,
      shield ? 0.5 : 0,
      j,
      0,
      shield,
    );
    fighter(
      x,
      1,
      t,
      (result ? ["walk", "back"].includes(action) : s === "retreat") ? step : 0,
      hit,
      pose,
      0,
      press,
      cover,
    );
    if (result === 1 && q.type === 1) {
      rect(lime, x, 398, reach - 68, 5);
      rect(lime, x + reach - 70, 384, 4, 26);
      rect(red, y - 70, 384, 4, 26);
    }
    for (let [px, a, name] of [
      [x, lime, "YOU"],
      [y, red, "CPU"],
    ]) {
      c.fillStyle = a;
      c.font = "bold 19px sans-serif";
      c.textAlign = "center";
      const py = Math.max(65, 147 - (px === y ? j : 0));
      c.fillText(name, px, py);
      line(a, 0, px - 7, py + 6, px + 7, py + 6, px, py + 14);
    }
  };
}
