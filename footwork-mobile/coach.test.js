import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { simulate, plan, probes } from "./src/spar.js";
import { state, normalize } from "./src/lab.js";
const get = (f) => JSON.parse(readFileSync("public/" + f + ".json")),
  data = get("lab/spar"),
  shapes = Object.fromEntries(
    Object.entries(get("native/shapes")).map(([k, s]) => [
      k,
      s.map((box) => box.map((x) => x / 65536)),
    ]),
  );
const clips = get("lab/coach"),
  actors = get("lab/actors");
test("each observation resolves to a grounded command and the exact ranked frame before it", () => {
  const keys = new Set();
  for (const [who, xs] of Object.entries(clips)) {
    let key, track;
    for (const x of xs) {
      if (key !== x.id) {
        key = x.id;
        track = get("lab/" + key);
      }
      assert.ok(!keys.has(x.key));
      keys.add(x.key);
      const [lo, hi] = track.rounds[x.r];
      assert.ok(x.t - 12 >= lo && x.until <= hi);
      assert.equal(
        normalize(actors[who].cmd[state(track.players[x.side], x.t).id]),
        x.cmd,
      );
      const [a, b] = track.players.map((p) => state(p, x.t - 1));
      assert.equal(Math.round(Math.abs(a.x - b.x) * 10) / 10, x.d);
      if (x.event)
        assert.ok(
          track.players.some((p) => p.stun.some(([t]) => t === x.event)),
        );
    }
  }
});
test("each measured normal has valid data and simultaneous mirror starts are symmetric", () => {
  for (const [who, actor] of Object.entries(data)) {
    assert.ok(actor.walk.every((v) => v > 0));
    for (const cmd of Object.keys(actor.moves)) {
      const c = plan(who, who, 130, cmd);
      c.players[1].cmd = cmd;
      const r = simulate(data, shapes, c);
      if (r) assert.ok([0, 3].includes(r.result));
      c.d = 500;
      if (who === "Dhalsim" && cmd === "5MP")
        assert.equal(simulate(data, shapes, c).result, 3);
      c.players[1].cmd = "站立";
      assert.equal(simulate(data, shapes, c).result, 0);
    }
  }
});
test("changing lead time changes first contact, wall blocks retreat, missing samples stay unknown", () => {
  const c = plan("Ingrid", "Ingrid", 105, "5LP");
  c.players[1].cmd = "5LP";
  assert.equal(simulate(data, shapes, c).result, 3);
  c.players[1].wait = 2;
  assert.equal(simulate(data, shapes, c).result, 1);
  c.players.reverse();
  assert.equal(simulate(data, shapes, c).result, 2);
  c.players.reverse();
  Object.assign(c.players[1], { step: "后走", wait: 10, cmd: "站立" });
  c.wall = 0;
  assert.equal(simulate(data, shapes, c).frames[2][1].x, c.d);
  c.wall = 300;
  assert.ok(simulate(data, shapes, c).frames[2][1].x > c.d);
  c.players[0].who = "Missing";
  assert.equal(simulate(data, shapes, c), null);
});
test("distance probes account for root motion and remain reproducible", () => {
  const x = clips.Ingrid.find((v) => v.key === "4GJGWJMVV/0/1346/1");
  const tests = probes(data, shapes, "Ingrid", x);
  assert.deepEqual(
    tests.map((v) => v.config.players[0].wait),
    [3, 7],
  );
  for (const { config } of tests) {
    assert.equal(simulate(data, shapes, config).result, 1);
    config.players[0].wait--;
    assert.equal(simulate(data, shapes, config).result, 0);
  }
});
