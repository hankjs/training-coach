import { readFileSync, writeFileSync } from "node:fs";
import { state, normalize } from "./src/lab.js";
const read = (id) => JSON.parse(readFileSync("public/lab/" + id + ".json"));
const actors = read("actors");
if (!process.argv.includes("--spar-only")) {
  const matches = read("matches"),
    clips = {};
  const neutral = [1, 2, 4, 5, 6, 9, 10, 11, 12, 13, 14, 15];
  for (const [id, ...names] of matches) {
    const { players, rounds } = read(id);
    for (const [side, p] of players.entries()) {
      const who = names[side],
        other = names[1 - side],
        q = players[1 - side];
      if (!actors[who]) continue;
      const rows = (clips[who] ??= []);
      for (const [t, a, length] of p.actions) {
        const cmd = normalize(actors[who].cmd[a]);
        if (!/^[25][LMH][PK]$/.test(cmd)) continue;
        const r = rounds.findIndex(
          ([start, end]) => start + 12 <= t && end >= t + 1,
        );
        if (r < 0) continue;
        const prev = state(p, t - 1),
          opp = state(q, t - 1);
        if (
          prev.y ||
          opp.y ||
          prev.stun ||
          opp.stun ||
          ![...neutral, 740].includes(prev.id)
        )
          continue;
        const rush = prev.id === 740;
        if (
          !rush &&
          Array.from({ length: 6 }, (_, i) => t - 1 - i).some((f) =>
            [p, q].some((u) => {
              const s = state(u, f);
              return s.stun || s.y || !neutral.includes(s.id);
            }),
          )
        )
          continue;
        const until = Math.min(t + length, t + 23, rounds[r][1]);
        const events = players.map((u) =>
          u.stun.find(([start]) => start >= t && start <= until),
        );
        const hit = events[side],
          contact = events[1 - side];
        const result =
          hit && contact && hit[0] === contact[0]
            ? "同时硬直"
            : hit && (!contact || hit[0] < contact[0])
              ? hit[2] === "hit"
                ? "己方受击"
                : "己方防御"
              : contact
                ? contact[2] === "hit"
                  ? "对方受击"
                  : "对方防御"
                : "未见硬直";
        const sign = Math.sign(opp.x - prev.x);
        const delta = Math.round(sign * (opp.x - state(q, t - 12).x) * 10) / 10;
        rows.push({
          id,
          r,
          t,
          side,
          other,
          cmd,
          rush,
          delta,
          d: Math.round(Math.abs(opp.x - prev.x) * 10) / 10,
          result,
          until,
          event: Math.min(hit?.[0] ?? Infinity, contact?.[0] ?? Infinity),
          key: [id, r, t, side].join("/"),
        });
      }
    }
  }
  console.log(Object.values(clips).flat().length, clips.Ingrid.length);
  writeFileSync("public/lab/coach.json", JSON.stringify(clips));
}
import { gunzipSync } from "node:zlib";
import { moveName } from "./src/native.js";
const native = (file) =>
  JSON.parse(readFileSync("public/native/" + file + ".json"));
const shapes = native("shapes"),
  samples = {};
for (const [who, [file, segments]] of Object.entries(native("index"))) {
  const actor = actors[who],
    buf = readFileSync("public/native/" + file + ".bin");
  const sets = (samples[who] = {
    walk: [
      parseFloat(actor.stats.fWalk) * 100,
      parseFloat(actor.stats.bWalk) * 100,
    ],
    moves: {},
  });
  for (const [, kind, l, r, , list] of segments) {
    if (kind !== "normals") continue;
    const raw = JSON.parse(gunzipSync(buf.subarray(l, r)));
    for (const [key, start, end] of list) {
      const cmd = moveName(key);
      if (!/^[25][LMH][PK]$/.test(cmd) || sets.moves[cmd]) continue;
      const rows = raw.slice(start, end + 1).map((x) => x[2]);
      const i = rows.findIndex(
        (p) => normalize(actor.cmd[p[3]]) === cmd && p[4] === 0,
      );
      if (i < 0) continue;
      const origin = raw[start + i - 1][2][0];
      const frames = rows
        .slice(i)
        .map(([x, y, right, , , h, s]) => [
          ((x - origin) * (right ? 1 : -1)) / 65536,
          h,
          s,
          y / 65536,
        ]);
      if (!frames.some((f) => shapes[f[2]].length)) continue;
      sets.moves[cmd] = frames;
      if (cmd[0] === "2") sets["蹲守"] = rows[i - 1][5];
    }
  }
  const idle = segments.find((c) => c[1] === "normals");
  const row = JSON.parse(gunzipSync(buf.subarray(idle[2], idle[3])))[
    idle[5][0][1] - 1
  ][2];
  sets["站立"] = row[5];
}
console.log(
  Object.entries(samples)
    .filter(([, s]) => Object.keys(s.moves).length !== 12 || !s["蹲守"])
    .map(([k, s]) => [k, Object.keys(s.moves).length]),
);
writeFileSync("public/lab/spar.json", JSON.stringify(samples));
