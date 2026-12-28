import { readFileSync, writeFileSync } from "node:fs";
import { checkpoints, measure, actions, pokesFor } from "./src/lab.js";
const path = "public/lab/";
const read = (id) => JSON.parse(readFileSync(path + id + ".json"));
const actors = read("actors");
const { frames } = JSON.parse(readFileSync("src/library.json"));
const normals = Object.fromEntries(
  Object.entries(actors).map(([c, p]) => [
    c,
    pokesFor(
      p,
      frames.filter((m) => m.c === c),
    ).map((m) => p.styles[0][actions(p, m, 0)[0]]),
  ]),
);
const matches = read("matches"),
  shots = {};
for (const [id, ...names] of matches) {
  const track = read(id);
  for (const [side, name] of names.entries()) {
    track.rounds.forEach((range, r) => {
      for (const [t] of checkpoints(track, side, range)) {
        const n = (normals[name] || []).filter(
          (a) => measure(track, side, t, a, actors[names[1 - side]]).when,
        ).length;
        (shots[name] ??= []).push([id, r, t, side, n]);
      }
    });
  }
}
for (const clips of Object.values(shots)) clips.sort((a, b) => b[4] - a[4]);
console.log(
  Object.values(shots)
    .flat()
    .filter((x) => x[4]).length,
  shots.Ingrid.filter((x) => x[4]).length,
  shots.Ingrid[0],
  shots.Ryu[0],
);
writeFileSync(path + "shots.json", JSON.stringify(shots));
console.log(shots.Ingrid.length);
