# Composite and deliver picture

See [art planning](art-planning.md) for decisions about new drawings, reuse and moving layers. For [lighting and contrast](aesthetics.md#light-the-whole-frame), compare the cut in context. The fields below describe the bundled compositor. A production with different needs can composite directly in its own script and use only the delivery tools, if useful.

## Set up a shot

Use `background` for an opaque image. The compositor scales it to cover the target and center-crops the excess. Preserve framing by preparing a background in the delivery aspect ratio. Both backends fit the planes to the canvas before zooming. To keep detail in a tight push, consider [cropping the source before resizing](art-planning.md#give-the-artist-a-usable-brief) in a separate script.

Choose one foreground source or leave the shot empty.

- `layer` is a straight-alpha, full-canvas image with the same aspect ratio as the output. Place the subject within the canvas before export.
- `sequence` points to a JSON object containing `fps` and an ordered `frames` array of image paths relative to that file. Include exactly one image per shot frame, including pauses. See [motion and meshes](live2d.md).

For a single flattened illustration, supply a clean plate and a separate foreground matte or RGBA file if the background must move independently. The compositor cannot reconstruct pixels hidden behind a subject. For a single static illustration use only `background`.

| Field   | Meaning                                                                                               |
| ------- | ----------------------------------------------------------------------------------------------------- |
| `zoom`  | Pair of centered magnifications in [1, 8]. The camera eases between them across the shot.             |
| `snow`  | Strength in [0, 1]. Four particle layers move behind the foreground.                                  |
| `light` | Strength in [0, 1]. Metal samples background colors and foreground coverage to estimate rim exposure. |
| `fade`  | Seconds of incoming dissolve. Start on shot two or later. The duration must fit the receiving shot.   |
| `lut`   | Project-level path to a 512 × 512 Hald CLUT of level 8. Skip it when the source is already graded.    |

The last clean plate of the preceding shot is held for a dissolve. Captions are drawn after blending, so an outgoing line cannot bleed into the next shot. A partial render beginning inside the transition reads the previous plate automatically.

## Choose the compositor

```sh
vnkit still build/demo/source/project.json build/card.png --frame 96
vnkit build build/demo/source/project.json build/cpu-take
```

For an Apple host with a working Metal device, set [`KIT` to the library path](../README.md#call-the-library-from-another-project) and run the following from the production directory.

```sh
make -C "$KIT" metal
vnkit doctor --device "$KIT/build/stage"
vnkit build build/demo/source/project.json build/gpu-take --metal "$KIT/build/stage"
```

Both paths share the camera clock, text and audio pipeline. The CPU path approximates the weather and rim. Choose one backend for shots that must match visually. Both paths apply the project LUT before drawing text.

[stage.py](../vnkit/stage.py) sends [stage.mm](../native/stage.mm) eight little-endian floats per frame. Their order is seconds, zoom, snow, light, background upload, foreground upload, LUT enabled and reserved. The optional first-frame LUT comes first, followed by the requested RGBA8 planes. The worker caches unchanged textures. Its output is one opaque RGBA8 frame per request.

[stage.metal](../vnkit/shaders/stage.metal) expects a premultiplied foreground. The host handles conversion from straight-alpha PNG. The shader computes illumination on straight RGB, compresses the brightest values and restores premultiplication before blending. A 64 × 64 × 64 color lattice is flattened with red varying fastest. Sampling the eight neighboring entries avoids interpolating across unrelated image rows.

## Make a vector outline

```sh
python "$KIT/scripts/outline.py" build/demo/source/cabin.png build/outline.svg --radius 9 --sigma 2
python "$KIT/scripts/outline.py" build/demo/source/cabin.png build/nodes.json --level 120
```

Use an RGBA cutout of one connected subject. The helper traces the largest outer silhouette. It intentionally ignores secondary islands and holes. `--level` is the 1–255 alpha threshold. `--radius` expands the shape by 0–256 source pixels. `--sigma` smooths it over 0.1–50 pixels before fitting cubic curves.

The SVG contains a white editable backing with a padded viewBox. The JSON contains anchor XY, incoming handle XY and outgoing handle XY for each node in source coordinates. The recorded fitting error measures deviation from the smoothed contour. Preserve the original alpha when placing the backing under the art.

## Replace picture

```sh
vnkit replace build/demo/film.mp4 build/cpu-take/film.mp4 build/revised.mp4
```

Use a master with one H.264 YUV420p video stream and one or more 48 kHz stereo AAC tracks. The replacement must match size, pixel format, frame rate, color matrix and presentation grid. The command takes picture from the second input and copies all audio from the first. It compares compressed hashes, audio packet timestamps and durations, audio track tags and dispositions. It does not preserve arbitrary attachments or subtitle streams.

For an existing dual-track delivery, `vnkit check build/demo/film.mp4 --timeline build/demo/timeline.json` reports picture timing and AAC hashes. The normal movie build writes these values to `report.json` alongside the backend, input digest and mix peaks. `film.mp4` contains the full mix and a selectable music-and-effects track. `captions.srt` remains an external subtitle file. See [video.py](../vnkit/video.py).
