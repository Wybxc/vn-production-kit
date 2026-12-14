"use strict";
const fs = require("node:fs");
// Offset the largest connected silhouette and fit tangent-continuous cubic segments.
// Alpha stays untouched. Contour coordinates are in source pixels, even outside its bounds.
const V = (x, y) => ({ x, y }),
  sub = (a, b) => V(a.x - b.x, a.y - b.y),
  add = (a, b) => V(a.x + b.x, a.y + b.y),
  scale = (a, r) => V(a.x * r, a.y * r);
const dot = (a, b) => a.x * b.x + a.y * b.y,
  sq = (a) => dot(a, a),
  norm = (a) => Math.hypot(a.x, a.y),
  unit = (a) => scale(a, 1 / (norm(a) || 1));
const mean = (a, b, u) => V(a.x + u * (b.x - a.x), a.y + u * (b.y - a.y));
// Pass one byte of alpha per pixel, row major, without a PNG header.
// Pad on all sides so a subject touching an image edge can expand past the canvas.
function contour(src, sw, sh, expand, level) {
  if (
    !Number.isInteger(sw) ||
    !Number.isInteger(sh) ||
    sw < 1 ||
    sh < 1 ||
    sw * sh !== src.length ||
    !(expand >= 0 && expand <= 256) ||
    !(level >= 1 && level <= 255)
  )
    throw new RangeError("Bad alpha size, radius or threshold");
  const radius = Math.ceil(expand),
    pad = radius + 2,
    W = sw + pad * 2,
    H = sh + pad * 2;
  if (W * H > 50000000) throw new Error("Alpha mask is too large");
  const lim = expand * expand,
    dist = new Int32Array(W * H),
    mask = new Uint8Array(W * H),
    big = 1e8;
  dist.fill(big);
  for (let y = 0; y < sh; y++) {
    const base = (y + pad) * W;
    for (const direction of [1, -1]) {
      let d = radius + 1;
      for (let i = 0; i < W; i++) {
        const x = direction > 0 ? i : W - 1 - i,
          j = x - pad;
        d = j >= 0 && j < sw && src[y * sw + j] >= level ? 0 : d + 1;
        if (d <= radius) dist[base + x] = Math.min(dist[base + x], d * d);
      }
    }
  }
  // Squared Euclidean distance can be solved via the lower envelope of parabolas.
  const z = new Float64Array(H + 2),
    v = new Int32Array(H + 2);
  for (let x = 0; x < W; x++) {
    let k = 0;
    v[0] = 0;
    z[0] = -Infinity;
    z[1] = Infinity;
    for (let q = 1; q < H; q++) {
      const f = dist[q * W + x];
      if (f > lim) continue;
      let s = 0;
      for (;;) {
        const j = v[k];
        s = (f + q * q - (dist[j * W + x] + j * j)) / (2 * (q - j));
        if (s > z[k]) break;
        k--;
      }
      k++;
      v[k] = q;
      z[k] = s;
      z[k + 1] = Infinity;
    }
    if (!k) continue;
    k = 0;
    for (let q = 0; q < H; q++) {
      while (z[k + 1] < q) k++;
      const j = v[k];
      if ((q - j) * (q - j) + dist[j * W + x] <= lim) mask[q * W + x] = 1;
    }
  }
  let edges = new Map();
  function edge(a, b) {
    if (!edges.has(a)) edges.set(a, []);
    edges.get(a).push(b);
  }
  for (let i = W + 1; i < W * (H - 1); i++)
    if (mask[i]) {
      if (!mask[i - W]) edge(i, i + 1);
      if (!mask[i + 1]) edge(i + 1, i + 1 + W);
      if (!mask[i + W]) edge(i + W + 1, i + W);
      if (!mask[i - 1]) edge(i + W, i);
    }
  let loops = [];
  while (edges.size) {
    let first = edges.keys().next().value,
      k = first,
      p = [],
      a = 0;
    for (;;) {
      let neighbors = edges.get(k);
      if (!neighbors) break;
      const n = neighbors.pop();
      const x = k % W,
        y = (k / W) | 0;
      p.push(V(x - pad, y - pad));
      a += x * (((n / W) | 0) - y);
      if (!neighbors.length) edges.delete(k);
      k = n;
      if (n === first) {
        loops.push({ p, a });
        break;
      }
    }
  }
  loops.sort((a, b) => Math.abs(b.a) - Math.abs(a.a));
  if (!loops.length || loops[0].a <= 0) throw new Error("Empty foreground");
  return loops;
}
function equalSteps(p, step) {
  const l = [0];
  for (let i = 0; i < p.length; i++) l.push(l[i] + norm(sub(p[(i + 1) % p.length], p[i])));
  const length = l.at(-1),
    n = Math.max(12, Math.ceil(length / step)),
    r = [];
  let i = 0;
  for (let j = 0; j < n; j++) {
    const t = (length * j) / n;
    while (l[i + 1] <= t) i++;
    r.push(mean(p[i], p[(i + 1) % p.length], (t - l[i]) / (l[i + 1] - l[i])));
  }
  return r;
}
function fair(p, sig) {
  const n = p.length,
    L = Math.ceil(sig * 4),
    g = Array.from({ length: L * 2 + 1 }, (_, j) => Math.exp(-0.5 * ((j - L) / sig) ** 2)),
    d = g.reduce((a, b) => a + b, 0);
  return p.map((a, i) => {
    let x = 0,
      y = 0;
    for (let j = -L; j <= L; j++) {
      const q = p[(((i + j) % n) + n) % n],
        w = g[j + L];
      x += w * q.x;
      y += w * q.y;
    }
    return V(x / d, y / d);
  });
}
// eps is the target fitting error in input pixels, measured against the smoothed path.
// Each node stores anchor x/y, incoming control x/y, then outgoing control x/y.
function fit(data, eps) {
  if (data.length < 6) throw new Error("Contour too short");
  let idx = data.reduce((i, b, j) => (data[i].y < b.y ? i : j), 0);
  const p = data.slice(idx).concat(data.slice(0, idx));
  const n = p.length,
    points = [],
    ctr = [];
  const tang = p.map((a, i) => unit(sub(p[(i + 3) % n], p[(i + n - 3) % n])));
  p.push(p[0]);
  tang.push(tang[0]);
  const l = [0];
  for (let i = 0; i < n; i++) l.push(l[i] + norm(sub(p[i + 1], p[i])));
  function segment(i, j) {
    if (j - i > 230) {
      let m = Math.round(i + 0.5 * (j - i));
      segment(i, m);
      segment(m, j);
      return;
    }
    const A = p[i],
      D = p[j],
      chord = norm(sub(A, D)),
      t0 = tang[i],
      t1 = scale(tang[j], -1);
    const u = Array.from({ length: j - i + 1 }, (_, r) => (l[i + r] - l[i]) / (l[j] - l[i]));
    let B, C, where, worst;
    for (let iter = 0; iter < 6; iter++) {
      let aa = 0,
        ab = 0,
        bb = 0,
        a = 0,
        b = 0;
      for (let k = i + 1; k < j; k++) {
        let v = u[k - i],
          f = 1 - v,
          c1 = 3 * f * f * v,
          c2 = 3 * f * v * v;
        const r = sub(p[k], mean(A, D, c2 + v * v * v));
        aa += c1 * c1;
        ab += c1 * c2 * dot(t0, t1);
        bb += c2 * c2;
        a += c1 * dot(t0, r);
        b += c2 * dot(t1, r);
      }
      let den = aa * bb - ab * ab;
      let f1 = den ? (a * bb - ab * b) / den : 0,
        f2 = den ? (b * aa - ab * a) / den : 0;
      if (!(f1 > chord * 0.08 && f1 < chord * 0.95 && f2 > chord * 0.08 && f2 < chord * 0.95))
        f1 = f2 = chord / 3;
      B = add(A, scale(t0, f1));
      C = add(D, scale(t1, f2));
      worst = 0;
      for (let k = i + 1; k < j; k++) {
        let v = u[k - i],
          s = 1 - v;
        let h = mean(A, B, v),
          t = mean(B, C, v),
          w = mean(C, D, v),
          q = mean(h, t, v),
          r = mean(t, w, v);
        const dx = sub(mean(q, r, v), p[k]),
          err = sq(dx);
        if (err > worst) {
          worst = err;
          where = k;
        }
        const dp = scale(sub(r, q), 3);
        const step = dot(dx, dp) / Math.max(0.000001, sq(dp));
        u[k - i] = Math.max(0, Math.min(1, v - step));
      }
      if (worst < eps * eps || j - i <= 2 || worst > eps * eps * 120) break;
    }
    if (worst < eps * eps || j - i <= 2) {
      points.push({ p: A, out: B, err: Math.sqrt(worst) });
      ctr.push(C);
    } else {
      const m = Math.min(
        Math.floor(i + (j - i) * 0.73),
        Math.max(Math.ceil(i + (j - i) * 0.27), where),
      );
      segment(i, m);
      segment(m, j);
    }
  }
  segment(0, n);
  let worst = 0;
  let parts = points.map(({ p, out, err }, i) => {
    const before = ctr[(i + ctr.length - 1) % ctr.length];
    worst = Math.max(worst, err);
    return [p.x, p.y, before.x, before.y, out.x, out.y].map((v) => Math.round(v * 1000) / 1000);
  });
  return { parts, worst };
}

// For a PNG input use scripts/outline.py. In Node, call outline(alpha, w, h, 9, 2, 120).
// Raise level to ignore faint transparent fringes. Reduce sigma to retain sharp corners.
function outline(alpha, width, height, radius = 9, sigma = 2, level = 120) {
  if (!(sigma >= 0.1 && sigma <= 50)) throw new Error("Sigma must be in [0.1,50]");
  const loops = contour(alpha, width, height, radius, level);
  const p = loops[0].p;
  if (p.length < 12) throw new Error("Silhouette too small to fit");
  const smooth = fair(
    equalSteps(fair(p, Math.min(2.45, sigma)), 1.0),
    Math.min(sigma, p.length / 16),
  );
  const { parts, worst } = fit(equalSteps(smooth, 1.7), 0.34);
  if (parts.length < 3 || !parts.flat().every(Number.isFinite)) throw new Error("Degenerate fit");
  return { width, height, radius, nodes: parts, contours: loops.length, worst };
}

function svg({ nodes, width, height, radius }) {
  const path = ["M", nodes[0][0], nodes[0][1]];
  for (let i = 0; i < nodes.length; i++) {
    const [, , , , x, y] = nodes[i];
    const [u, v, a, b] = nodes[(i + 1) % nodes.length];
    path.push("C", x, y, a, b, u, v);
  }
  path.push("Z");
  const pad = Math.ceil(radius) + 2;
  const box = [-pad, -pad, width + 2 * pad, height + 2 * pad].join(" ");
  return (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="' +
    box +
    '">\n  <path fill="white" d="' +
    path.join(" ") +
    '"/>\n</svg>\n'
  );
}
module.exports = { outline, svg };
if (require.main === module) {
  const [width, height, radius, sigma, level] = process.argv.slice(2, 7).map(Number);
  const result = outline(fs.readFileSync(0), width, height, radius, sigma, level);
  process.stdout.write(
    process.argv[7] === "json" ? JSON.stringify(result, null, 2) + "\n" : svg(result),
  );
}
