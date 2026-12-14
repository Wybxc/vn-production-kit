# VN Production Kit

This editable external library saves agents the time of rewriting common production scripts. **Start in the user's project. Use any subset of the library, including none.** A new script or a different tool can be the entire solution. There is no need to adopt the kit's project format, extend the library or send work back to it.

The file name and reference layout borrow the Agent Skills convention. Keep the library in an ordinary checkout without registering it as a Skill.

## Choose what helps

- **Write a project script** when the work depends on a particular image, scene, gesture or delivery format. For example, a script can trace a curved pane in one painting and animate the passing landscape within it. This [standalone example](references/art-planning.md#decide-which-layers-move) uses ordinary array operations.
- **Reuse a small part** when a solved problem recurs. A custom compositor can import `vnkit.Clock` for frame-to-sample conversion. A different editing system can consume a WAV from `vnkit foley`. Neither use requires a film manifest.
- **Modify the library** when a general improvement saves repeated work. Agents can edit the implementation, shaders and references directly. [Library evolution](references/evolution.md) covers how to retain a useful decision. **No tests are required.**
- **Use a complete workflow** when its assumptions fit the production. The constraints in each reference apply to that component. They do not limit creative choices, languages or tools in the calling project.

## Find a technique

Read only the entries useful to the current task. The art references offer starting points for judgment. A different artistic intent can call for the opposite choice.

| Task                                    | Reference                                           | Useful question                                         |
| --------------------------------------- | --------------------------------------------------- | ------------------------------------------------------- |
| Plan art before drawing                 | [Art planning](references/art-planning.md)          | Which shots share a viewpoint, and what will move?      |
| Stage or revise a scene                 | [Visual novel aesthetics](references/aesthetics.md) | What can the viewer infer from this cut?                |
| Time a script to recordings             | [Timeline and captions](references/timeline.md)     | Where do speech, text and picture change?               |
| Animate a model                         | [Motion and meshes](references/live2d.md)           | Which poses need to share physical state?               |
| Composite an image or revise a delivery | [Picture and delivery](references/picture.md)       | Which layers and audio tracks need to survive?          |
| Create sound or render MIDI             | [Audio and MIDI](references/audio.md)               | Which stems, instruments and timing data already exist? |
| Animate an engraved score               | [Score video](references/score.md)                  | How do pages follow the continuous recording?           |
| Select a host or worker                 | [Platform constraints](references/platforms.md)     | Does the chosen component need a particular OS or GPU?  |

## Call the tools from a production

The [setup examples](README.md#call-the-library-from-another-project) use `KIT` as a shell variable pointing to the library checkout. The editable Python link makes `vnkit` importable from the production's own environment. Node helpers can be invoked by path independently. Native workers can be built with `make -C "$KIT"` and the relevant target.

For films using the bundled timeline, choose whichever of these steps are useful.

1. Start with the production's `project.json`. If an example would help, `vnkit demo build/demo` creates a small synthetic film and editable inputs in the current directory.
2. Run `vnkit plan project.json build/edit` before baking any animation that depends on the edit. The plan uses half-open intervals in video frames and 48 kHz audio sample frames. A changed take can move cuts and mouth curves.
3. For a single frame use `vnkit still project.json build/frame.png --frame 90` with an in-range frame. For a complete movie use `vnkit build project.json build/film`. These commands write to fresh destinations.

Any step can hand off to the production's own implementation. For example, a custom caption renderer can take the intervals from `timeline.json` and finish the film without calling `vnkit build`.
