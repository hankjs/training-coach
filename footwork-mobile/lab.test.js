import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  measure,
  pokesFor,
  actions,
  boxes,
  checkpoints,
  state,
  firstContact,
} from "./src/lab.js";
const read = (name) => JSON.parse(readFileSync("public/lab/" + name + ".json"));
const actors = read("actors"),
  matches = read("matches");
test("5HK has a gap on display frame 14. 2MK uses a right-facing hurtbox.", () => {
  const a = actors.Ingrid.styles[0];
  assert.equal(boxes(a[618].strike, 7).length, 0);
  assert.ok(boxes(a[618].strike, 8).length);
  assert.equal(boxes(a[618].strike, 13).length, 0);
  assert.ok(boxes(a[618].strike, 14).length);
  assert.equal(boxes(a[618].strike, 17).length, 0);
  assert.ok(boxes(a[640].hurt, 8).some((b) => b[1] > 60));
  assert.deepEqual(
    actions(actors.Ingrid, { id: "f/Ingrid/normal/Stand HK", cmd: "5HK" }, 0),
    [618],
  );
});
test("horizontal clearance respects height and facing", () => {
  assert.equal(firstContact([[0, 90, 0, 20]], [[0, 40, 0, 10]], 145), 15);
  assert.equal(
    firstContact([[0, 90, 0, 20]], [[0, 40, 20, 50]], 100),
    Infinity,
  );
});
test("all exported shapes and speeds", () => {
  let n = 0,
    styles = 0;
  for (const c of Object.values(actors)) {
    for (const m of ["f", "b"]) {
      for (const k of ["Walk", "Dash", "DashDist", "Jump", "JumpDist"])
        assert.ok(parseFloat(c.stats[m + k]) > 0, m + k);
    }
    if (Object.keys(c.styles).length) n++;
    for (const style of Object.values(c.styles)) {
      styles++;
      for (const a of Object.values(style))
        for (const spans of [a.strike, a.hurt]) {
          let prev = -Infinity;
          for (const [start, end, b] of spans) {
            assert.ok(start >= prev && end > start);
            prev = end;
            for (const [l, r, y, t] of b || []) assert.ok(l < r && y < t);
          }
        }
    }
  }
  assert.equal(n, 30);
  console.log(styles, "styles");
});
test("all replay indexes resolve to source state before a grounded action", () => {
  const shots = read("shots"),
    expected = {};
  assert.equal(matches.length, 457);
  for (const [id, ...pair] of matches) {
    const d = read(id);
    for (const [i, c] of pair.entries()) {
      const p = d.players[i];
      for (const rows of [p.actions, p.x, p.airborne, p.stun, p.hp])
        assert.ok(
          rows.every(([f], j) => !j || f >= rows[j - 1][0]),
          id,
        );
      for (const [r, range] of d.rounds.entries()) {
        for (const t of range) assert.ok(Number.isFinite(state(p, t).x), id);
        for (const [t] of checkpoints(d, i, range))
          (expected[c] ??= []).push([id, r, t, i]);
      }
    }
  }
  for (const [key, clips] of Object.entries(expected)) {
    assert.deepEqual(shots[key].map((x) => x.slice(0, 4)).sort(), clips.sort());
    assert.ok(shots[key].every((x, i, all) => !i || x[4] <= all[i - 1][4]));
  }
});
test("separate checks against moving and stationary targets for every clip", () => {
  const { frames } = JSON.parse(readFileSync("src/library.json"));
  const shots = read("shots");
  const counts = [0, 0, 0];
  for (const [name, clips] of Object.entries(shots)) {
    const p = actors[name];
    const moves = pokesFor(
      p,
      frames.filter((x) => x.c === name),
    ).map((m) => p.styles[0][actions(p, m, 0)[0]]);
    const totals = [0, 0, 0];
    for (const [id, r, t, i, n] of clips) {
      const target = actors[matches.find((m) => m[0] === id)[2 - i]];
      const track = read(id);
      const eligible = moves.filter(
        (a) => measure(track, i, t, a, target).when,
      );
      assert.equal(eligible.length, n);
      const k = n
        ? 0
        : moves.some((a) => measure(track, i, t, a, target, true).when)
          ? 1
          : 2;
      totals[k]++;
      counts[k]++;
    }
    if (name === "Ingrid") console.log(name, totals);
  }
  console.log("moving / static only / no comparison", counts);
  assert.equal(counts[0], 618);
});
