import { motionKey, motionSample } from "./motionTracks.js";
// Geometry stays in the simulation. This rig only produces artwork in local,
// right-facing hundredths, with +Y up. No inferred joint feeds a collision test.
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const mix = (x, y, k) => x + (y - x) * k;
const blend = (a, b, k) => [mix(a[0], b[0], k), mix(a[1], b[1], k)];
function ease(x) {
  x = clamp(x);
  return x * x * (3 - 2 * x);
}
function hinge(a, b, len, turn) {
  const x = b[0] - a[0],
    y = b[1] - a[1],
    d = Math.max(1, Math.hypot(x, y));
  // Foreshortening limits protrusion on folded limbs.
  const h =
    turn *
    Math.min(len * 0.84, Math.sqrt(Math.max(0, len * len - (d * d) / 4)));
  return [(a[0] + b[0]) / 2 - (y / d) * h, (a[1] + b[1]) / 2 + (x / d) * h];
}
function choreograph(points) {
  const pair = (i) => points.slice(i, i + 2);
  const hip = pair(0),
    chest = pair(2);
  function limb(i, leg) {
    const start = leg ? hip : chest;
    const root = [start[0] + (leg ? 6 : -9) * (i ? 1 : -1), start[1]];
    const end = pair((leg ? 4 : 8) + 2 * i);
    const len = leg ? 44 : 33;
    const mid = hinge(root, end, len, leg ? (i ? 1 : 0.52) : -1);
    // Keep the extended striking leg straight in projection. Ease the knee
    // toward the line between the joints as the leg reaches full extension.
    if (leg) {
      const straight = ease(
        (Math.hypot(end[0] - root[0], end[1] - root[1]) - 59) / 20,
      );
      const centre = blend(root, end, 0.5);
      mid[0] = mix(
        centre[0] + Math.abs(mid[0] - centre[0]),
        centre[0],
        straight,
      );
      mid[1] = Math.max(9, mix(mid[1], centre[1], straight));
    }
    return { root, mid, end, rotation: leg ? points[12 + i] : 0, active: 0 };
  }
  return {
    hip,
    chest,
    head: [chest[0] + 6, chest[1] + 21],
    legs: [limb(0, true), limb(1, true)],
    arms: [limb(0, false), limb(1, false)],
    hit: 0,
    guard: 0,
    action: 1,
    extend: 0,
  };
}
export function pose(s) {
  if (s.track && !s.hit && !s.guard) {
    const points = motionSample(s.track, s.age);
    if (points) return choreograph(points);
  }
  const {
    age: t,
    cmd = "",
    id,
    air = 0,
    step = 0,
    stop = false,
    hit = 0,
    guard = 0,
    targets = [],
    travel = 0,
  } = s;
  const strength = cmd.includes("H") ? 1 : cmd.includes("M") ? 0.65 : 0.35;
  const kick =
    cmd.includes("K") || (!cmd.includes("P") && targets[0]?.[2] < 70);
  const first = targets[0]?.[0],
    last = targets.at(-1)?.[0];
  const ready = targets.length ? ease((t + 0.2) / (first + 0.2)) : 0;
  const restore = targets.length ? ease((t - last) / (6 + strength * 10)) : 0;
  const extend = targets.length
    ? ease(1 - (first - t) / (2 + strength * 4)) *
      (1 - ease((t - last) / (4 + strength * 5)))
    : 0;
  const load = Math.sin(ready * Math.PI) * (1 - restore);
  const action = ready * (1 - restore);
  const squat = cmd.startsWith("2") && /^2[LMH][PK]/.test(cmd);
  const crouch =
    s.duck ??
    (squat || cmd === "蹲" || id === 5
      ? ease((t + 1) / 4 + (squat ? 1 : 0))
      : id === 6
        ? 1 - ease((t + 1) / 5)
        : 0);
  const jump = ease(air / 53);
  const prep =
    id >= 33 && id <= 35
      ? ease((t + 1) / 3)
      : id >= 39 && id <= 41
        ? 1 - ease(t / 4)
        : 0;
  const rush = id === 17 || id === 18;
  const stride = step || rush ? Math.sin((travel * Math.PI) / 43) : 0;
  const shift = rush ? Math.sin(Math.PI * clamp(t / (id === 17 ? 20 : 23))) : 0;
  const recoil = hit ? clamp(hit / 10 + 0.25) : 0,
    block = guard ? clamp(guard / 6 + 0.3) : 0;
  const breath = !stop && id <= 2 ? Math.sin((t * Math.PI) / 28) * 1.9 : 0;
  const base =
    84 - 39 * crouch - 20 * prep - 10 * shift - 5 * Math.abs(stride) + breath;
  let target = [85, kick ? 80 : 115];
  if (targets.length) {
    let k = targets.findIndex((a) => a[0] >= t);
    if (k < 0) k = targets.length - 1;
    const a = targets[Math.max(0, k - 1)],
      b = targets[k];
    target = blend(
      a.slice(1),
      b.slice(1),
      clamp((t - a[0]) / Math.max(1, b[0] - a[0])),
    );
  }
  const high = clamp((target[1] - 72) / 60);
  const push = kick ? 0 : extend * strength;
  const hip = [
    -6 -
      7 * crouch -
      7 * load +
      push * 12 +
      extend * (kick ? 6 : 0) -
      recoil * 5,
    base - 9 * load + extend * (kick ? high * 7 - 8 * crouch : 0) + jump * 7,
  ];
  const lean =
    10 +
    11 * crouch +
    prep * 9 +
    shift * (id === 17 ? 26 : -22) -
    load * 15 * strength -
    recoil * 37 -
    block * 11 +
    (kick ? -extend * (25 + high * 12 + crouch * 16) : push * 22);
  const lift =
    47 -
    8 * crouch -
    6 * prep -
    8 * shift -
    11 * push * clamp((100 - target[1]) / 45);
  const chest = [
    hip[0] + lean,
    hip[1] + Math.sqrt(Math.max(23 ** 2, lift * lift - lean * lean * 0.67)),
  ];
  const head = [
    chest[0] + 6 + push * 6 - recoil * 6,
    chest[1] + 22 - 4 * crouch,
  ];
  const arm = [chest[0] - 9 + push * 17, chest[1] - 1],
    farArm = [chest[0] + 10 - push * 12, chest[1] + 1];
  const legs = [],
    arms = [];
  const walking = step || rush;
  // Alternating support: the planted foot travels backwards at root speed.
  function footPhase(offset) {
    const phase = ((((travel + offset) % 86) + 86) % 86) / 86;
    return phase < 0.5
      ? [21.5 - 86 * phase, 0]
      : [
          -21.5 + 43 * ease(2 * phase - 1),
          Math.sin(Math.PI * (2 * phase - 1)) * 14,
        ];
  }
  for (let i = 0; i < 2; i++) {
    const front = i === 1,
      d = front ? 1 : -1;
    const origin = [hip[0] + d * 6, hip[1]];
    const [walkX, walkY] = footPhase(i * 43 + 21.5);
    let ankle = [
      d * (35 + 7 * load + shift * 11) +
        (walking ? walkX * (s.weight ?? 1) : 0),
      8 + (walking ? walkY * (s.weight ?? 1) : 0),
    ];
    if (crouch) ankle = blend(ankle, front ? [28, 8] : [-42, 8], crouch);
    ankle = blend(ankle, front ? [20, 51] : [-34, 40], jump);
    let rotation = jump * (front ? -0.5 : -1);
    if (front && kick) {
      const chamber =
        Math.max(load, Math.sin(Math.PI * restore)) * (crouch ? 0.19 : 0.85);
      ankle = blend(ankle, [18, 65 + 19 * high], chamber);
      const tilt = clamp(
        Math.atan2(target[1] - hip[1], target[0] - hip[0]) * 0.75,
        -0.4,
        1.4,
      );
      const aim = [
        clamp(target[0] - 16 * Math.cos(tilt), 14, 101),
        clamp(target[1] - 15 * Math.sin(tilt), 9, 154),
      ];
      ankle = blend(ankle, aim, extend);
      rotation = mix(rotation, tilt, extend);
    } else if (!front && kick)
      ankle = blend(ankle, [-14, 8], extend * (1 - jump) * (1 - crouch));
    const bend = front ? 1 : 0.52;
    const knee = hinge(origin, ankle, 44, bend);
    if (front && kick) {
      const bendUp = extend * clamp((target[1] - hip[1]) / 48);
      knee[0] += bendUp * 32;
      knee[1] -= bendUp * 3;
    }
    legs.push({
      root: origin,
      mid: knee,
      end: ankle,
      rotation,
      active: front && kick ? extend : 0,
    });
  }
  for (let i = 0; i < 2; i++) {
    const near = i === 1;
    const shoulder = near ? arm : farArm;
    let wrist = [
      chest[0] + (near ? 10 : 37) + stride * (near ? 6 : -6),
      chest[1] + (near ? 8 : -1) + jump * (near ? 6 : -12),
    ];
    if (!kick && near) {
      wrist = blend(wrist, [chest[0] - 17, chest[1] - 14], load);
      wrist = blend(
        wrist,
        [clamp(target[0] - 9, 25, 107), clamp(target[1], 30, 174)],
        extend,
      );
    } else {
      wrist = blend(
        wrist,
        [chest[0] + (near ? -24 : 18), chest[1] + (near ? -24 : 11)],
        action,
      );
    }
    wrist = blend(
      wrist,
      [chest[0] + (near ? 17 : 25), chest[1] + (near ? 12 : 20)],
      block,
    );
    wrist = blend(wrist, [chest[0] + (near ? -14 : 32), chest[1] - 21], recoil);
    const elbow = hinge(shoulder, wrist, 33, -1);
    arms.push({
      root: shoulder,
      mid: elbow,
      end: wrist,
      active: near && !kick ? extend : 0,
    });
  }
  return {
    hip,
    chest,
    head,
    legs,
    arms,
    hit: recoil,
    guard: block,
    action,
    extend,
  };
}
export function nativeRig(frames, side, cmdFor, who) {
  let distance = 0;
  const states = frames.map((frame, n) => {
    const p = frame.pair[side],
      prev = frames[n - 1]?.pair[side],
      dir = p.right ? 1 : -1;
    const walking = [9, 13, 17, 18, 11, 15].includes(p.id);
    if (walking && prev) distance += ((p.x - prev.x) * dir) / 65536;
    else distance = 0;
    return {
      id: p.id,
      track: motionKey(who, p.id),
      age: p.af,
      cmd: cmdFor(p.id) || "",
      air: p.y / 65536,
      step: walking,
      weight: [11, 15].includes(p.id)
        ? 1 - ease((p.af + 1) / 5)
        : ease((p.af + 1) / 4),
      travel: distance,
      hit: p.hit,
      guard: p.block,
      stop: p.stop,
      targets: [],
    };
  });
  for (let start = 0; start < states.length;) {
    let end = start + 1;
    while (
      end < states.length &&
      states[end].id === states[start].id &&
      states[end].age >= states[end - 1].age
    )
      end++;
    const targets = [];
    for (let i = start; i < end; i++) {
      const p = frames[i].pair[side];
      if (!p.strike.length || targets.at(-1)?.[0] === p.af) continue;
      // When a high and a low contact coexist, use the lower one to
      // stage the downswing. Both measured boxes remain on the overlay.
      const leg = states[i].cmd.includes("K");
      const b = p.strike.reduce((a, b) => {
        const gap = (a[2] + a[3] - b[2] - b[3]) / 131072;
        if (leg && Math.abs(gap) > 55) return gap > 0 ? b : a;
        return p.right ? (a[1] > b[1] ? a : b) : a[0] < b[0] ? a : b;
      });
      const vertical = leg && b[3] - b[2] > 1.9 * (b[1] - b[0]);
      targets.push([
        p.af,
        (p.right ? b[1] - p.x : p.x - b[0]) / 65536,
        ((vertical ? b[3] - 14 * 65536 : (b[2] + b[3]) / 2) - p.y) / 65536,
      ]);
    }
    for (let i = start; i < end; i++) states[i].targets = targets;
    start = end;
  }
  return states;
}
