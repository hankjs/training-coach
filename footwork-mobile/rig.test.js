import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { decode, moveName } from "./src/native.js";
import { nativeRig, pose } from "./src/rig.js";
import { normalize } from "./src/lab.js";
const json = (file) => JSON.parse(readFileSync("public/" + file + ".json"));
const shapes = json("native/shapes"),
  catalog = json("native/index"),
  actors = json("lab/actors");
test("all 30 actors produce finite joint positions across normal and movement clips", () => {
  for (const [name, [op, clips]] of Object.entries(catalog)) {
    const data = readFileSync("public/native/" + op + ".bin");
    for (const [, kind, l, r, , segments] of clips) {
      if (!segments.length) continue;
      const raw = JSON.parse(gunzipSync(data.subarray(l, r)));
      for (const [key, start, end] of segments) {
        const frames = decode(raw.slice(start, end + 1), shapes);
        const rig = nativeRig(
          frames,
          1,
          (id) => normalize(actors[name].cmd[id]),
          name,
        );
        if (kind === "normals") {
          const active = rig.filter((s, i) => frames[i].pair[1].strike.length);
          if (name === "Ingrid") {
            assert.ok(active.length && active.every((s) => s.track), key);
            for (const frame of active)
              assert.deepEqual(pose(frame), pose({ ...frame, stop: 5 }));
          } else assert.ok(rig.every((s) => !s.track));
        }
        if (name === "Ingrid" && moveName(key) === "2MK") {
          const p = pose(rig[14]);
          assert.ok(p.arms[1].end[1] <= 10 && p.legs[1].end[0] > 80);
        }
        if (name === "Ingrid" && moveName(key) === "2MP") {
          assert.equal(rig[18].track, 627);
          assert.equal(rig[18].age, 11);
        }
        for (const state of rig) {
          const p = pose(state);
          for (const joint of [...p.arms, ...p.legs])
            assert.ok(
              [...joint.root, ...joint.mid, ...joint.end].every(
                Number.isFinite,
              ),
              name + " " + key,
            );
        }
        if (name === "Ingrid" && moveName(key) === "5HK") {
          assert.ok(pose(rig[8]).legs[1].end[1] > 145);
          assert.ok(pose(rig[14]).legs[1].end[1] < 65);
          assert.equal(frames[13].pair[1].strike.length, 0);
          assert.equal(frames[14].pair[1].strike.length, 2);
        }
      }
    }
  }
});
test("attack age freezes during hitstop and poses can be scrubbed deterministically", () => {
  const sample = {
    cmd: "2MK",
    age: 7,
    targets: [
      [7, 102, 18],
      [9, 96, 18],
    ],
    id: 640,
  };
  const fixed = pose(sample);
  assert.deepEqual(pose({ ...sample, stop: 8 }), fixed);
  assert.ok(fixed.legs[1].end[0] > 80);
  assert.ok(fixed.legs[1].end[1] < 30);
  assert.deepEqual(pose(sample), fixed);
});
