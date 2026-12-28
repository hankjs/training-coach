// First visible attack box (1-based) in the original Ingrid recordings.
const firstHit = {
  "5lp": 9,
  "5mp": 10,
  "5hp": 18,
  "5lk": 10,
  "5mk": 13,
  "5hk": 14,
  "2lp": 14,
  "2mp": 18,
  "2hp": 22,
  "2lk": 16,
  "2mk": 18,
  "2hk": 20,
  "9lp": 18,
  "9mp": 18,
  "9hp": 22,
  "9lk": 19,
  "9mk": 21,
  "9hk": 25,
  "sun-bright": 30,
  "halo-flight": 28,
};

export function frameMeter(move, clip, count, manual = null) {
  const { start, active, end } = move;
  const cells = Array(count).fill("neutral");
  const result = { cells, offset: null, canAlign: false };
  if (!/^[1-9]\d*$/.test(start) || !/^\d+(?:\(\d+\)\d+)*$/.test(active))
    return result;
  result.canAlign = true;
  const phases = Array(Number(start) - 1).fill("startup");
  for (const part of String(active).match(/\(\d+\)|\d+/g)) {
    const gap = part.startsWith("(");
    phases.push(
      ...Array(gap ? Number(part.slice(1, -1)) : Number(part)).fill(
        gap ? "gap" : "active",
      ),
    );
  }
  const recovery = /^\d+(?:\(\d+\))*$/.test(end)
    ? String(end).match(/\d+/g).map(Number)
    : [];
  const exact = recovery.find((n) => phases.length + n === count);
  const first = firstHit[clip.file.replace(/-053126$/, "")];
  const offset =
    manual ??
    (first
      ? first - Number(start)
      : clip.format === "webp" && exact != null
        ? 0
        : null);
  if (offset == null || offset < 0 || offset >= count) return result;
  result.offset = offset;
  phases.push(
    ...Array((offset === 0 ? exact : null) ?? recovery[0] ?? 0).fill(
      "recovery",
    ),
  );
  for (let i = 0; i < phases.length && i + offset < count; i++)
    cells[i + offset] = phases[i];
  return result;
}
