# VN Production Kit

Build offline visual novel films and animated scores from a writable Git checkout. The toolkit covers timed dialogue, Live2D motion baking, compositing, procedural sound, MIDI rendering and picture revisions that preserve an approved mix.

Open the repository as a project. [AGENTS.md](AGENTS.md) gives agents the working conventions. [SKILL.md](SKILL.md) is the production playbook. The layout borrows the Skill convention, with no Skill installation, registration or background updater.

## Start with a short film

Use Python 3.10+ and FFmpeg with libx264, AAC, the streamhash muxer and ffprobe. The following commands link the Python CLI to the source in this checkout.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
vnkit doctor
vnkit demo build/demo
```

Open `build/demo/film.mp4`. The example generates its own art, MIDI, audio and dialogue cards locally. Edit `build/demo/source/project.json` and run `vnkit build build/demo/source/project.json build/take2`. Every render uses a new destination. No game assets, SDK, fonts, recordings, source film or instrument banks are bundled.

## Choose a workflow

| Task                                                         | Entry point                                     |
| ------------------------------------------------------------ | ----------------------------------------------- |
| Time a script against recorded takes                         | [Timeline and captions](references/timeline.md) |
| Bake a model and render a transparent sequence               | [Motion and meshes](references/live2d.md)       |
| Composite layers, apply a color transform or replace picture | [Picture and delivery](references/picture.md)   |
| Create foley, render instruments and mix dialogue            | [Audio and MIDI](references/audio.md)           |
| Animate notation and mark chapter boundaries                 | [Score video](references/score.md)              |
| Choose tools for the current host                            | [Platform constraints](references/platforms.md) |
| Improve the implementation between productions               | [Project evolution](references/evolution.md)    |

## Maintain the source

Agents may change the code while using it. The editable Python installation picks up source edits on the next invocation. Rebuild native workers after changing their host code. Source comments and operating notes are in English. No test suite is required.

Use Node.js 20+ and Make for the formatting commands. Run them in the active Python environment.

```sh
python -m pip install -r requirements-dev.txt
npm ci --ignore-scripts
make format
make format-check
```

## License

The [MIT License](LICENSE) covers the original code, shaders, scripts and documentation in this repository. Keep the copyright and permission notices when distributing copies or substantial portions of the toolkit.

Third-party software, SDKs and production assets retain their own terms. This license grants no rights to models, fonts, voices, music or artwork supplied separately.

The optional [score renderer](native/score.cpp) links to libpng and x264. If you distribute `build/score`, follow the licenses of the linked libraries, including the applicable [x264 GPL or commercial terms](https://x264.org/licensing/). The CLI runs [FFmpeg](https://ffmpeg.org/legal.html) as a separate executable. Check its build-specific license if you bundle it.
