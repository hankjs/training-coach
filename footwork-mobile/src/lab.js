// Positions use hundredths. Native intervals and source intervals are half-open.
export function lastAt(rows, t) {
  let lo = 0,
    hi = rows.length;
  while (lo < hi) {
    let mid = (lo + hi) >> 1;
    if (rows[mid][0] <= t) lo = mid + 1;
    else hi = mid;
  }
  return rows[lo - 1];
}
export function boxes(rows, t) {
  const seg = lastAt(rows || [], t);
  return seg && t < seg[1] ? seg[2] || [] : [];
}
export function state(p, t) {
  const a = lastAt(p.actions, t),
    air = lastAt(p.airborne, t),
    stun = lastAt(p.stun, t);
  const up = air && t < air[1];
  return {
    x: lastAt(p.x, t)?.[1],
    hp: lastAt(p.hp, t)?.[1],
    id: a && t < a[0] + a[2] ? a[1] : null,
    age: a ? t - a[0] : 0,
    y: up ? 100 * Math.sin((Math.PI * (t - air[0])) / (air[1] - air[0])) : 0,
    stun: stun && t < stun[1] ? stun[2] : "",
  };
}
export function checkpoints(track, side, [lo, hi]) {
  const p = track.players[side],
    q = track.players[1 - side];
  return p.actions.filter(([t, id]) => {
    if (t < lo + 40 || t + 30 >= hi || id < 600 || id > 649) return false;
    for (let s = t - 18; s < t; s++) {
      const a = state(p, s),
        b = state(q, s);
      if (
        ![1, 2, 4, 5, 6, 9, 10, 11, 12, 13].includes(a.id) ||
        !b.id ||
        b.id > 13 ||
        a.stun ||
        b.stun ||
        a.y ||
        b.y
      )
        return false;
    }
    return true;
  });
}
export function firstContact(attack, hurt, distance) {
  let short = Infinity;
  for (const [l, r, b, t] of attack)
    for (const [x, y, u, v] of hurt) {
      if (t <= u || b >= v || l >= distance - x) continue;
      short = Math.min(short, distance - y - r);
    }
  return short;
}
export const normalize = (cmd) =>
  cmd
    ?.replace(/^j\./, "8")
    .replaceAll("+", "")
    .replace(/^([LMH][PK])$/, "5$1");
export function actions(person, move, style) {
  if (!person || !move) return [];
  const exact = person.links[move.id.split("/").slice(2).join("/")];
  const cmd = move.cmd.split(" ")[0];
  const ids =
    exact ||
    Object.keys(person.cmd).filter((id) => normalize(person.cmd[id]) === cmd);
  return ids.filter((id) => person.styles[style]?.[id]);
}

export function measure(track, side, frame, a, opponent, frozen = false) {
  const own = state(track.players[side], frame - 1);
  let best = Infinity,
    when;
  for (const [s, e, bb] of a.strike) {
    if (!bb) continue;
    for (let f = s; f < e; f++) {
      const q = state(track.players[1 - side], frozen ? frame - 1 : frame + f);
      if (q.y || !q.id || q.id > 13 || q.stun) continue;
      const d = firstContact(
        bb,
        boxes(opponent?.styles[0]?.[q.id]?.hurt, q.age),
        Math.abs(q.x - own.x),
      );
      if (d < best) {
        best = d;
        when = f + 1;
      }
    }
  }
  return { best, when };
}
export function pokesFor(person, moves) {
  return moves.filter(
    (m) =>
      ["5LP", "5MP", "2MK", "5MK", "5HK", "2HK"].includes(m.cmd) &&
      actions(person, m, 0).length,
  );
}
