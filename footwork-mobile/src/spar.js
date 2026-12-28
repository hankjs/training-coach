import { firstContact } from "./lab.js";
export function plan(a, b, d = 145, cmd = "5MK") {
  return {
    d,
    wall: 300,
    swap: false,
    players: [a, b].map((who, i) => ({
      who,
      cmd: i ? "2MK" : cmd,
      wait: 0,
      step: "站立",
    })),
  };
}
export function simulate(data, shapes, config) {
  const { d, wall, players } = config;
  const actions = players.map((p) => data[p.who]?.moves[p.cmd]);
  if (
    players.some(
      (p, i) =>
        !data[p.who] || (!actions[i] && !["站立", "蹲守"].includes(p.cmd)),
    )
  )
    return null;
  const frames = [];
  let result = 0,
    at = null;
  const end = Math.max(
    1,
    ...actions.map((a, i) =>
      a
        ? a.findLastIndex((f) => shapes[f[2]].length) + players[i].wait
        : players[i].wait,
    ),
  );
  for (let t = 0; t <= end; t++) {
    const pair = players.map(({ who, cmd, step, wait }, i) => {
      const actor = data[who],
        age = t - wait;
      const walk =
        step === "前走" ? actor.walk[0] : step === "后走" ? -actor.walk[1] : 0;
      const frame = age >= 0 ? actions[i]?.[age] : null;
      const dx = Math.min(t, wait) * walk + (frame?.[0] ?? 0);
      const x = i ? Math.min(d + wall, d - dx) : dx;
      const h =
        frame?.[1] ??
        actor[age < 0 ? (step === "蹲守" ? "蹲守" : "站立") : cmd];
      if (h == null || !Number.isFinite(x)) return null;
      const lift = frame?.[3] ?? 0;
      const world = (boxes) =>
        lift ? boxes.map(([l, r, b, t]) => [l, r, b + lift, t + lift]) : boxes;
      return {
        x,
        hurt: world(shapes[h]),
        strike: frame ? world(shapes[frame[2]]) : [],
        action: age < 0 ? step : cmd,
      };
    });
    if (pair.includes(null) || pair[0].x >= pair[1].x) return null;
    const gap = pair[1].x - pair[0].x;
    const touches = pair.map(
      (p, i) => firstContact(p.strike, pair[1 - i].hurt, gap) < 0,
    );
    frames.push(pair);
    if (touches.some(Boolean)) {
      result = +touches[0] + 2 * touches[1];
      at = t;
      break;
    }
  }
  return { frames, result, at };
}

// One variable at a time. These counterfactuals never overwrite the replay.
export function probes(data, shapes, who, clip) {
  if (clip.rush || !data[who]?.moves[clip.cmd] || !data[clip.other]) return [];
  return [0, 6]
    .map((retreat) => {
      const c = plan(who, clip.other, clip.d, clip.cmd);
      Object.assign(c.players[1], {
        cmd: "站立",
        step: retreat ? "后走" : "站立",
        wait: retreat,
      });
      const label = retreat ? "对手后走 6F" : "对手站立";
      for (let i = 0; i <= 18; i++) {
        Object.assign(c.players[0], { wait: i, step: i ? "前走" : "站立" });
        const run = simulate(data, shapes, c);
        if (!run) return null;
        if (run.result === 1)
          return {
            label,
            config: c,
            text: i ? "前走 " + i + "F 再出招可及" : "直接出招可及",
          };
      }
      return { label, config: c, text: "前走 0–18F 均未触及" };
    })
    .filter(Boolean);
}
