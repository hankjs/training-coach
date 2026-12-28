// Keep all coordinates as signed integers until the SVG boundary.
export const scale = 6553600;
export function unpack(row, shapes) {
  const [
    x,
    y,
    right,
    id,
    af,
    h,
    s,
    hp,
    stop,
    hit,
    block,
    input,
    drive,
    superMeter,
  ] = row;
  const world = (k) =>
    shapes[k].map(([l, r, b, t, type]) => [
      x + (right ? l : -r),
      x + (right ? r : -l),
      y + b,
      y + t,
      type,
    ]);
  return {
    x,
    y,
    right,
    id,
    af,
    hp,
    stop,
    hit,
    block,
    input,
    drive,
    superMeter,
    hurt: world(h),
    strike: world(s),
  };
}
export function decode(rows, shapes) {
  return rows.map(([f, a, b], i) => {
    if (i && f !== rows[i - 1][0] + 1) throw Error("来源帧不连续");
    const pair = [unpack(a, shapes), unpack(b, shapes)];
    return {
      f,
      pair,
      attack: pair.some((p) => p.strike.length),
      freeze: pair.some((p) => p.stop > 0),
      impact: pair.some(
        (p, j) =>
          i &&
          (p.hp < rows[i - 1][j + 1][7] ||
            (p.block > 0 && !rows[i - 1][j + 1][10]) ||
            (p.hit > 0 && !rows[i - 1][j + 1][9])),
      ),
    };
  });
}
export function camera(frames, solo) {
  let l = Infinity,
    r = -Infinity,
    b = 0,
    t = scale * 2;
  for (const { pair } of frames)
    for (const p of solo ? [pair[1]] : pair) {
      l = Math.min(l, p.x - scale * 0.65);
      r = Math.max(r, p.x + scale * 0.65);
      t = Math.max(t, p.y + scale * 1.8);
      for (const [x, z, y, h] of [...p.hurt, ...p.strike]) {
        l = Math.min(l, x);
        r = Math.max(r, z);
        b = Math.min(b, y);
        t = Math.max(t, h);
      }
    }
  const w = Math.max(r - l + 0.35 * scale, (t - b + 0.5 * scale) * 1.65);
  return [(l + r - w) / 2, -b - w / 1.65 + 0.25 * scale, w, w / 1.65]
    .map((x) => x / 65536)
    .join(" ");
}
export const moveName = (s) =>
  s
    .replace(/^j\./, "8")
    .replace("+", "")
    .replace(/^([LMH][PK])$/, "5$1");
export const fixed = (n) => (n / scale).toFixed(4);
export async function decompress(data) {
  const raw = new Blob([data])
    .stream()
    .pipeThrough(new DecompressionStream("gzip"));
  return new Response(raw).json();
}
