"""Command-line entry points. All output paths must be new."""

# Start with `vnkit demo build/demo`, then edit build/demo/source/project.json.
# Render edits to a new path using `vnkit build build/demo/source/project.json build/take2`.
# A successful command exits with 0. Machine-readable reports go to stdout.
# Use `vnkit <command> --help` for positional arguments and per-command switches.
import argparse
import json
import subprocess
import sys
from pathlib import Path

import soundfile as sf

from . import __version__, midi, pipeline, video
from .clock import RATE, Clock
from .doctor import checkout_worker, diagnose
from .files import dump, load, new_output
from .foley import PRESETS, synthesize
from .mesh import raster
from .score import recital
from .voice import mouth_curve, split_point


def parser():
    p = argparse.ArgumentParser(prog="vnkit", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    commands = p.add_subparsers(dest="command", required=True)

    def sub(name, text, *fields):
        q = commands.add_parser(name, help=text, description=text)
        for field in fields:
            q.add_argument(field, type=Path)
        return q

    def worker(command, option, name):
        # Resolve defaults from the library. Explicit paths belong to the caller.
        executable = checkout_worker(name)
        command.add_argument(
            option,
            type=Path,
            metavar="EXECUTABLE",
            default=executable,
            required=executable is None,
            help=f"Path to the {name} worker (defaults to the library checkout's build/{name})"
            if executable is not None
            else f"Path to a compiled {name} worker",
        )

    q = sub("doctor", "Inspect host tools and optional native backends")
    q.add_argument(
        "--device",
        type=Path,
        metavar="EXECUTABLE",
        help="Query the active GPU with a trusted macOS stage worker",
    )
    for name, desc, fields in [
        ("demo", "Generate a tiny standalone example and render it", ["output"]),
        ("build", "Compile and render a complete project", ["project", "output"]),
        ("still", "Render a single PNG from an absolute frame number", ["project", "output"]),
    ]:
        q = sub(name, desc, *fields)
        q.add_argument(
            "--metal", type=Path, metavar="EXECUTABLE", help="Use the compiled stage backend"
        )
        if name == "still":
            q.add_argument("--frame", required=True, type=int)
    sub("plan", "Compile timeline, mouth curves and SRT", "project", "output")
    q = sub("check", "Check delivery timing and compressed audio hashes", "video")
    q.add_argument("--timeline", type=Path, help="Also require a matching dual-track film")
    sub(
        "replace",
        "Use another picture while preserving audio packets",
        "master",
        "picture",
        "output",
    )
    q = sub("foley", "Synthesize a stereo WAV cue")
    q.add_argument("name", choices=sorted(PRESETS))
    q.add_argument("output", type=Path)
    q.add_argument("--seed", type=int, default=0)
    q = sub("mouth", "Analyze a mono take and write a mouth.json", "input", "output")
    q.add_argument("--fps", default="30")
    q.add_argument("--amount", type=float, default=0.656)
    q.add_argument("--speaker", default="A")
    q = sub("pause", "Suggest a sample offset between two clauses", "input")
    q.add_argument("--near", type=float, default=0.5, help="Relative position in [.1,.86]")
    sub("tracks", "List the MIDI tracks that contain notes", "input")
    for name, desc in [
        ("events", "Write timed sampler events"),
        ("exs", "Render one track with a local EXS"),
    ]:
        q = sub(name, desc, "input", "output")
        q.add_argument("--track", type=int, required=True)
        q.add_argument("--transpose", type=int, default=0)
        q.add_argument("--tail", type=float, default=1.5)
        if name == "exs":
            q.add_argument("--instrument", type=Path, required=True)
            worker(q, "--sampler", "sampler")
    q = sub("stems", "Render MIDI tracks through FluidSynth", "input", "output")
    q.add_argument("--bank", type=Path, required=True)
    q.add_argument("--synth", default="fluidsynth")
    q.add_argument("--jobs", type=int, default=2)
    q = sub("mesh", "Render a baked mesh to a transparent PNG sequence", "source", "output")
    q.add_argument("textures", nargs="+", type=Path)
    worker(q, "--renderer", "mesh")
    q.add_argument(
        "--size", nargs=2, type=int, default=(1920, 1080), metavar=("WIDTH", "HEIGHT")
    )
    q.add_argument("--view", nargs=3, type=float, metavar=("CX", "CY", "HEIGHT"))
    q = sub("recital", "Render and chapter a score album", "album", "output")
    worker(q, "--renderer", "score")
    q.add_argument("--cache", type=Path)
    q.add_argument("--jobs", type=int, default=2)
    return p


def run(a):
    cmd = a.command
    if cmd == "doctor":
        return diagnose(a.device)
    if cmd == "demo":
        return pipeline.demo(a.output, a.metal)
    if cmd == "build":
        return pipeline.build(a.project, a.output, a.metal)
    if cmd == "plan":
        return pipeline.plan_only(a.project, a.output)
    if cmd == "still":
        return pipeline.still(a.project, a.frame, a.output, a.metal)
    if cmd == "check":
        return video.check(a.video, load(a.timeline) if a.timeline else None)
    if cmd == "replace":
        return video.replace_picture(a.master, a.picture, a.output)
    if cmd == "foley":
        with new_output(a.output) as dest:
            sf.write(dest, synthesize(a.name, a.seed), RATE, format="WAV", subtype="PCM_24")
        return None
    if cmd in ("pause", "mouth"):
        data, rate = sf.read(a.input)
        if rate != RATE:
            raise ValueError("Expected 48 kHz mono audio")
        if cmd == "pause":
            pos = split_point(data, a.near)
            return dict(sample=pos, seconds=pos / RATE)
        clock = Clock(a.fps)
        index, values = mouth_curve(data, clock, amount=a.amount)
        spans = [dict(who=a.speaker, line=1, start=index, values=values.round(4).tolist())]
        with new_output(a.output) as out:
            dump(out, dict(fps=str(clock.fps), frames=len(values), spans=spans))
        return None
    if cmd == "mesh":
        return raster(a.source, a.output, a.textures, a.renderer, a.size, a.view)
    if cmd == "recital":
        return recital(a.album, a.output, a.renderer, a.jobs, a.cache)
    mid = midi.read(a.input)
    if cmd == "tracks":
        return [{"track": i, "name": mid.tracks[i].name} for i in midi.tracks(mid)]
    if cmd == "stems":
        return midi.stems(mid, a.bank, a.synth, a.output, a.jobs)
    if cmd == "exs":
        return midi.sample_exs(
            mid, a.track, a.instrument, a.sampler, a.output, a.transpose, a.tail
        )
    if cmd == "events":
        with new_output(a.output) as out:
            midi.write_events(out, midi.schedule(mid, a.track, a.transpose, a.tail))
        return None
    raise ValueError("Unknown command")


def main():
    args = parser().parse_args()
    try:
        report = run(args)
        if report is not None:
            print(json.dumps(report, indent=2, ensure_ascii=False))
    except (
        OSError,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.CalledProcessError,
        EOFError,
    ) as exc:
        print(f"vnkit: {exc}", file=sys.stderr)
        return 1
    return 0
