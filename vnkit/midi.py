"""MIDI tempo map, single-channel sampler events and parallel SoundFont stems."""

import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import mido
import numpy as np
import soundfile as sf

from .clock import RATE
from .files import dump, new_output
from .timeline import seconds


def read(file):
    mid = mido.MidiFile(file)
    if mid.type == 2 or mid.ticks_per_beat <= 0:
        raise ValueError("Provide a synchronous PPQN MIDI file (type 0 or 1)")
    return mid


# CLI: vnkit tracks source/theme.mid
# Use the original zero-based track numbers. A conductor track may have no notes.
def tracks(mid):
    return [
        i
        for i, t in enumerate(mid.tracks)
        if any(m.type == "note_on" and m.velocity for m in t)
    ]


# Call schedule(mid, track=1, transpose=-12, tail=1.5) to move down an octave
# and retain a 1.5 s release. Events sharing a sample keep their original order.
def schedule(mid, track, transpose=0, tail=1.5):
    """Use every tempo event, even when the conductor shares a track with notes."""
    if track not in tracks(mid):
        raise ValueError(f"Select one nonempty track from {tracks(mid)}")
    seq = []
    last = 0
    for i, part in enumerate(mid.tracks):
        tick = 0
        for order, msg in enumerate(part):
            tick += msg.time
            if msg.type == "set_tempo" or (i == track and not msg.is_meta):
                seq.append((tick, i, order, msg))
        last = max(last, tick)
    events = []
    tempo = 500000
    moment = prev = 0
    channels = set()

    # Accumulated time in units of (microsecond / PPQN).
    def sample():
        return round(Fraction(moment * RATE, mid.ticks_per_beat * 1000000))

    for tick, _, _, msg in sorted(seq):
        moment += (tick - prev) * tempo
        prev = tick
        if msg.type == "set_tempo":
            if msg.tempo <= 0:
                raise ValueError("Invalid tempo")
            tempo = msg.tempo
            continue
        if msg.type in ("note_on", "note_off"):
            key = msg.note + transpose
            if not 0 <= key <= 127:
                raise ValueError("Transposition exceeds MIDI note range")
            on = msg.type == "note_on" and msg.velocity > 0
            events.append((sample(), 1 if on else 2, key, msg.velocity if on else 0))
        elif msg.type == "control_change":
            events.append((sample(), 3, msg.control, msg.value))
        elif msg.type == "pitchwheel":
            events.append((sample(), 4, msg.pitch + 8192, 0))
        else:
            continue
        channels.add(msg.channel)
    if len(channels) > 1:
        raise ValueError("The EXS adapter expects a single MIDI channel per track")
    moment += (last - prev) * tempo
    return max(sample() + round(seconds(tail, "tail") * RATE), events[-1][0] + 1), events


# Line one holds total sample frames and event count. Each following row is
# sample, opcode, A, B. The EXS reader consumes plain decimal integers.
def write_events(file, schedule):
    n, events = schedule
    with Path(file).open("w", encoding="ascii") as f:
        print(n, len(events), file=f)
        for row in events:
            print(*row, file=f)


# Build once with `make -C "$KIT" sampler`. Pass a local instrument path and a new WAV path.
# A single sampler receives one part. Render independent channels separately.
def sample_exs(mid, track, instrument, executable, output, transpose=0, tail=1.5):
    total, events = schedule(mid, track, transpose, tail)
    with new_output(output) as dest, TemporaryDirectory(dir=dest.parent) as tmp:
        data = Path(tmp) / "events.txt"
        raw = Path(tmp) / "stereo.f32"
        write_events(data, (total, events))
        with raw.open("wb") as f:
            subprocess.run(
                [str(Path(executable).resolve()), str(Path(instrument).resolve()), str(data)],
                stdout=f,
                check=True,
            )
        if raw.stat().st_size != total * 8:
            raise ValueError("Short sampler render")
        with (
            sf.SoundFile(dest, "w", RATE, 2, subtype="FLOAT", format="WAV") as stream,
            raw.open("rb") as f,
        ):
            while block := f.read(65536):
                stream.write(np.frombuffer(block, dtype="<f4").reshape(-1, 2))


def solo(mid, track):
    """Keep all meta timing, removing unrelated channel events. Preserve trailing rests."""
    result = mido.MidiFile(type=1, ticks_per_beat=mid.ticks_per_beat)
    for i, part in enumerate(mid.tracks):
        dest = mido.MidiTrack()
        skip = 0
        for msg in part:
            skip += msg.time
            if i == track or msg.is_meta:
                dest.append(msg.copy(time=skip))
                skip = 0
        if skip:
            dest.append(mido.MetaMessage("end_of_track", time=skip))
        result.tracks.append(dest)
    return result


# CLI: vnkit stems theme.mid build/stems --bank local/piano.sf2 --jobs 2
# A worker loads its own bank. Lower jobs for large SoundFonts or limited memory.
def stems(mid, bank, executable, output, jobs=2):
    selected = tracks(mid)
    if not selected or not 1 <= jobs <= 12:
        raise ValueError("Need notes and 1..12 workers")
    with new_output(output, directory=True) as stage:

        def render(track):
            path = stage / f"track-{track:03d}"
            solo(mid, track).save(path.with_suffix(".mid"))
            args = [
                executable,
                "-ni",
                "-q",
                "-r",
                str(RATE),
                "-T",
                "wav",
                "-O",
                "float",
                "-F",
                str(path.with_suffix(".wav")),
                "-g",
                ".55",
                "-o",
                "synth.reverb.room-size=.59",
                "-o",
                "synth.reverb.level=.38",
                "-o",
                "synth.reverb.damp=.61",
                "-o",
                "synth.chorus.level=.19",
                str(Path(bank).resolve()),
                str(path.with_suffix(".mid")),
            ]
            subprocess.run(args, check=True)
            with sf.SoundFile(path.with_suffix(".wav")) as audio:
                if audio.samplerate != RATE or audio.channels != 2:
                    raise ValueError("Unexpected stem format")
                peak = max((float(np.max(abs(x))) for x in audio.blocks(65536)), default=0)
                if not 0 < peak < float("inf"):
                    raise ValueError(f"Invalid or silent stem {track}")
                return dict(
                    track=track, name=mid.tracks[track].name, frames=audio.frames, peak=peak
                )

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            report = list(pool.map(render, selected))
        dump(stage / "stems.json", report)
    return report
