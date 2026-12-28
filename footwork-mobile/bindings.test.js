import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  activeProfile,
  readSettings,
  defaults,
  bind,
  keyboardMap,
  padActions,
  modernInputs,
  modernOption,
  modernCommand,
} from "./src/bindings.js";
import { routesFor } from "./src/combo.js";
const db = JSON.parse(readFileSync("src/library.json"));
test("经典和现代各有默认和四个独立方案，分别记住所选方案", () => {
  const s = readSettings(null);
  assert.deepEqual(
    s.profiles.map((group) => group.length),
    [5, 5],
  );
  s.selected = [2, 4];
  bind(activeProfile(s).keyboard, "LK", "KeyF");
  s.mode = 1;
  bind(activeProfile(s).pad, "Assist", 0);
  assert.equal(s.profiles[0][4].keyboard.LK, "KeyJ");
  assert.equal(s.profiles[1][2].pad.Assist, 7);
  assert.deepEqual(readSettings(JSON.stringify(s)), s);
  assert.deepEqual(readSettings("{"), readSettings(null));
});
test("旧版共享自定义按模式与原编号迁移，保留当前选择和默认改键", () => {
  const old = {
    active: 5,
    profiles: [false, true, false, false, true, true].map(defaults),
  };
  bind(old.profiles[0].keyboard, "LP", "KeyG");
  bind(old.profiles[3].pad, "LK", 1);
  bind(old.profiles[5].keyboard, "Assist", "KeyF");
  const s = readSettings(JSON.stringify(old));
  assert.equal(s.mode, 1);
  assert.deepEqual(s.selected, [0, 4]);
  assert.equal(activeProfile(s).keyboard.Assist, "KeyF");
  assert.equal(s.profiles[0][0].keyboard.LP, "KeyG");
  assert.equal(s.profiles[0][2].pad.LK, 1);
  assert.deepEqual(s.profiles[0][4], defaults(false));
  assert.deepEqual(s.profiles[1][2], defaults(true));
});
test("改键互换、清除、方向键覆盖与手柄零号按钮", () => {
  const p = defaults(false);
  assert.equal(bind(p.keyboard, "LK", "KeyU"), "LP");
  assert.equal(keyboardMap(p).get("KeyJ"), "LP");
  bind(p.keyboard, "LK", null);
  assert.equal(keyboardMap(p).has("KeyU"), false);
  bind(p.keyboard, "Retry", "ArrowDown");
  assert.equal(keyboardMap(p).get("ArrowDown"), "Retry");
  bind(p.pad, "HP", 0);
  assert.deepEqual(
    padActions({ buttons: [{ pressed: true }], axes: [0, 1] }, p),
    ["HP", "D"],
  );
  assert.equal(p.pad.LK, 5);
});
test("艾莲娜现代辅助键与手搓必杀按角色解析", () => {
  const inputs = modernInputs(db.frames.filter((x) => x.c === "Elena"));
  assert.equal(modernOption(inputs, "5LP", 1), undefined);
  assert.equal(modernCommand(inputs, 5, "", "Medium", true, 0), "2MP");
  assert.equal(modernCommand(inputs, 5, "", "Heavy", true, 2), "5MK");
  assert.equal(modernCommand(inputs, 4, "214", "Light", false, 3), "214LK");
  assert.equal(modernCommand(inputs, 5, "", "SP", false, 3), "236LK");
});
test("所有标为可用的现代预设逐步反查得到相同招式", () => {
  for (const who of Object.keys(db.fighters)) {
    const inputs = modernInputs(db.frames.filter((x) => x.c === who));
    for (const route of routesFor(who, db).values()) {
      if (
        route.some((s, i) => s.cmd !== "DRC" && !modernOption(inputs, s.cmd, i))
      )
        continue;
      route.forEach(({ cmd }, i) => {
        if (cmd === "DRC") return;
        const m = modernOption(inputs, cmd, i);
        assert.equal(
          modernCommand(
            inputs,
            +m.dir.at(-1),
            m.dir.length > 1 ? m.dir : "",
            m.key,
            m.auto,
            i,
          ),
          cmd,
          who,
        );
      });
    }
  }
});

test("英格丽德现代跳重拳使用空中辅助重，落地斜下重为蹲重脚", () => {
  const inputs = modernInputs(db.frames.filter(f => f.c === "Ingrid"));
  assert.equal(modernOption(inputs, "j.HP", 1).auto, true);
  assert.equal(modernCommand(inputs, 8, "", "Heavy", true, 1), "j.HP");
  assert.notEqual(modernCommand(inputs, 8, "", "Heavy", false, 1), "j.HP");
  assert.equal(modernCommand(inputs, 3, "", "Heavy", false, 2), "2HK");
});
