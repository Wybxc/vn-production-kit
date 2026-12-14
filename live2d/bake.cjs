"use strict";

// From a production directory, set KIT to the external checkout and run
// node "$KIT/live2d/bake.cjs" local/adapter.cjs local/plan.json build/pose
// The trusted adapter exports async (modelKey, planDirectory) => ({model, world, physics}).
// Only model is required. See references/live2d.md for the adapter contract and render workflow.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { motion, poses, fpsNumber, lipTrack } = require("./motion.cjs");

const json = (file) => JSON.parse(fs.readFileSync(file, "utf8"));

// frames counts output frames. offset seeks the source motion in seconds.
// When mouth is present, mouth.start is a global video frame, not a sample index.
function performancePlan(config, folder) {
  const fps = fpsNumber(config.fps);
  const frames = [];
  for (const [index, clip] of config.clips.entries()) {
    if (!Number.isSafeInteger(clip.frames) || clip.frames < 1) throw new Error("Bad clip length");
    const doc = clip.motion ? json(path.resolve(folder, clip.motion)) : null;
    const sample = doc ? motion(doc) : () => ({});
    const offset = clip.offset ?? 0;
    if (!Number.isFinite(offset) || offset < 0) throw new Error("Bad clip offset");
    if (clip.loop && !(doc?.Meta?.Duration > 0)) throw new Error("Loop needs positive duration");
    for (let f = 0; f < clip.frames; f++) {
      const t = offset + f / fps;
      const values = { ...sample(clip.loop ? t % doc.Meta.Duration : t), ...clip.values };
      frames.push({ group: clip.group ?? index, values });
    }
  }
  if (config.mouth) {
    const { file, who, id = "ParamMouthOpenY", start = 0 } = config.mouth;
    const data = json(path.resolve(folder, file));
    if (
      fpsNumber(data.fps) !== fps ||
      !Number.isSafeInteger(start) ||
      start < 0 ||
      start + frames.length > data.frames
    )
      throw new Error("Mouth timeline mismatch");
    const values = lipTrack(data, who);
    frames.forEach((frame, i) => {
      frame.values[id] = values[start + i];
    });
  }
  return frames;
}

// Write topology only once. first is a vertex offset, never a float or byte offset.
function geometry(model, rate, frames) {
  const d = model.drawables;
  let vertices = 0;
  const meshes = [];
  for (let i = 0; i < d.count; i++) {
    const uv = Array.from(d.vertexUvs[i]);
    const ix = Array.from(d.indices[i]);
    if (
      uv.length !== d.vertexPositions[i].length ||
      uv.length % 2 ||
      ix.length % 3 ||
      ix.some((n) => n < 0 || n >= uv.length / 2)
    )
      throw new Error("Invalid mesh at " + i);
    meshes.push({
      id: d.ids[i],
      first: vertices,
      tex: d.textureIndices[i],
      flags: d.constantFlags[i],
      masks: Array.from(d.masks[i] ?? []),
      uv,
      ix,
    });
    vertices += uv.length / 2;
  }
  if (!meshes.length || !vertices) throw new Error("Model has no geometry");
  const stride = 2 * vertices + 6 * d.count;
  return { schema: 1, fps: String(rate), frames, vertices, stride, meshes };
}

// Each frame stores XY pairs, drawable opacity, render order and RGBA multipliers.
// To seek to frame i, read stride * 4 bytes starting at i * stride * 4.
function bake({ model, physics, world }, frames, rate, output) {
  if (os.endianness() !== "LE") throw new Error("Little endian host required");
  if (fs.existsSync(output)) throw new Error("Output already exists");
  const fps = fpsNumber(rate);
  const layout = geometry(model, rate, frames.length);
  const d = model.drawables;
  const data = new Float32Array(layout.stride);
  const bytes = Buffer.from(data.buffer);
  fs.mkdirSync(path.dirname(output), { recursive: true });
  const stage = fs.mkdtempSync(path.join(path.dirname(output), ".bake-"));
  try {
    fs.writeFileSync(path.join(stage, "mesh.json"), JSON.stringify(layout) + "\n");
    const fd = fs.openSync(path.join(stage, "geometry.f32"), "wx");
    try {
      for (const pose of poses(model.parameters, frames, rate)) {
        model.parameters.values.set(pose.values);
        // The solver is stateful. Advance exactly one video tick before updating meshes.
        if (physics) {
          if (pose.reset) physics.stabilization(world);
          physics.evaluate(world, 1 / fps);
        }
        model.update();
        let next = 0;
        for (let i = 0; i < d.count; i++) {
          const xy = d.vertexPositions[i];
          if (xy.length !== layout.meshes[i].uv.length) throw new Error("Topology changed");
          data.set(xy, next);
          next += xy.length;
        }
        data.set(d.opacities, next);
        next += d.count;
        const order = model.renderOrders ?? d.renderOrders;
        if (!order || order.length < d.count) throw new Error("No render order");
        data.set(order.subarray(0, d.count), next);
        next += d.count;
        if (d.multiplyColors) data.set(d.multiplyColors, next);
        else data.fill(1, next);
        if (!data.every(Number.isFinite))
          throw new Error("Non-finite geometry at frame " + pose.index);
        for (let written = 0; written < bytes.length; ) {
          const n = fs.writeSync(fd, bytes, written, bytes.length - written);
          if (!n) throw new Error("Short geometry write");
          written += n;
        }
      }
    } finally {
      fs.closeSync(fd);
    }
    if (fs.existsSync(output)) throw new Error("Output already exists");
    fs.renameSync(stage, output);
  } finally {
    fs.rmSync(stage, { recursive: true, force: true });
  }
  return layout;
}

async function run(args) {
  if (args.length !== 3)
    throw new Error("Usage: node <path-to-bake.cjs> adapter.cjs clips.json output");
  // The adapter is executable code, supplied explicitly by the operator.
  const [adapter, input, output] = args.map((x) => path.resolve(x));
  const config = json(input);
  const folder = path.dirname(input);
  const frames = performancePlan(config, folder);
  const instance = await require(adapter)(config.model, folder);
  try {
    const layout = bake(instance, frames, config.fps, output);
    console.log(
      layout.frames +
        " frames, " +
        layout.vertices +
        " vertices, " +
        layout.meshes.length +
        " meshes",
    );
  } finally {
    await instance.dispose?.();
  }
}

if (require.main === module)
  run(process.argv.slice(2)).catch((err) => {
    console.error(err.message);
    process.exitCode = 1;
  });
module.exports = { bake, geometry, performancePlan };
