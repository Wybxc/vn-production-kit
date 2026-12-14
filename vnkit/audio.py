"""Build aligned dialogue and clean stereo mixes without buffering the entire film."""

import math
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.ndimage import gaussian_filter1d, maximum_filter1d

from .clock import RATE, Clock
from .files import asset, dump, only
from .foley import PRESETS, synthesize
from .timeline import seconds
from .voice import mouth_curve

# Use `vnkit build project.json out/take` to mix and mux the delivery tracks.
# The mix() API expects a validated plan, an asset root and an empty output directory.
TICK = 480  # One point of dialogue automation per 10 ms
BLOCK = RATE * 5
PAD = RATE // 5


def gain(value):
    if type(value) not in (float, int) or not -90 <= value <= 24:
        raise ValueError("Gain must be in [-90,24] dB")
    return 10 ** (value / 20)


def ramp(x):
    z = x.clip(0, 1)
    return z * z * (3 - 2 * z)


# Column 0 attenuates music. Column 1 attenuates foley. Both are linear gains.
# Tune the lead and release in seconds before changing the smoothing widths in ticks.
def duck(samples, voices):
    """Max rather than sum overlapping pauses. Both mixes share the same timing."""
    t = np.arange(math.ceil(samples / TICK) + 1) * 0.01
    w = np.zeros_like(t)
    soft = np.zeros_like(t)
    for v in voices:
        a = v["start"] / RATE
        b = v["stop"] / RATE
        sl = slice(max(0, round((a - 1.15) * 100)), round((b + 1.86) * 100))
        x = t[sl]
        m = ramp((x - a + 0.82) / 0.74) * ramp((b + 1.69 - x) / 1.52)
        w[sl] = np.maximum(w[sl], m)
        if v["soft"]:
            soft[sl] = np.maximum(soft[sl], m)
    w = gaussian_filter1d(w, 15)
    soft = gaussian_filter1d(soft, 32)
    return np.column_stack((10 ** ((-5.96 * w - 1.39 * soft) / 20), 10 ** (-1.05 * w / 20)))


# Pass a float array [samples, 2]. Apply the returned gain as samples * gain[:, None].
# This is an oversampled peak estimate, not a certified loudness measurement.
def limiter(samples):
    """A shared gain per stereo pair, 2x peak estimate, 1 ms grid, 1.78 dB margin."""
    up = signal.resample_poly(samples, 2, 1, axis=0)
    n = (len(up) + 95) // 96
    peak = np.pad(np.max(abs(up), axis=1), (0, n * 96 - len(up))).reshape(n, 96).max(axis=1)
    excess = np.maximum(0.0, 20 * np.log10(peak.clip(1e-9)) + 1.78)
    envelope = np.maximum(
        maximum_filter1d(excess, 21), maximum_filter1d(excess, 102, origin=46) * 0.63
    )
    envelope = np.maximum(gaussian_filter1d(envelope, 2), excess)
    control = np.interp(np.arange(len(samples)) / 48, np.arange(n) + 0.5, envelope)
    return 10 ** (-control / 20)


def validate_bed(root, project, plan):
    gain(project.get("music_db", -3))
    if "music" in project:
        info = sf.info(asset(root, project["music"]))
        if info.channels not in (1, 2) or info.samplerate != RATE or not info.frames:
            raise ValueError("Music needs 48 kHz mono or stereo audio")
    elif "music_db" in project:
        raise ValueError("music_db requires music")
    effects = project.get("effects", [])
    if not isinstance(effects, list):
        raise ValueError("effects must be an array")
    for i, fx in enumerate(effects):
        only(fx, "line at name path seed gain_db", f"effect {i + 1}")
        line = fx.get("line", 1)
        if type(line) is not int or not 1 <= line <= len(plan["cards"]):
            raise ValueError("Invalid effect line")
        if ("name" in fx) == ("path" in fx):
            raise ValueError("Specify exactly one of name or path for an effect")
        if "path" in fx:
            info = sf.info(asset(root, fx["path"]))
            if info.channels not in (1, 2) or info.samplerate != RATE or not info.frames:
                raise ValueError("Effects need 48 kHz mono or stereo audio")
            if "seed" in fx:
                raise ValueError("Seed applies to synthesized effects only")
        else:
            if not isinstance(fx["name"], str) or fx["name"] not in PRESETS:
                raise ValueError(f"Unknown preset {fx['name']!r}")
            if type(fx.get("seed", 0)) is not int or fx.get("seed", 0) < 0:
                raise ValueError("Invalid seed")
        gain(fx.get("gain_db", 0))
        effect_start(plan, fx)


# Set {"line": 2, "at": -0.1} to lead card 2 by 100 ms.
# Without line, at is measured from the start of the movie.
def effect_start(plan, fx):
    # "at" is absolute unless a card is specified. Negative offsets are useful for anticipation.
    delta = fx.get("at", 0)
    if type(delta) not in (int, float):
        raise ValueError("at must be a number of seconds")
    seconds(abs(delta), "at")
    origin = 0
    if "line" in fx:
        origin = Clock(plan["fps"]).sample(plan["cards"][fx["line"] - 1]["start"])
    pos = origin + round(delta * RATE)
    if not 0 <= pos < plan["samples"]:
        raise ValueError("Effect starts outside the film")
    return pos


def read_audio(file, offset, count):
    with sf.SoundFile(file) as src:
        src.seek(offset)
        data = src.read(count, dtype="float32", always_2d=True)
        if len(data) != count or not np.isfinite(data).all():
            raise ValueError(f"Invalid or truncated recording: {file}")
        return data


def _spans(root, project, plan, work):
    if "music" in project:
        yield 0, 0, asset(root, project["music"]), gain(project.get("music_db", -3))
    for i, fx in enumerate(project.get("effects", [])):
        start = effect_start(plan, fx)
        if "path" in fx:
            path = asset(root, fx["path"])
        else:
            seed = fx.get("seed", i)
            path = work / f"{fx['name']}-{seed}.wav"
            if not path.exists():
                sf.write(path, synthesize(fx["name"], seed), RATE, subtype="FLOAT")
        yield 1, start, path, gain(fx.get("gain_db", 0))
    for card in plan["cards"]:
        if "voice" in card:
            v = card["voice"]
            yield 2, v["start"], asset(root, v["path"]), gain(v["gain_db"]) * math.sqrt(0.5)


# Emit sparse per-speaker spans. Frames outside a span have aperture zero.
def write_mouth(root, plan, file):
    clock = Clock(plan["fps"])
    spans = []
    for card in plan["cards"]:
        v = card.get("voice")
        if not v or not v["mouth"]:
            continue
        data = read_audio(asset(root, v["path"]), 0, v["stop"] - v["start"])[:, 0]
        first, values = mouth_curve(data, clock, v["start"], 0.315 if v["soft"] else 0.656)
        spans.append(
            dict(
                line=card["line"], who=card["who"], start=first, values=values.round(4).tolist()
            )
        )
    dump(file, dict(fps=plan["fps"], frames=plan["frames"], spans=spans))


def mix(root, project, plan, out):
    """Write a full mix and a music/effects mix. Both follow the same ducking and gain."""
    validate_bed(root, project, plan)
    length = plan["samples"]
    curves = duck(length, [card["voice"] for card in plan["cards"] if "voice" in card])
    ticks = np.arange(len(curves))
    with ExitStack() as stack:
        temp = Path(stack.enter_context(TemporaryDirectory(dir=out)))
        spans = [
            (bus, a, a + sf.info(path).frames, path, level)
            for bus, a, path, level in _spans(root, project, plan, temp)
        ]
        files = [
            stack.enter_context(
                sf.SoundFile(
                    out / file, mode="w", samplerate=RATE, channels=2, subtype="PCM_24"
                )
            )
            for file in ("mix.wav", "music-effects.wav")
        ]
        peaks = np.zeros(2)
        for start in range(0, length, BLOCK):
            end = min(start + BLOCK, length)
            a = max(0, start - PAD)
            b = min(length, end + PAD)
            # Read extra context at both edges so lookahead and filter transients stay
            # outside the written block. Advance by BLOCK, never by the padded length.
            keep = slice(start - a, end - a)
            music, fx, voice = buses = np.zeros((3, b - a, 2), dtype="float32")
            for bus, i, j, path, level in spans:
                u, v = max(a, i), min(b, j)
                if u < v:
                    buses[bus, u - a : v - a] += level * read_audio(path, u - i, v - u)
            pos = np.arange(a, b) / TICK
            music *= np.interp(pos, ticks, curves[:, 0])[:, None]
            fx *= np.interp(pos, ticks, curves[:, 1])[:, None]
            bed = music + fx
            full = bed + voice
            # Cancellation in one version must not let the other version clip.
            scale = np.minimum(limiter(full), limiter(bed))
            ceiling = 10 ** (-1.78 / 20)
            mag = np.maximum(abs(full), abs(bed)).max(axis=1)
            scale = np.minimum(scale, ceiling / mag.clip(1e-9))
            for index, data in enumerate((full, bed)):
                block = data[keep] * scale[keep, None]
                if not np.isfinite(block).all():
                    raise ValueError("Non-finite audio mix")
                peaks[index] = max(peaks[index], abs(block).max())
                files[index].write(block)
    return dict(sample_peaks=peaks.tolist(), samples=length)
