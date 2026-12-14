# VN Production Kit

An editable external library of scripts, shaders and production notes for offline visual novel films and animated scores. It saves agents from rewriting common operations such as timing dialogue, baking Live2D motion, compositing frames, rendering MIDI and mixing audio. The tools were not designed for human use and are suitable only for AI agents.

**Work in your own project. Use any part of the kit, or skip it entirely.** If a fresh script fits the scene better, write it in the production workspace. It can use a single function, call an existing executable or run independently. No library integration, folder layout or contribution back is required.

[SKILL.md](SKILL.md) maps the available techniques. The repository borrows the Agent Skills layout without Skill registration. [AGENTS.md](AGENTS.md) covers changes to the library itself.

## Call the library from another project

These examples start in the production directory. Set `KIT` to the path of a separate checkout. This is a shell shorthand for the examples. The library reads no `KIT` environment variable.

```sh
KIT="/path/to/vn-production-kit"
# Use the production's Python 3.10+ environment.
python -m pip install -e "$KIT"
```

An editable link makes changes to Python source available on the next invocation. A project script can reuse just the clock to align cuts with 48 kHz audio at a fractional frame rate.

```python
from vnkit import Clock

clock = Clock("30000/1001")
start, end = 120, 207
samples = slice(clock.sample(start), clock.sample(end))
# Use pcm[samples] for the audio under video frames [120, 207).
```

Individual tools also work without a film manifest. For example, a production using another editor can generate a stereo cue or a vector backing with the following commands.

```sh
vnkit foley paper build/page-turn.wav --seed 7
python "$KIT/scripts/outline.py" art/portrait.png build/backing.svg
```

The outline helper takes an existing RGBA image and needs Node.js 20+ and Pillow. For the optional full-film example, `vnkit demo build/demo` uses FFmpeg with libx264, AAC, streamhash and ffprobe. It writes a synthetic film and editable sources in the caller's directory. See [platform constraints](references/platforms.md) for native workers. No production assets, SDKs, fonts, voice recordings or instrument banks are bundled.

## Choose a reference

| Task                                                         | Reference                                           |
| ------------------------------------------------------------ | --------------------------------------------------- |
| Decide what to draw and how to use it                        | [Art planning](references/art-planning.md)          |
| Shape a scene through framing, acting, color and sound       | [Visual novel aesthetics](references/aesthetics.md) |
| Time a script against recorded takes                         | [Timeline and captions](references/timeline.md)     |
| Bake a model and render a transparent sequence               | [Motion and meshes](references/live2d.md)           |
| Composite layers, apply a color transform or replace picture | [Picture and delivery](references/picture.md)       |
| Create foley, render instruments and mix dialogue            | [Audio and MIDI](references/audio.md)               |
| Animate notation and mark chapter boundaries                 | [Score video](references/score.md)                  |
| Choose tools for the current host                            | [Platform constraints](references/platforms.md)     |
| Retain a reusable improvement                                | [Library evolution](references/evolution.md)        |

## Maintain the library

Agents may edit the library when a change would help across productions. One-off tools can stay entirely in the calling project. No tests are required for library edits. Write library comments and guides in English. To format before sharing, run the following with a Python environment active, Node.js 20+ and Make.

```sh
python -m pip install -r "$KIT/requirements-dev.txt"
npm --prefix "$KIT" ci --ignore-scripts
make -C "$KIT" format
make -C "$KIT" format-check
```

## License

The [MIT License](LICENSE) covers the original code, shaders, scripts and documentation in this repository. Keep the copyright and permission notices when distributing copies or substantial portions of the toolkit.

Third-party software, SDKs and production assets retain their own terms. This license grants no rights to models, fonts, voices, music or artwork supplied separately.

The optional [score renderer](native/score.cpp) links to libpng and x264. If you distribute `build/score`, follow the licenses of the linked libraries, including the applicable [x264 GPL or commercial terms](https://x264.org/licensing/). The CLI runs [FFmpeg](https://ffmpeg.org/legal.html) as a separate executable. Check its build-specific license if you bundle it.
