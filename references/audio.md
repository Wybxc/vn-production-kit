# Recordings, foley and music

For [sound perspective and musical continuity](aesthetics.md#give-sound-a-point-of-view), start with what matters to the listener in the scene. The following tools can be called separately from an existing production.

## Analyze a take

Supply a mono 48 kHz recording. Use these commands on the test signal created by `vnkit demo build/demo`, or substitute a recorded line.

```sh
vnkit pause build/demo/source/signal.wav --near 0.55
vnkit mouth build/demo/source/signal.wav build/radio.json --speaker Radio --fps 30
```

`pause` suggests a sample index and a time in seconds. `--near` is the expected fraction of the recording, from 0.10 to 0.86. The analysis estimates energy every 10 ms, smooths it, then penalizes positions far from that fraction. Audition the suggested cut. Silence and recordings under 100 ms cannot supply a useful split.

`mouth` compares vowel-band energy against higher-frequency consonants. The 3,200-sample analysis window stays fixed when fps changes. Use `--amount 0.315` for a restrained opening or adjust the default 0.656. A standalone take starts at frame 0. For a film, use the whole-project `mouth.json` from `vnkit plan` to preserve global timing. See [voice.py](../vnkit/voice.py).

## Place a sound

```sh
vnkit foley snow_steps build/footsteps.wav --seed 7
vnkit foley --help
```

Choose a preset or a project-relative `path` to a 48 kHz mono or stereo file. Use `at` in seconds from the start of the movie. With `line` set, measure from that card's visible start. A negative offset can anticipate the action. Fix `seed` on a generated cue when reordering effects. The default seed is its zero-based position in the effects array.

| Family   | Available names                                                      |
| -------- | -------------------------------------------------------------------- |
| Movement | `cloth`, `steps`, `snow_steps`, `sliding_door`, `lock`, `paper`      |
| Objects  | `click`, `porcelain`, `can`, `open_can`, `clink`, `kettle`, `ticket` |
| Signals  | `vibrate`, `connect`, `hang_up`, `bell`, `platform`, `heart`         |
| Spaces   | `applause`, `crowd`, `wind`, `room`, `rail`, `brake`, `depart`       |

For a custom cue, a project script can synthesize it from scratch, combine library functions or use recorded material. Here a short local bus yields a standalone WAV. The kit’s mixer can also take it as an effect file. The bus duration includes decay. Choose a new filename for the output.

```python
import soundfile as sf
from vnkit.files import new_output
from vnkit.foley import Foley

bus = Foley(4, seed=7)
bus.steps(0.1, 4, 0.5, -24, snow=True)
bus.cloth(1.2, -31)
with new_output("build/arrival.wav") as target:
    sf.write(target, bus.fx + bus.floor, 48000, subtype="FLOAT")
```

## Render MIDI

```sh
vnkit tracks build/demo/source/theme.mid
vnkit events build/demo/source/theme.mid build/notes.txt --track 1 --tail 1.5
```

Numbers are zero-based MIDI track indices. Tempo changes from all tracks contribute to absolute sample times. A note-on with velocity 0 releases the note. The events file begins with total sample frames and event count. Each following row holds `sample opcode A B`. Opcodes 1–4 represent note-on, note-off, controller and unsigned pitch bend. The EXS path uses one channel per track and a fixed instrument. Use synchronous PPQN MIDI type 0 or 1.

For a SoundFont, provide a local SF2 or SF3 and a FluidSynth executable on PATH or through `--synth`. Each job reads a separate bank. Limit jobs for large sample sets.

```sh
vnkit stems build/demo/source/theme.mid build/stems --bank local/bank.sf2 --jobs 2
```

For an EXS instrument on macOS, keep the local sample library available to the audio unit. [Set `KIT`](../README.md#call-the-library-from-another-project) to the library checkout.

```sh
make -C "$KIT" sampler
vnkit exs build/demo/source/theme.mid build/flute.wav --track 1 --instrument local/flute.exs
```

If a patch is silent, check its playable range and the selected track. Use `--transpose` in semitones for a deliberate register change. The sampler stops a render block at the next MIDI event so notes retain their sample offsets. See [midi.py](../vnkit/midi.py) and [sampler.mm](../native/sampler.mm).

## Use the bundled mixer

Supply the finished background bed as a 48 kHz mono or stereo audio file in `music`. Mix separate stems before setting this field. Short beds leave silence. Long beds and effects end at the last movie sample. Set `music_db` and individual `gain_db` values in the range −90 to +24 dB. Start with the default −3 dB for music.

[The mixer](../vnkit/audio.py) writes `mix.wav` and `music-effects.wav` as 24-bit stereo. Dialogue spans drive a 10 ms automation grid. Adjacent voices take the maximum ducking amount so a quick exchange does not compound the attenuation. Music dips by up to 5.96 dB plus 1.39 dB for soft speech. Foley dips by up to 1.05 dB. Both versions use the same automation and stereo-linked limiter. The second mix omits the voice.

Review entrances and releases on both tracks. `sample_peaks` in the report are linear amplitudes. Assess perceived loudness and true peaks separately when a delivery specification requires them.
