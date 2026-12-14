# Bake a Live2D performance

The included baker exports geometry for reuse in any compatible renderer. An existing runtime can instead drive the model directly, including gestures or expressions beyond the bundled baker. See [direct the listening face](aesthetics.md#direct-the-listening-face) for performance choices.

For this baker use Node.js 20+ on a little-endian host. Provide a compatible runtime and model through a local CommonJS adapter. The adapter runs as code and must come from a trusted source. Keep the adapter, licensed runtime, motion files, textures, generated mesh and PNGs outside the tracked source.

## Prepare the shot

Take the shot length from the production timeline. With the bundled compiler, run `vnkit plan` with a background or still and read the shot's `start` and `end` frames. In the following example the shot starts at frame 120 and lasts 90 frames, including pauses. Save the following as `local/clips.json`, replacing names and paths with local inputs.

```json
{
  "model": "actor-a",
  "fps": 30,
  "clips": [
    { "frames": 42, "group": "front", "motion": "idle.motion3.json", "loop": true },
    {
      "frames": 48,
      "group": "front",
      "motion": "reply.motion3.json",
      "values": { "ParamAngleX": -5 }
    }
  ],
  "mouth": { "file": "mouth.json", "who": "Radio", "start": 120, "id": "ParamMouthOpenY" }
}
```

- `frames` counts output frames. `offset` seeks the input motion in seconds. Enable `loop` only when the motion has a positive `Meta.Duration`.
- Neighboring clips with the same `group` share smoothing and physics state. Give a hard cut a new group. Omitting group makes each clip independent. Keep direction and camera discontinuities separate.
- Parameter curves are sampled first. `values` overrides specific IDs. The optional mouth track overrides its target last. Unknown parameter IDs fail the bake. Adapt the local mapping to the actual model.
- `mouth.start` is an absolute video frame. The speaker string and frame rate must match `mouth.json`. The file must cover the entire shot. Omit the block for a silent performance.

## Supply an adapter

Export an async function taking the model key and clip directory. It returns the initialized instance. The following illustrates the interface to a local loader that you supply.

```js
// local/adapter.cjs
const { openActor } = require("./my-runtime.cjs");

module.exports = async (modelKey, clipDirectory) => {
  const actor = await openActor(modelKey, clipDirectory);
  return {
    model: actor.model,
    world: actor.world,
    physics: actor.physics,
    dispose: () => actor.close(),
  };
};
```

The model exposes `update()`, `parameters` and `drawables`. Use typed arrays for values and render orders. The parameter object supplies `ids`, `defaultValues`, `minimumValues`, `maximumValues` and writable `values`. Drawables provide `count`, `ids`, `vertexPositions`, `vertexUvs`, `indices`, `textureIndices`, `constantFlags`, `masks` and `opacities`. Optional `multiplyColors` defaults to white. Expose `renderOrders` on the model or its drawables. Use a fixed topology.

Omit `world` and `physics` when the model has no physics solver. Otherwise provide `physics.stabilization(world)` and `physics.evaluate(world, seconds)`. The baker stabilizes at group boundaries, advances one fixed tick, then calls `model.update()`. The code samples motion3 parameter curves. Add project-specific expression mixing in the adapter if needed.

## Bake and render

Run from the production directory with [`KIT` pointing to the external checkout](../README.md#call-the-library-from-another-project). The adapter and clip paths below are local to the production.

```sh
node "$KIT/live2d/bake.cjs" local/adapter.cjs local/clips.json local/pose
make -C "$KIT" metal
vnkit mesh local/pose local/actor local/texture_00.png local/texture_01.png --size 1280 720
```

The first command is independent of Metal. The remaining commands need a compatible Apple GPU. Supply the actual texture count in numeric slot order. UV.y flips once in the shader. Use straight-alpha texture files. The uploader premultiplies them before filtering.

For an explicit camera, add `--view CX CY HEIGHT` in model coordinates, with Y pointing up. The default fits the entire first frame once. Re-centering each pose would introduce unintended camera motion. The rasterizer supports normal, additive and multiplicative blending, multiply colors and up to 64 distinct clipping groups. Its two-pass mask atlas is 2048 × 2048. Model-specific wardrobe geometry, screen-color effects and a complete expression controller are outside this renderer.

To use the PNGs with the bundled film renderer and a project rooted at `local/`, set the shot's `sequence` to `actor/index.json` and remove its static `layer` field. The sequence contains straight-alpha PNGs and can be composited on CPU. For another host, transfer the full sequence directory and its manifest or move `mesh.json` and `geometry.f32` together with separately available textures to a compatible renderer.

## Binary layout

The baker writes static topology to `mesh.json`. Each mesh's `first` is a vertex index. Triangle indices are local to that mesh. `geometry.f32` stores little-endian float32 frames with no file header. For V vertices and D drawables each frame contains `2V + 6D` floats in the following order.

| Section        | Float count | Order                      |
| -------------- | ----------: | -------------------------- |
| Position       |          2V | All XY pairs in mesh order |
| Opacity        |           D | One per drawable           |
| Render order   |           D | One per drawable           |
| Multiply color |          4D | RGBA per drawable          |

Seek to byte `4 × stride × frame`. See [motion.cjs](../live2d/motion.cjs), [bake.cjs](../live2d/bake.cjs), [mesh.py](../vnkit/mesh.py) and [mesh.metal](../vnkit/shaders/mesh.metal).
