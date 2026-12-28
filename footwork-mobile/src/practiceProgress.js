// Keep the original challenge checklist keys so manual and timed results agree.
export const trialKey = (who) => "trials:classic:" + who;
export const doneKey = (id) => id.replace(/^trial:(\d+):(\d+)$/, "$1-$2");

export function readRecord(raw) {
  try {
    const value = JSON.parse(raw);
    if (value && typeof value === "object" && !Array.isArray(value))
      return value;
  } catch {}
  return {};
}

export function restoreOrder(ids, mode, current, saved, shuffle) {
  const valid = new Set(ids);
  const remaining = Array.isArray(saved)
    ? [...new Set(saved.filter((id) => valid.has(id)))]
    : [];
  const sequence =
    mode !== 2
      ? [...ids]
      : remaining.length === valid.size
        ? remaining
        : shuffle(ids);
  return { sequence, position: Math.max(0, sequence.indexOf(current)) };
}

export function lastSession(storage) {
  const slot = storage["practice:last"];
  if (!slot) return;
  const item = readRecord(storage[slot + ":last"]);
  if (item.who && item.title && item.id) return item;
}
