import test from "node:test";
import assert from "node:assert/strict";
import { frameMeter } from "./src/frameMeter.js";
const webp = { file: "sample", format: "webp" };
const jab = { start: 4, active: 3, end: "7(9)" };
test("发生帧计入判定，收招取与片段匹配的长度", () => {
  const { cells } = frameMeter(jab, webp, 15);
  assert.deepEqual(cells, [
    ...Array(3).fill("startup"),
    ...Array(3).fill("active"),
    ...Array(9).fill("recovery"),
  ]);
});
test("英格丽德站重脚保留片头、多段间隔和片尾", () => {
  const { cells, offset } = frameMeter(
    { start: 9, active: "5(1)3", end: 19 },
    { file: "5hk-053126" },
    57,
  );
  assert.equal(offset, 5);
  assert.equal(cells[4], "neutral");
  assert.equal(cells[12], "startup");
  assert.equal(cells[13], "active");
  assert.equal(cells[18], "gap");
  assert.equal(cells[19], "active");
  assert.equal(cells[22], "recovery");
  assert.equal(cells[41], "neutral");
});
test("未知起点和不定时长不猜分段，手动起点不超出片段", () => {
  assert.equal(frameMeter(jab, webp, 22).offset, null);
  assert.equal(
    frameMeter({ ...jab, active: "until land" }, webp, 22).canAlign,
    false,
  );
  const { cells } = frameMeter(jab, webp, 22, 18);
  assert.equal(cells.length, 22);
  assert.equal(cells[21], "active");
});
