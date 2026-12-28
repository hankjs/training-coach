// Fixed 60 Hz teaching model, measured in the 720-wide arena's coordinate space.
// A frame here is a simulation step. Only the 2MK startup is based on Ingrid.
export const reach = 186,
  edge = 166,
  step = 2,
  retreat = 1.8,
  length = 480;
export const modes = ["脚尖碰防", "跟步", "引招"];
const rand = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
export function setup(mode) {
  const cpu = rand(420, 527);
  const gap = mode === 1 ? rand(174, 182) : rand(231, 325);
  const route = [];
  let y = cpu,
    dir = Math.random() < 0.5 ? -1 : 1;
  while (route.length < length) {
    if (y > 518) dir = -1;
    if (y < 355) dir = 1;
    const n = rand(36, 71),
      speed = rand(8, 15) / 10;
    for (let i = 0; i < n; i++) route.push((y += dir * speed));
    for (let i = rand(8, 34); i > 0; i--) route.push(y);
    if (Math.random() < 0.82) dir *= -1;
  }
  return {
    mode,
    cpu,
    gap,
    route,
    trigger: rand(170, 181),
    delay: rand(14, 27),
  };
}
export function initial(plan) {
  return {
    x: plan.cpu - plan.gap,
    y: plan.cpu,
    t: 0,
    dir: 0,
    foot: 0,
    other: 0,
    attack: 0,
    triggered: 0,
    kick: 0,
    enemy: 0,
    near: 0,
    far: 0,
    ok: 0,
    error: 0,
    done: "",
  };
}
export const zone = (s) =>
  s.y - s.x > reach ? "far" : s.y - s.x < edge ? "near" : "ok";
export function tick(plan, s, dir, kick = false) {
  if (s.done) return s;
  const k = { ...s, t: s.t + 1 },
    m = plan.mode;
  if (m === 0 && kick && !s.attack) k.attack = k.t;
  if (m === 1) k.y = plan.route[s.t];
  if (k.attack) dir = 0;
  k.dir = dir;
  k.x = Math.min(
    k.y - 126,
    Math.max(65, s.x + (dir > 0 ? step : dir < 0 ? -retreat : 0)),
  );
  k.foot += k.x - s.x;
  k.other += k.y - s.y;
  if (m === 0 && k.attack) {
    k.kick = Math.min(1, (k.t - k.attack + 1) / 8);
    if (k.kick === 1) k.done = zone(k);
  }
  if (m === 1) {
    k[zone(k)]++;
    const d = k.y - k.x;
    k.error = Math.max(0, edge - d, d - reach);
    if (k.t === length) k.done = "track";
  }
  if (m === 2) {
    if (!s.triggered && k.y - k.x <= plan.trigger) k.triggered = k.t;
    if (k.triggered) {
      k.enemy = Math.max(
        0,
        Math.min(1, (k.t - k.triggered - plan.delay + 1) / 8),
      );
      if (k.enemy === 1)
        k.done = k.y - k.x > reach ? "bait" : dir === 0 ? "guard" : "hit";
    }
  }
  return k;
}
export function verdict(s) {
  const d = s.y - s.x,
    frames = Math.ceil(Math.abs(d - reach) / step);
  switch (s.done) {
    case "track":
      return {
        title: "脚尖区内 " + Math.round((s.ok / length) * 100) + "%",
        note:
          "偏近 " +
          (s.near / 60).toFixed(1) +
          " 秒，偏远 " +
          (s.far / 60).toFixed(1) +
          " 秒。" +
          (s.near + s.far ? "回放停在偏差最大的一刻。" : "全程保持在范围内。"),
      };
    case "near":
      return {
        title: "碰到了，走深了",
        note:
          "比脚尖区内侧多走了约 " +
          Math.ceil((edge - d) / step) +
          " 帧。重来时早一点松手。",
      };
    case "far":
      return {
        title: "踢空了",
        note: "还差约 " + frames + " 帧前走。重来时稍晚一点出脚。",
      };
    case "ok":
      return {
        title: "脚尖碰防",
        note:
          "刚好够到。再退约 " +
          (Math.floor((reach - d) / retreat) + 1) +
          " 帧，这一脚就会落空。",
      };
    case "guard":
      return {
        title: "你防住了",
        note: "停在了他的脚程内。下次试着刚踏进去就往回走。",
      };
    case "hit":
      return {
        title: "被踢到了",
        note:
          "接触时还差约 " +
          (Math.floor((reach - d) / retreat) + 1) +
          " 帧后退才能避开。试着提前转身。",
      };
    case "bait":
      return {
        title: "他踢空了",
        note: "你先走进他的出脚距离，再退回范围外。这次只看引招，不用补反击。",
      };
  }
}
