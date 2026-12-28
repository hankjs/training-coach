import test from "node:test";
import assert from "node:assert/strict";
import {
  doneKey,
  trialKey,
  restoreOrder,
  readRecord,
  lastSession,
} from "./src/practiceProgress.js";

test("官方挑战沿用角色和关卡勾选，排位、自定义独立", () => {
  assert.equal(trialKey("Ingrid"), "trials:classic:Ingrid");
  assert.equal(doneKey("trial:1:4"), "1-4");
  assert.equal(doneKey("custom:4MK~HP"), "custom:4MK~HP");
  assert.equal(doneKey("rank:23"), "rank:23");
  for (const raw of ["null", "[1]", "oops", undefined])
    assert.deepEqual(readRecord(raw), {});
});
test("恢复四种模式当前位置，保留随机轮次，移除失效的连段", () => {
  const ids = ["a", "b", "c"];
  for (const mode of [0, 1, 2, 3]) {
    const result = restoreOrder(ids, mode, "b", ["b", "c", "d", "a"], () =>
      assert.fail(),
    );
    assert.deepEqual(result.sequence, mode === 2 ? ["b", "c", "a"] : ids);
    assert.equal(result.sequence[result.position], "b");
  }
  assert.equal(
    restoreOrder(ids, 2, "gone", null, (x) => [...x].reverse()).position,
    0,
  );
});
test("上次练习按角色和操作类型查找", () => {
  const storage = { "practice:last": "drill:Ingrid:modern" };
  assert.equal(lastSession(storage), undefined);
  const entry = { id: "trial:0:2", who: "Ingrid", title: "初级 3" };
  storage["drill:Ingrid:modern:last"] = JSON.stringify(entry);
  assert.deepEqual(lastSession(storage), entry);
});
