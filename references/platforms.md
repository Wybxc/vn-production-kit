# Select a backend for the current host

Use the actual execution host. A desktop, a sandbox on that desktop and a remote shell may expose different tools and devices. Run `vnkit doctor` from the repository root after linking the Python package. The command inspects the current PATH and `build/`. It does not download libraries, load projects or contact a service.

The original production host used Apple Silicon and macOS. This checkout separates the Python and Node workflows from the Apple workers. Linux and Windows are portability targets for the applicable components. They have not been qualified as complete production hosts here.

| Work                                  | Requirements                                                                          | Alternative when unavailable                                                                   |
| ------------------------------------- | ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| Plan, captions, voice analysis, foley | Python 3.10+, dependencies in `pyproject.toml`, libsndfile support through SoundFile  | Prepare 48 kHz files on a host with the required codecs.                                       |
| CPU stills                            | Python, Pillow and a font containing the requested characters                         | Supply a project-local font. The built-in demo font is for ASCII.                              |
| Movie encoding, inspection and remux  | CPU path or Metal stage plus FFmpeg, libx264, AAC, streamhash and ffprobe             | Prepare the timeline, WAV cues or stills until a compatible encoder is available.              |
| Motion bake                           | Little-endian Node.js 20+, a trusted local adapter, matching Cubism runtime and model | Use an existing bake or transparent PNG sequence.                                              |
| Vector backing                        | Node.js 20+ and Pillow                                                                | Supply a prepared foreground alpha.                                                            |
| Metal mesh and stage                  | macOS, Apple developer tools, Metal device access, shared RGBA8 textures              | Use pre-rendered PNGs on the CPU path. The CPU compositor cannot rasterize a Cubism mesh.      |
| EXS instrument                        | macOS, AVFoundation, a usable Audio Unit sampler, an installed patch and its samples  | Render the MIDI part through an appropriate SoundFont or use supplied WAVs. Timbre can differ. |
| SoundFont stems                       | FluidSynth on PATH or `--synth`, plus a local SF2/SF3                                 | Export event lists or supply mixed audio.                                                      |
| Score video                           | C++17, Make, pkg-config, libpng and x264 development files, plus FFmpeg               | Use existing page exports and move the score render to a suitable host.                        |

## Interpret the report

- `cpu_movie` covers encoder and inspection commands. A missing optional binary does not block an unrelated workflow.
- `apple_build_tools` indicates whether the macOS compiler can be found. `workers` only reports executable files in the local build directory. Rebuild after switching CPU architecture, SDK or checkout.
- With a trusted worker, `vnkit doctor --device build/stage` asks Metal for the current device name. A named device alone cannot guarantee support for shared textures. Apple Silicon is the reference target. Avoid assuming compatibility with discrete Intel Mac GPUs, virtual machines and headless sessions.
- `score_build` reports compiler and package discovery. An FFmpeg binary that can encode H.264 does not necessarily provide the headers for `native/score.cpp`.
- `fluidsynth_on_path` says nothing about local sample banks. `node_20_plus` says nothing about a local Cubism license or model adapter.

## Build only what the task uses

```sh
make metal
make sampler
make score
```

The first two commands use `xcrun clang++` and Apple frameworks. Use a compatible Apple developer toolchain. The third uses `CXX` and `pkg-config --cflags --libs libpng x264`. Node motion and outline scripts use built-in modules. npm dependencies are formatting tools only.

Examples use a POSIX shell. In PowerShell use `py -m venv .venv` and `.venv\Scripts\python.exe -m pip install -e .`. Invoke `.venv\Scripts\python.exe -m vnkit` directly if the environment is inactive. The Makefile expects a POSIX build environment. A Linux shell on a different OS does not provide access to macOS frameworks.

When an Apple worker reports no device or unavailable audio units, identify the current execution environment before changing assets. Keep a requested native look or sound explicit. Report an approximation if the user accepts a fallback.
