# Compile the edit

This format belongs to `vnkit plan` and the bundled film renderer. A custom editor can use the clock, timing data or captions separately. For a scene that needs overlapping speech or independent picture cuts, a project script can keep its own timeline.

Run the examples from the production directory. The optional `vnkit demo build/demo` generates the source files used below. Save the JSON beside the images and audio.

```json
{
  "script": "script.md",
  "fps": "30000/1001",
  "size": [800, 450],
  "colors": { "Radio": "#a4e9ff", "Keeper": "#ffd08a" },
  "takes": {
    "1": { "seconds": 1.84 },
    "2": { "voice": "signal.wav", "seconds": 1.83, "tail": 0.24 },
    "3": { "pause": 0.36, "seconds": 1.98 }
  },
  "shots": [
    {
      "line": 1,
      "background": "night.png",
      "layer": "cabin.png",
      "zoom": [1, 1.08],
      "snow": 0.83
    },
    {
      "line": 3,
      "background": "dawn.png",
      "layer": "cabin.png",
      "zoom": [1.08, 1],
      "light": 0.85,
      "fade": 0.55
    }
  ],
  "music": "music.wav",
  "music_db": -3,
  "effects": [
    { "at": 0.02, "name": "wind", "gain_db": -6 },
    { "line": 2, "at": -0.18, "name": "click", "seed": 7 }
  ]
}
```

Resolve assets relative to the configuration file. Put them inside the project directory. Absolute asset paths and symlinks pointing outside it are rejected. Choose a fresh destination for the CLI. Existing outputs are preserved.

## Write cards

For choices about [caption timing and attention](aesthetics.md#leave-time-to-look-up), consider how the reader moves between the words and the picture.

```text
## North shore
The signal came just before dawn.
【Two short pulses】
**Radio** Can you see the light?
## Morning
**Keeper** I can see it now.
**FIN**
```

- Begin a scene with `## `. The heading is stored in the timeline and clears the speaker. It never becomes an on-screen title.
- One nonempty text line makes one card. A speaker stays active until another name, a scene heading or a standalone `**`. Use `**Name**` alone to name the following lines. Use `**FIN**` to terminate input before notes.
- Surround a production cue with `【` and `】`. It attaches to the next card as metadata. Schedule the corresponding sound or action explicitly.
- Number cards from 1, including narration. The example has three cards. Adding a card shifts subsequent IDs, so check the affected keys in `takes` and `shots`.
- For Chinese, Japanese or other non-ASCII dialogue, set `font` to a local font file covering those characters. Speaker colors are `#rrggbb`. Wrapping considers word boundaries, punctuation and measured width. Split long cards when a two-line layout cannot fit.

## Choose timing

Use a rational frame rate string when needed. The default is 30 fps at 1920 × 1080. Both dimensions must be even and within 144–8192. `seconds` sets minimum on-screen time. Without it, the compiler estimates reading time from the script. `pause` precedes the visible card. `tail` holds the card after the voice ends. All three are seconds.

A voice is a nonempty 48 kHz mono recording. A longer recording extends the card to the first frame boundary covering the final sample and the tail. Set `mouth` to false for inner speech or an off-screen voice. Set `soft` to true to reduce mouth opening and give a quiet line more room over the music. `gain_db` changes the level of the recording.

For a named card, the compiler defaults to visible lip motion when a voice is supplied. Narration defaults to a closed mouth. A silent card needs only timing fields. Use [audio and MIDI](audio.md) for recording analysis and mixing.

## Check a cut

```sh
vnkit plan build/demo/source/project.json build/edit
vnkit still build/demo/source/project.json build/dialogue.png --frame 96
```

Read `timeline.json` before attaching animation. The first shot starts at card 1. Subsequent shot IDs increase strictly. For an animation beginning with a new shot, use `shot.start`, which includes the leading pause, and allocate `shot.end - shot.start` images. Compile once with a still or background, bake to that length, then attach the sequence. With a recording change, detach an obsolete sequence while recompiling.

`captions.srt` uses the visible interval `[card.start, card.end)` and includes the speaker. `mouth.json` uses sparse absolute frame spans. Only `card.voice.start` and `card.voice.stop` use audio sample indices. At 30 fps a frame is 1,600 samples. At 30000/1001 fps the corresponding intervals alternate between 1,601 and 1,602 samples. Use `Clock.sample(b) - Clock.sample(a)` for exact lengths.

Relevant implementation files are [clock.py](../vnkit/clock.py), [timeline.py](../vnkit/timeline.py) and [captions.py](../vnkit/captions.py).
