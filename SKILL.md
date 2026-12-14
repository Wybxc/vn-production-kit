# VN Production Kit

Use this file as the production playbook for a writable Git checkout. The directory layout borrows the Skill convention. The repository has no skill registration or installer. Choose the smallest workflow that delivers the requested artifact. Keep project assets and outputs separate from the reusable code.

## Adapt the repository during production

**Agents may edit this repository’s code directly. No tests are required.** When a task exposes a reusable limitation, improve the implementation in this checkout. This includes Python modules, Node scripts, shaders, native workers, build recipes and this playbook. Do not require a test suite, regression fixtures, a test run or CI for these changes. Formatting and ordinary production work are sufficient. Use delivery inspection tools when relevant to the requested output.

- Read the relevant source and existing local changes before editing. Apply a general fix in the tool that owns the behavior. Keep artistic choices, take numbers and machine paths in the user's project.
- Follow [Evolve the project](references/evolution.md) when changing code or carrying a lesson between sessions. Update affected usage comments and references in English. Run `make format` before sharing changes. Rebuild only a changed native worker that the task uses.
- Keep the improvement in the writable checkout so the next session can use it. Preserve other people's edits. Keep local notes free of private material. Publishing changes or altering other installations requires its own authorization.

## Choose a supported route

Read [Platform constraints](references/platforms.md) when selecting a backend. Run `vnkit doctor` from the checkout if the environment is unclear. Link the Python CLI to this checkout in a Python 3.10+ environment with `python -m pip install -e .` when needed.

- Use the CPU compositor with FFmpeg, libx264, AAC and ffprobe for a standard movie. Existing PNG sequences work without Metal.
- Use the Apple GPU workers only on a compatible macOS host with Metal device access. The EXS sampler needs macOS audio units and a local instrument. A Mac in a sandbox can still lack either capability.
- Use Node.js 20+ and a locally supplied Cubism adapter to bake a real model. On a machine without a suitable GPU, move the bake to a supported host or accept a pre-rendered sequence.
- Use the score worker where C++17, pkg-config, libpng and x264 development files are available. The score worker does not use Metal.

## Select a workflow

| Request                                                   | Read                                                     | Key decision                                                            |
| --------------------------------------------------------- | -------------------------------------------------------- | ----------------------------------------------------------------------- |
| Turn a script, stills and recordings into a film          | [Timeline and captions](references/timeline.md)          | Identify the script's card boundaries and lock recording lengths.       |
| Prepare a Live2D performance                              | [Motion and meshes](references/live2d.md)                | Include the shot's leading pause in the animation length.               |
| Composite a layered scene, grade it or trace a silhouette | [Picture and delivery](references/picture.md)            | Choose a compatible backend and the intended alpha convention.          |
| Generate sound, mix voices or render MIDI                 | [Audio and MIDI](references/audio.md)                    | Identify available instruments, the sample rate and the selected track. |
| Animate a chaptered score                                 | [Score video](references/score.md)                       | Align the page intervals with the continuous soundtrack.                |
| Replace picture under an approved mix                     | [Replace picture](references/picture.md#replace-picture) | Preserve compressed audio packets and their presentation times.         |

## Build a film

1. Use an existing project when available. For a new one, `vnkit demo build/demo` creates editable example inputs in `build/demo/source/`. Its radio tone is synthetic. Use the user's recordings for actual dialogue.
2. Run `vnkit plan project.json build/edit` before baking motion. Video intervals use `[start, end)` in frames. Audio intervals use `[start, stop)` in 48 kHz sample frames. Recalculate dependent mouth curves and sequence lengths after a recording moves a cut.
3. Use `vnkit still project.json build/frame.png --frame 90` for a requested preview, substituting an in-range frame. Use `vnkit build project.json build/film` to render a movie. Each output path must be new.
4. Return the requested artifacts. Identify the backend, relevant code changes and any constraints affecting the result. If a dependency is missing, finish independent work and identify the affected step.
