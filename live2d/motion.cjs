"use strict";

// motion3 parameter curves. Compile once, then binary-search the active segment.
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function cubic(a, b, c, d, u) {
  const v = 1 - u;
  return v * v * v * a + 3 * v * v * u * b + 3 * v * u * u * c + u * u * u * d;
}

// Example: curve([0, 0, 0, 1, 1])(0.5) returns 0.5. Time uses seconds.
// The first pair is the initial key. Segment tags 0..3 select linear, cubic,
// stepped and inverse-stepped interpolation, respectively.
function curve(numbers) {
  if (!Array.isArray(numbers) || numbers.length < 2 || !numbers.every(Number.isFinite))
    throw new TypeError("Expected finite motion3 Segments");
  let [x, y] = numbers;
  const pieces = [];
  for (let i = 2; i < numbers.length; ) {
    const kind = numbers[i++];
    const next = i + (kind === 1 ? 6 : 2);
    const end = numbers[next - 2],
      value = numbers[next - 1];
    if (![0, 1, 2, 3].includes(kind) || next > numbers.length || end <= x)
      throw new Error("Truncated motion or non-increasing key time");
    const [x1, y1, x2, y2] = numbers.slice(i, i + 4);
    if (kind === 1 && (x1 < x || x1 > end || x2 < x || x2 > end))
      throw new Error("Bezier time controls outside segment");
    pieces.push({ x, y, kind, x1, y1, x2, y2, end, value });
    i = next;
    x = end;
    y = value;
  }
  return (t) => {
    if (!Number.isFinite(t)) throw new TypeError("Invalid motion time");
    if (t <= numbers[0]) return numbers[1];
    let a = 0,
      b = pieces.length;
    while (a < b) {
      const mid = (a + b) >>> 1;
      if (pieces[mid].end < t) a = mid + 1;
      else b = mid;
    }
    if (a === pieces.length) return y;
    const p = pieces[a];
    if (t === p.end) return p.value;
    if (p.kind === 2) return p.y;
    if (p.kind === 3) return p.value;
    if (p.kind === 0) return p.y + ((p.value - p.y) * (t - p.x)) / (p.end - p.x);
    // Unrestricted handles require solving BezierX(u) = t first.
    let low = 0,
      high = 1;
    for (let j = 0; j < 28; j++) {
      const u = (low + high) * 0.5;
      if (cubic(p.x, p.x1, p.x2, p.end, u) < t) low = u;
      else high = u;
    }
    return cubic(p.y, p.y1, p.y2, p.value, (low + high) * 0.5);
  };
}

// Call motion(JSON.parse(text)) once per motion3 file. The returned sampler
// reads Parameter curves only. Apply expressions or override values afterwards.
function motion(doc) {
  if (!Array.isArray(doc.Curves)) throw new Error("Missing motion3 Curves");
  const curves = doc.Curves.filter((c) => c.Target === "Parameter").map((c) => [
    c.Id,
    curve(c.Segments),
  ]);
  if (!curves.length) throw new Error("No Parameter curves");
  return (t) => Object.fromEntries(curves.map(([key, evaluate]) => [key, evaluate(t)]));
}

function fpsNumber(rate) {
  const parts = String(rate).split("/");
  const fps = Number(parts[0]) / (parts.length === 2 ? Number(parts[1]) : 1);
  if (parts.length > 2 || !(fps >= 1 && fps <= 240)) throw new RangeError("Expected 1..240 fps");
  return fps;
}

// Pass the exact speaker string from mouth.json. Gaps and silent cards remain zero.
function lipTrack(data, who) {
  const out = new Float32Array(data.frames);
  for (const s of data.spans)
    if (s.who === who) {
      if (
        !Number.isSafeInteger(s.start) ||
        s.start < 0 ||
        s.start + s.values.length > out.length ||
        !s.values.every((x) => Number.isFinite(x) && x >= 0 && x <= 1)
      )
        throw new RangeError("Invalid mouth span");
      out.set(s.values, s.start);
    }
  return out;
}

// Widths are standard deviations at 30 fps. Add model-specific ID patterns here
// when a hand switch or sleeve needs a different transition time.
function sigma(id) {
  if (/^hand_|_layer/i.test(id)) return 1.06;
  if (/^paramarm|^paramshoulder/i.test(id)) return 2.6;
  if (/^paramangle|^parambody/i.test(id)) return 2.3;
  if (/eyeball/i.test(id)) return 1.1;
  if (/ey(e[LR]Open|elid)/i.test(id)) return 0.56;
  if (/mouthopen/i.test(id)) return 0.6;
  return 1.04;
}
function kernel(s) {
  const n = Math.ceil(s * 3.3);
  const w = Array.from({ length: 2 * n + 1 }, (_, i) => Math.exp(-0.5 * ((i - n) / s) ** 2));
  const norm = w.reduce((a, b) => a + b, 0);
  return w.map((x) => x / norm);
}

// Smooth the intended pose, never the displaced vertices after physics.
// Each input is {group, values}. Adjacent equal groups share a smoothing window.
// Start a new group at a hard cut. The reset flag tells physics to stabilize there.
function* poses(parameters, frames, rate) {
  const fps = fpsNumber(rate);
  const { ids, defaultValues, minimumValues, maximumValues } = parameters;
  if (!frames.length || !ids.length) throw new Error("Empty pose stream");
  const index = new Map(ids.map((id, j) => [id, j]));
  const bands = new Map();
  const hands = [];
  ids.forEach((id, j) => {
    const width = (sigma(id) * fps) / 30;
    if (!bands.has(width)) bands.set(width, { weights: kernel(width), indices: [] });
    bands.get(width).indices.push(j);
    if (/^hand_[lr]_/i.test(id)) hands.push(j);
  });
  const raw = frames.map((frame) => {
    const values = new Float32Array(defaultValues);
    for (const [id, value] of Object.entries(frame.values)) {
      if (!index.has(id)) throw new Error("Unknown parameter: " + id);
      if (!Number.isFinite(value)) throw new Error("Invalid value: " + id);
      const j = index.get(id);
      values[j] = clamp(value, minimumValues[j], maximumValues[j]);
    }
    return values;
  });
  let left = 0;
  while (left < raw.length) {
    let right = left;
    while (right + 1 < raw.length && frames[right + 1].group === frames[left].group) right++;
    for (let f = left; f <= right; f++) {
      const out = new Float32Array(ids.length);
      for (const { weights, indices } of bands.values()) {
        const half = (weights.length - 1) / 2;
        for (let k = 0; k < weights.length; k++) {
          const pose = raw[clamp(f + k - half, left, right)];
          for (const j of indices) out[j] += pose[j] * weights[k];
        }
      }
      for (const j of hands)
        if (out[j] < 0 && out[j] > -1) {
          const u = out[j] + 1;
          out[j] = (u * u) / (u * u + (1 - u) * (1 - u)) - 1;
        }
      for (let j = 0; j < out.length; j++)
        out[j] = clamp(out[j], minimumValues[j], maximumValues[j]);
      yield { index: f, reset: f === left, values: out };
    }
    left = right + 1;
  }
}

module.exports = { curve, motion, poses, fpsNumber, lipTrack };
