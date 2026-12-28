import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  demoSchedule,
  bounds,
  command,
  dash,
  examples,
  judge,
  parseRoute,
  routesFor,
  trial,
} from "./src/combo.js";
const db = JSON.parse(readFileSync("src/library.json"));
const elena = db.frames.filter((f) => f.c === "Elena");
const [lights, rush] = examples.map((t) => parseRoute(t, elena));
function play(route, ...times) {
  const r = trial();
  for (const f of times) judge(r, route, f, route[r.step]?.cmd);
  return r;
}
test("艾莲娜下轻脚连打取消，提前按不会提前收招", () => {
  const a = play(lights, 0, 9);
  assert.equal(a.base, 14);
  assert.deepEqual(bounds(a, lights[2]), { open: 33, close: 37 });
  assert.equal(play(lights, 0, 9, 32).reason, "早了 1F");
  assert.equal(play(lights, 0, 9, 38).reason, "晚了 1F");
  assert.equal(play(lights, 0, 9, 33, 47).result, "success");
  assert.equal(play(lights, 0, 9, 37, 52).result, "success");
  assert.equal(play(lights, 0, 9, 37, 53).result, "miss");
});
test("绿冲错过确认窗口、提前目押、超时和错键均失败", () => {
  assert.deepEqual(parseRoute("2mp > DRC, 5MK, 2hp", elena), rush);
  assert.equal(play(rush, 0, 2).result, "miss");
  assert.equal(play(rush, 0, 22).result, "miss");
  assert.equal(play(rush, 0, 21, 30, 63).result, "success");
  assert.equal(play(rush, 0, 12, 25, 56).result, "miss");
  assert.equal(play(rush, 0, 12, 25, 57).result, "success");
  const r = play(rush, 0);
  judge(r, rush, 21);
  assert.equal(r.result, "");
  judge(r, rush, 22);
  assert.equal(r.result, "miss");
  const bad = play(lights, 0);
  judge(bad, lights, 11, "5LP");
  assert.match(bad.reason, /需要 2LP/);
});
test("四分之一圈必须经过斜方向，按钮不得过期。前前与回中双中键可绿冲", () => {
  const path = (...dirs) => dirs.map((dir, frame) => ({ dir, frame }));
  assert.equal(command(path(2, 1, 4), 7, "LK"), "214LK");
  assert.notEqual(command(path(2, 1, 4), 8, "LK"), "214LK");
  assert.notEqual(command(path(2, 4), 2, "LK"), "214LK");
  assert.equal(command(path(2, 3, 6), 3, "HP"), "236HP");
  assert.equal(command(path(2, 5), 3, "DRC"), "DRC");
  assert.notEqual(command(path(2), 3, "DRC"), "DRC");
  assert.equal(dash(path(6, 5, 6)), true);
  assert.equal(dash(path(6, 3, 6)), false);
});
test("拒绝不可取消、无法衔接和不支持的自定义连段", () => {
  for (const text of [
    "2LK DRC 5LP",
    "2MP 2HP",
    "DRC 5MK",
    "2MP DRC DRC 5LP",
    "5MK 214LK 5LP",
    "5LP 214HK 2MP",
    "5LP",
  ])
    assert.throws(() => parseRoute(text, elena));
});
test("每条预设都能在有效区间内完成，缺帧表的角色不生成", () => {
  for (const who of Object.keys(db.fighters)) {
    const routes = routesFor(who, db);
    assert.equal(routes.size > 0, who !== "Tifa", who);
    for (const [name, steps] of routes) {
      const r = play(steps, ...demoSchedule(steps));
      assert.equal(r.result, "success", who + " " + name);
    }
  }
});
