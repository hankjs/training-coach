import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const db = JSON.parse(readFileSync("./src/library.json"));
test("资料库已有角色可查帧表与连段，条目 ID 唯一", () => {
  const roster = Object.keys(db.fighters);
  for (const c of roster) {
    if (c === "Tifa") continue;
    assert.ok(
      db.frames.some((x) => x.c === c),
      c,
    );
    assert.ok(
      db.combos.some((x) => x.c === c),
      c,
    );
  }
  const rows = [...db.notes, ...db.frames, ...db.combos];
  assert.equal(new Set(rows.map((x) => x.id)).size, rows.length);
});
test("排位实录和资料库来源分开，击倒后归到压起身", () => {
  assert.equal(db.combos.filter((x) => x.tag === "排位实录").length, 257);
  assert.ok(db.notes.some((x) => x.tag === "起攻" && x.body.includes("5HK")));
  assert.ok(db.notes.some((x) => x.tag === "压起身" && x.body.includes("+38")));
  assert.equal(
    db.frames.find((x) => x.c === "Ingrid" && x.cmd === "5HK").block,
    -2,
  );
});
import { lineup, card } from "./src/roster.js";
test("33 名角色分别有两张不同的官网卡片", () => {
  assert.deepEqual(new Set(lineup), new Set(Object.keys(db.fighters)));
  assert.equal(lineup.length, 33);
  const files = new Set();
  for (const name of lineup) {
    const pair = [false, true].map((state) => {
      const file = "public" + card(name, state);
      files.add(file);
      const data = readFileSync(file);
      assert.equal(data.readUInt32BE(16), 575);
      assert.equal(data.readUInt32BE(20), 625);
      return data;
    });
    assert.ok(!pair[0].equals(pair[1]));
  }
  assert.equal(files.size, 66);
});
