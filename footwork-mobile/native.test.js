import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { decode, camera, decompress, moveName, unpack } from "./src/native.js";
const read = (name) => readFileSync("public/native/" + name);
const index = JSON.parse(read("index.json")),
  shapes = JSON.parse(read("shapes.json"));
test("actor-space rectangles are mirrored once and translated on both axes", () => {
  const rects = { 1: [[20, 70, 40, 60, 3]], 2: [] };
  const sample = (right) => unpack([-150, 25, right, 600, 4, 1, 2], rects);
  assert.deepEqual(sample(1).hurt, [[-130, -80, 65, 85, 3]]);
  assert.deepEqual(sample(0).hurt, [[-220, -170, 65, 85, 3]]);
});
test("Ingrid 5HK actual startup and displacement, including source frame zero", async () => {
  const [op, clips] = index.Ingrid;
  const c = clips.find((c) => c[5].some(([key]) => key === "HK"));
  const [, l, r] = c[5].find(([key]) => key === "HK");
  const frames = decode(
    (await decompress(read(op + ".bin").subarray(c[2], c[3]))).slice(l, r + 1),
    shapes,
  );
  assert.equal(frames[0].pair[1].af, 0);
  assert.equal(
    frames.findIndex((x) => x.attack),
    8,
  );
  assert.equal(frames[8].pair[1].id, 618);
  assert.equal(frames[8].f, 1188);
  assert.equal(
    ((frames[8].pair[1].x - frames[0].pair[1].x) / 6553600).toFixed(4),
    "-0.3392",
  );
});
test("all indexed segments, timing and bounds for fixed camera", () => {
  let total = 0,
    clips = 0,
    freeze = 0;
  for (const [id, records] of Object.values(index)) {
    const data = read(id + ".bin");
    const keys = new Set();
    for (const [, kind, l, r, n, segments] of records) {
      const frames = decode(
        JSON.parse(gunzipSync(data.subarray(l, r))),
        shapes,
      );
      total += frames.length;
      clips++;
      assert.equal(frames.length, n);
      const [x, y, w, h] = camera(frames, false).split(" ").map(Number);
      for (const f of frames) {
        if (f.freeze) freeze++;
        for (const p of f.pair)
          for (const rows of [p.hurt, p.strike])
            for (const [a, b, c, d] of rows) {
              assert.ok(
                a >= x * 65536 &&
                  b <= (x + w) * 65536 &&
                  -d >= y * 65536 &&
                  -c <= (y + h) * 65536,
              );
            }
      }
      for (const [k, lo, hi] of segments) {
        keys.add(kind + moveName(k));
        assert.ok(lo >= 0 && hi < n && hi >= lo);
      }
    }
    assert.equal(keys.size, 28);
  }
  assert.equal(total, 1248949);
  assert.equal(clips, 6354);
  assert.ok(freeze > 0);
});
