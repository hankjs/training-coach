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
  routeCode,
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

test("角色专属连段不会作为其他角色的通用预设", () => {
  const sample = {
    frames: elena.map((f) => ({ ...f, c: "Test" })),
    combos: [],
  };
  const routes = routesFor("Test", sample);
  for (const code of examples) assert.equal(routes.has(code), false);
  sample.combos.push({ c: "Test", cmd: examples[0] });
  assert.ok(routesFor("Test", sample).has(examples[0]));
});

test("经典挑战按游戏索引覆盖 32 人 754 关，各关均有指令和示范按键时点", async () => {
  const { lineup } = await import("./src/roster.js");
  const trials = JSON.parse(readFileSync("src/trials.json"));
  assert.deepEqual(
    Object.keys(trials).sort(),
    lineup.filter((c) => c !== "Tifa").sort(),
  );
  const times = JSON.parse(readFileSync("src/trialTimes.json"));
  assert.equal(Object.keys(trials).length, 32);
  assert.deepEqual(
    [0, 1, 2].map((i) => Object.values(trials).flatMap((v) => v[i]).length),
    [243, 363, 148],
  );
  for (const [who, levels] of Object.entries(trials)) {
    assert.deepEqual(
      times[who].map((l) => l.length),
      levels.map((l) => l.length),
      who,
    );
    for (const presses of times[who].flat()) {
      assert.equal(presses[0][0], 0, who);
      let previous = -1;
      for (const [frame, keys] of presses) {
        assert.ok(Number.isInteger(frame) && frame > previous, who);
        assert.match(keys, /^[LMH][PK](\+[LMH][PK])*$/);
        previous = frame;
      }
    }
    assert.equal(levels.length, 3, who);
    for (const list of levels) {
      assert.ok(list.length > 0);
      for (const code of list) {
        assert.ok(code.length && code.trim() === code, who);
        assert.doesNotMatch(code, /  |6363214|undefined/);
      }
    }
  }
  assert.deepEqual(
    trials.Ryu.map((l) => l.length),
    [7, 9, 4],
  );
  assert.equal(trials.Elena[0][4], "2MP 214LP~6P");
  assert.equal(trials.Elena[1][0], "2LK 2LP 5LP 214LK");
  assert.ok(trials.Ingrid.flat().every(Boolean));
  assert.equal(trials.Arjun[1][13], "5HP~HP~HP 236236P");
  assert.equal(trials.Ed[0][5], "5MK 236LK");
  assert.equal(trials.Alex[0][8], "DI 2HP 236HP");
  assert.equal(trials.Mai[1][2], "j.HK 5HP 214HP 623HK");
  assert.deepEqual(times.Elena[1][0], [
    [0, "LK"],
    [20, "LP"],
    [42, "LP"],
    [54, "LK"],
  ]);
  assert.equal(
    parseRoute(
      trials.Cammy[0][4],
      db.frames.filter((f) => f.c === "Cammy"),
    )[1].cmd,
    "214LP",
  );
});

test("选择连段按来源及难度筛选，保留关号和排位原指令", async () => {
  const { catalog, filterRows } = await import("./src/drillList.js");
  const trials = JSON.parse(readFileSync("src/trials.json"));
  const rows = catalog({
    trials: trials.Ingrid,
    ranked: db.combos.filter((x) => x.tag === "排位实录" && x.c === "Ingrid"),
    custom: ["2LK 2LP", "2LK 2LP", "2LP 2MP 2MK 5LK"],
    frames: db.frames.filter((x) => x.c === "Ingrid"),
    compatible: () => true,
  });
  const advanced = filterRows(rows, 0, 2, "", false);
  assert.equal(advanced.length, 7);
  assert.ok(advanced.every((r) => r.code));
  assert.equal(advanced[0].code, "5MK 214MP 236236P");
  assert.equal(advanced[6].id, "trial:2:6");
  assert.equal(filterRows(rows, 0, 2, "", true).length, 7);
  assert.equal(filterRows(rows, 0, 0, "初级4", true)[0].code, "2MP 214MP");
  assert.equal(filterRows(rows, 1, -1, "", false).length, 257);
  assert.ok(
    filterRows(rows, 1, 0, "中芭蕾", true).some(
      (r) => r.code === "5LP 5LK 236MK",
    ),
  );
  assert.equal(filterRows(rows, 2, -1, "", false).length, 2);
  assert.equal(filterRows(rows, 2, 1, "2lp>2mp", false).length, 1);
  assert.equal(new Set(rows.map((r) => r.id)).size, rows.length);
});
test("随机队列每轮覆盖每个勾选项一次，跨轮避免连续重复", async () => {
  const { shuffle } = await import("./src/drillList.js");
  const ids = ["a", "b", "c"];
  for (const last of ids) {
    const round = shuffle(ids, last);
    assert.notEqual(round[0], last);
    assert.deepEqual(round.sort(), ids);
  }
  assert.deepEqual(shuffle(["a"], "a"), ["a"]);
});

test("英格丽德初级 1 先起跳再出重拳，落地接蹲重脚", () => {
  const frames = db.frames.filter((f) => f.c === "Ingrid");
  const route = parseRoute("j.HP 2HK", frames);
  assert.equal(routeCode(route), "j.HP 2HK");
  assert.deepEqual(parseRoute("9hp > 2hk", frames), route);
  assert.deepEqual(
    route.map((s) => s.cmd),
    ["起跳", "j.HP", "2HK"],
  );
  assert.deepEqual(demoSchedule(route), [0, 32, 57]);
  assert.equal(command([], 32, "HP", true), "j.HP");
  assert.equal(command([], 32, "HP"), "5HP");
  assert.equal(play(route, 0, 27).result, "miss");
  assert.equal(play(route, 0, 37).result, "miss");
  assert.equal(play(route, 0, 28, 49).result, "success");
  assert.equal(play(route, 0, 36, 65).result, "success");
  assert.equal(play(route, 0, 32, 52).result, "miss");
  assert.equal(play(route, 0, 32, 62).result, "miss");
  assert.throws(() => parseRoute("j.LP 2HK", frames));
});

test("可计时的跳攻挑战均按示范间隔出落地技", async () => {
  const { catalog } = await import("./src/drillList.js");
  const trials = JSON.parse(readFileSync("src/trials.json"));
  const times = JSON.parse(readFileSync("src/trialTimes.json"));
  let count = 0;
  for (const [who, levels] of Object.entries(trials)) {
    const frames = db.frames.filter((f) => f.c === who);
    const rows = catalog({
      trials: levels,
      frames,
      ranked: [],
      custom: [],
      compatible: () => true,
    });
    for (const row of rows.filter((r) => r.timed && r.code.startsWith("j."))) {
      const route = parseRoute(row.code, frames);
      const beats = demoSchedule(route);
      assert.equal(
        beats[2] - beats[1],
        times[who][row.level][row.trialIndex][1][0],
        who,
      );
      assert.equal(play(route, ...beats).result, "success", who);
      count++;
    }
  }
  assert.ok(count >= 31);
});

test("全部经典挑战可计时，逐关验证演示与方向、按键匹配", async () => {
  const { directionMatch, keyMatch, trialGlyphs } =
    await import("./src/trialInput.js");
  const trials = JSON.parse(readFileSync("src/trials.json"));
  let count = 0;
  for (const [who, levels] of Object.entries(trials)) {
    const frames = db.frames.filter((f) => f.c === who);
    levels.forEach((rows, level) =>
      rows.forEach((code, trialIndex) => {
        const steps = parseRoute(code, frames, { level, trialIndex });
        const tag = who + " " + code;
        assert.equal(
          play(steps, ...demoSchedule(steps)).result,
          "success",
          tag,
        );
        const inputs = demoSchedule(steps);
        for (const [i, step] of steps.entries()) {
          if (step.buffered) inputs[i] = inputs[i - 1] + 1;
        }
        assert.equal(play(steps, ...inputs).result, "success", tag);
        count++;
        for (const step of steps.filter((s) => s.source)) {
          const glyphs = trialGlyphs(step);
          assert.ok(
            glyphs.length && glyphs.every((x) => /^([1-9]|[LMH][PK])$/.test(x)),
            tag,
          );
          const keys = glyphs.filter((x) => x.length === 2);
          if (step.keys) assert.ok(keyMatch(step.keys, keys), tag);
          const path = [];
          let frame = 0;
          for (const n of glyphs.filter((x) => x.length === 1).map(Number)) {
            if (path.at(-1)?.dir === n) path.push({ dir: 5, frame: frame++ });
            path.push({ dir: n, frame: frame++ });
            if (path.length === 1 && step.dirs.startsWith("[")) frame += 30;
          }
          assert.ok(directionMatch(step, path, frame), tag + " " + step.cmd);
        }
      }),
    );
  }
  assert.equal(count, 754);
});

test("英格丽德 4MK~HP 判定后中脚，派生可保持后方向", async () => {
  const { directionMatch, keyMatch, modernChain } =
    await import("./src/trialInput.js");
  const frames = db.frames.filter((f) => f.c === "Ingrid");
  const route = parseRoute("4mk~hp", frames);
  assert.equal(routeCode(route), "4MK~HP");
  assert.deepEqual(demoSchedule(route), [0, 15]);
  const back = [{ dir: 4, frame: 0 }];
  assert.equal(directionMatch(route[0], [], 0), false);
  assert.ok(directionMatch(route[0], back, 0));
  assert.ok(directionMatch(route[1], back, 15));
  assert.ok(keyMatch(route[1].keys, ["HP"]));
  assert.equal(keyMatch(route[1].keys, ["HK"]), false);
  assert.equal(play(route, 0, 0).result, "miss");
  for (const t of [1, 5, 10, 15, 19]) {
    assert.equal(play(route, 0, t).result, "success");
    assert.equal(play(modernChain(route, frames), 0, t).result, "success");
  }
  assert.equal(play(route, 0, 1).base, 15);
  assert.equal(play(route, 0, 20).result, "miss");
  assert.deepEqual(
    modernChain(route, frames).map((s) => s.cmd),
    ["4M", "M"],
  );
});

test("示范判定拒绝少蓄力、漏斜方向、漏同按或重复按同一键", async () => {
  const { directionMatch, keyMatch } = await import("./src/trialInput.js");
  const match = (dirs, seq) =>
    directionMatch(
      { dirs },
      seq.map((dir, frame) => ({ dir, frame })),
      seq.length,
    );
  assert.equal(match("[4]6", [4, 6]), false);
  assert.equal(match("236236", [2, 3, 6]), false);
  assert.equal(match("214", [2, 4]), false);
  assert.equal(match("66", [6]), false);
  assert.ok(match("66", [6, 5, 6]));
  assert.equal(keyMatch("PP", ["MP", "MP"]), false);
  assert.equal(keyMatch("HP+HK", ["HP"]), false);
  assert.ok(keyMatch("PP", ["LP", "HP"]));
});

test("嘉米 4MP~HK 提前按派生不提前开放后续 5HK", () => {
  const route = parseRoute(
    "4MP~HK 5HK",
    db.frames.filter((f) => f.c === "Cammy"),
  );
  assert.deepEqual(demoSchedule(route), [0, 13, 64]);
  assert.deepEqual(bounds(play(route, 0, 1), route[2]), {
    open: 60,
    close: 68,
  });
  assert.equal(play(route, 0, 1, 52).result, "miss");
  assert.equal(play(route, 0, 1, 60).result, "success");
});
