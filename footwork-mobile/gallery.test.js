import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { webpFrames } from "./src/webp.js";
import { GifReader } from "omggif";

const frames = JSON.parse(readFileSync("src/library.json")).frames;
const moves = frames
  .filter((f) => f.clips)
  .map((f) => ({ ...f, clips: f.clips.filter((v) => !v.format) }))
  .filter((f) => f.clips.length);
const dir = "public/sf6-moves/";
test("实录覆盖 61 个招式条目，区分跳跃、空中、纹章和 SA3 结果", () => {
  assert.equal(moves.length, 61);
  assert.ok(moves.every((f) => f.c === "Ingrid"));
  const get = (cmd) => moves.find((f) => f.cmd === cmd);
  assert.equal(get("8HK").clips[0].input, "9HK");
  assert.equal(get("214HP").start, undefined);
  assert.equal(get("214HP (air)").start, undefined);
  assert.match(
    get("214HP (air 2 stock)").clips[0].file,
    /^solar-burst-h-crest2/,
  );
  assert.match(get("214HP (1 stock)").clips[0].file, /^sun-flare-h-crest1/);
  assert.equal(get("236236K").clips.length, 3);
  assert.equal(get("214214P").clips.length, 3);
  assert.deepEqual(
    get("236236P").clips.map((v) => v.variant),
    ["被防", "命中"],
  );
  assert.match(get("236236P (CA)").clips[0].file, /^cosmic-ray-ca/);
});
test("离线 GIF 与清单一一对应，逐帧合成可保留上帧像素", () => {
  const files = moves.flatMap((f) => f.clips.map((v) => v.file + ".gif"));
  assert.equal(files.length, 66);
  assert.deepEqual(
    files.sort(),
    readdirSync(dir)
      .filter((x) => x.endsWith(".gif"))
      .sort(),
  );
  let total = 0;
  for (const file of files) {
    const gif = new GifReader(readFileSync(dir + file));
    const first = gif.frameInfo(0);
    assert.equal(first.transparent_index, null);
    assert.equal(first.width, gif.width);
    assert.equal(first.height, gif.height);
    for (let i = 0; i < gif.numFrames(); i++) {
      const info = gif.frameInfo(i);
      assert.equal(info.disposal, 1, file);
      assert.ok(info.delay > 0);
      total++;
    }
  }
  assert.equal(total, 10526);
});

test("每个本地 WebP 仅关联清单指定的角色和招式，且可逐帧解析", () => {
  const rows = JSON.parse(readFileSync("src/fight-data.json"));
  const ids = new Map(rows.map(([id, file]) => [file, id]));
  assert.equal(ids.size, rows.length);
  const found = new Set();
  for (const move of frames) {
    for (const clip of move.clips ?? []) {
      if (clip.format !== "webp") continue;
      assert.equal(ids.get(clip.file), move.id);
      assert.equal(move.id.split("/")[1], move.c);
      assert.ok(!found.has(clip.file));
      found.add(clip.file);
      const buffer = readFileSync("public/fight-data/" + clip.file + ".webp");
      const bytes = buffer.buffer.slice(
        buffer.byteOffset,
        buffer.byteOffset + buffer.length,
      );
      const { frames: parts } = webpFrames(bytes);
      assert.ok(parts.length >= 2, clip.file);
      for (const part of parts) {
        assert.match(
          Buffer.from(part.payload.subarray(0, 4)).toString(),
          /^(VP8 |VP8L|ALPH)$/,
          clip.file,
        );
      }
    }
  }
  assert.deepEqual(
    found,
    new Set(
      readdirSync("public/fight-data")
        .filter((file) => file.endsWith(".webp"))
        .map((file) => file.slice(0, -5)),
    ),
  );
});
