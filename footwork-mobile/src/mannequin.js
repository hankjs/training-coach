// Articulated training mannequin, drawn in actor-local coordinates.
import { pose } from "./rig.js";
const suits = [
  ["#ff8761", "#ffb076", "#ca4c48", "#673545", "#ffe1b4"],
  ["#48dce4", "#a8f5fa", "#2289aa", "#20425e", "#dcffff"],
];
const ink = "#0c1021",
  dark = "#1a2338",
  metal = "#495375",
  white = "#fff6da";
export function mannequin(c, s, index) {
  const p = pose(s),
    [main, light, mid, shade, shine] = suits[index];
  const path = (d, fill, outline = ink, w = 1.5) => {
    const g = new Path2D(d);
    c.fillStyle = fill;
    c.fill(g);
    if (outline) {
      c.lineWidth = w;
      c.strokeStyle = outline;
      c.stroke(g);
    }
  };
  function oval(x, y, r, h, color, border) {
    c.beginPath();
    c.ellipse(x, y, r, h, 0, 0, Math.PI * 2);
    c.fillStyle = color;
    c.fill();
    if (border) {
      c.lineWidth = 1.5;
      c.strokeStyle = border;
      c.stroke();
    }
  }
  function grad(x, y, a, b, ...colors) {
    const g = c.createLinearGradient(x, y, a, b);
    colors.forEach((k, i) => g.addColorStop(i / (colors.length - 1), k));
    return g;
  }
  function place(pt, angle, fn) {
    c.save();
    c.translate(...pt);
    c.rotate(angle);
    fn();
    c.restore();
  }
  function joint(pt, r, bright) {
    oval(...pt, r, r, dark, ink);
    oval(pt[0], pt[1], r * 0.68, r * 0.68, bright ? mid : metal);
    oval(pt[0], pt[1], r * 0.36, r * 0.36, bright ? light : shade);
  }
  function segment(a, b, w, v, far, armored) {
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 1) return;
    place(a, Math.atan2(b[1] - a[1], b[0] - a[0]), () => {
      c.scale(length / 40, 1);
      const base = far
        ? grad(0, -w, 0, w, ink, shade, dark)
        : grad(0, -w, 0, w, dark, metal, "#27314c", ink);
      path(
        "M0 " +
          -w * 0.78 +
          " Q13 " +
          -w * 1.4 +
          " 34 " +
          -v +
          " L40 " +
          -v * 0.8 +
          " L40 " +
          v * 0.8 +
          " Q21 " +
          w * 0.8 +
          " 11 " +
          w +
          " L0 " +
          w * 0.72 +
          "Z",
        base,
      );
      const paint = far
        ? grad(0, -w, 0, w, shade, mid, shade)
        : grad(0, -w, 0, w, mid, light, main, mid, shade);
      if (armored) {
        path(
          "M5 " +
            -w * 0.78 +
            " Q14 " +
            -w * 1.4 +
            " 33 " +
            -v * 0.98 +
            " L37 " +
            v * 0.65 +
            " L12 " +
            w +
            " L5 " +
            w * 0.52 +
            "Z",
          paint,
        );
        path(
          "M8 " +
            -w * 0.64 +
            " L14 " +
            -w * 0.96 +
            " L30 " +
            -v * 0.84 +
            " L16 " +
            -w * 0.57 +
            "Z",
          far ? main : shine,
          null,
        );
        path(
          "M27 " +
            -v * 0.99 +
            " L30 " +
            -v +
            " L33 " +
            v * 0.66 +
            " L30 " +
            v * 0.65 +
            "Z",
          shade,
          null,
        );
      } else {
        path(
          "M3 " +
            -w * 0.84 +
            " Q16 " +
            -w * 1.32 +
            " 29 " +
            -v +
            " L20 " +
            -w * 0.48 +
            " L5 " +
            -w * 0.24 +
            "Z",
          far ? mid : main,
          null,
        );
        path(
          "M24 " +
            -v * 0.9 +
            " L29 " +
            -v +
            " L31 " +
            v * 0.9 +
            " L27 " +
            v +
            "Z",
          far ? shade : mid,
          null,
        );
      }
    });
  }
  function leg(v, far) {
    segment(v.root, v.mid, 12, 7, far, false);
    joint(v.mid, 8, !far);
    segment(v.mid, v.end, 8, 5, far, true);
    place(v.end, v.rotation, () => {
      path("M-7 7 L5 7 L9 1 L21 -2 Q25 -3 22 -7 L-7 -7Z", far ? shade : dark);
      path("M-8 -4 L21 -4 L22 -7 L-8 -7Z", far ? mid : light, null);
      path("M-4 5 L4 6 L14 -2 L5 -1Z", far ? mid : main, null);
    });
  }
  function arm(v, far) {
    segment(v.root, v.mid, 8.5, 5, far, false);
    joint(v.mid, 5.7, false);
    segment(v.mid, v.end, 7.7, 4.7, far, true);
    place(v.end, -0.2 - v.active * 0.43, () => {
      path(
        "M-7 -4 L-7 5 Q-4 11 5 9 L10 5 L10 -3 L4 -8 L-3 -8Z",
        far ? mid : grad(0, -8, 0, 10, shade, mid, main, light),
      );
      path("M-5 4 Q0 9 7 5 L4 2 L-6 0Z", far ? main : shine, null);
      path("M1 -6 L0 0 L9 1 L9 -3 L5 -7Z", shade, null);
    });
  }
  c.save();
  c.lineJoin = "round";
  c.lineCap = "round";
  arm(p.arms[0], true);
  leg(p.legs[0], true);
  const tilt =
    Math.atan2(p.chest[1] - p.hip[1], p.chest[0] - p.hip[0]) - Math.PI / 2;
  place(p.hip, tilt, () => {
    c.scale(1, Math.hypot(p.chest[1] - p.hip[1], p.chest[0] - p.hip[0]) / 48);
    path(
      "M-13 -4 L-12 15 L-18 41 L-12 53 L5 56 L17 50 L19 40 L10 20 L12 0 L1 -9Z",
      grad(-17, 0, 16, 0, ink, metal, dark, shade),
    );
    for (const y of [12, 19, 26])
      path("M-9 " + y + " l18 -2 l2 4 l-18 3Z", shade, ink, 1);
    path(
      "M-16 51 L-8 56 L7 54 L17 50 L20 41 L12 31 L1 28 L-13 37Z",
      grad(-14, 50, 13, 30, shine, main, mid, shade),
    );
    path("M-9 51 L9 47 L17 49 L18 44 L9 41 L-6 46Z", dark, null);
    path("M-13 8 L13 7 L13 1 L-13 2Z", mid);
    path("M3 8 L11 7 L11 2 L3 2Z", light, null);
  });
  leg(p.legs[1], false);
  segment(p.chest, p.head, 7, 6, true, false);
  place(p.head, 0.15 * p.hit - 0.12, () => {
    path(
      "M-13 2 Q-13 15 -1 15 Q11 15 13 5 L12 1 L14 -4 L10 -5 L8 -13 L1 -13 L-10 -6Z",
      grad(-8, 13, 6, -10, shine, light, mid, shade),
    );
    path("M-11 2 Q-2 5 13 4 L12 -3 L4 -6 L-7 -3Z", ink);
    path("M-1 1 L12 2 L10 -1 L3 -2Z", p.hit ? "#ff8051" : white, null);
    oval(-7, -1, 5, 5, shade, ink);
    oval(-7, -1, 2.7, 2.7, light);
    path("M-9 8 Q-4 15 6 11 L2 9Z", shine, null);
  });
  arm(p.arms[1], false);
  place(p.arms[1].root, tilt, () => {
    oval(0, 0, 11, 10, grad(-6, 8, 6, -9, light, main, mid, shade), ink);
    oval(-1, 0, 6.5, 6.5, dark);
    path("M-5 0 L-1 4 L4 0 L-1 -4Z", light, null);
  });
  c.restore();
}
