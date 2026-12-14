"""A small original fixture generated entirely from geometry and oscillators."""

import mido
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter

from .clock import RATE
from .files import dump
from .foley import Foley

# Run `vnkit demo build/demo` to create this project and its rendered output.
# All test material is generated locally. Change SIZE only together with the drawing coordinates.
SIZE = (800, 450)


def landscape(dawn):
    w, h = SIZE
    rng = np.random.default_rng(739)
    top = (41, 52, 104) if dawn else (7, 15, 43)
    horizon = (251, 173, 135) if dawn else (80, 142, 172)
    y = np.linspace(0, 1, h)[:, None]
    gradient = np.clip((y / 0.7) ** 1.13, 0, 1)
    sky = np.array(top) + gradient * (np.array(horizon) - top)
    sky = Image.fromarray(np.repeat(sky[:, None, :], w, axis=1).astype(np.uint8))
    draw = ImageDraw.Draw(sky, "RGBA")
    for x, y, level in rng.random((145, 3)):
        x, y = x * w, y * h * 0.57
        draw.ellipse((x, y, x + 1, y + 1), fill=(224, 237, 255, round(200 * level)))
    mx, my = (542, 153) if dawn else (550, 105)
    for r in range(165, 26, -4):
        draw.ellipse((mx - r, my - r, mx + r, my + r), fill=(255, 235, 164, 2))
    draw.ellipse((mx - 25, my - 25, mx + 25, my + 25), fill="#fff1bc")
    for i, col in enumerate(("#4a6590", "#314c74", "#203859", "#102741")):
        base = h * (0.47 + i * 0.083)
        row = [
            (x, base + rng.uniform(-36, 21) + np.sin(x / 60 + i) * 24)
            for x in range(-30, w + 76, 65)
        ]
        draw.polygon([(0, h), *row, (w, h)], fill=col)
    draw.polygon([(0, 255), (265, 220), (800, 330), (800, h), (0, h)], fill="#142c48")
    draw.polygon([(0, 255), (265, 220), (620, 293), (244, 232)], fill="#88b6cd")
    return sky


def cabin():
    image = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(image)
    draw.polygon([(162, 232), (162, 165), (215, 126), (268, 165), (268, 232)], fill="#183450")
    draw.rectangle((268, 165, 355, 231), fill="#112135")
    draw.rectangle((275, 114, 288, 135), fill="#183450")
    draw.polygon([(215, 124), (311, 124), (370, 167), (260, 167)], fill="#a9d6ec")
    draw.line([(148, 172), (215, 123), (268, 167)], fill="#e6f6ff", width=6)
    glow = Image.new("RGBA", SIZE)
    g = ImageDraw.Draw(glow)
    for x in [181, 221, 280, 319]:
        draw.rectangle((x, 181, x + 18, 202), fill="#ffc879")
        g.rectangle((x - 5, 176, x + 23, 206), fill=(253, 161, 51, 174))
        draw.line((x + 9, 181, x + 9, 202), fill="#7b5142", width=2)
        draw.line((x, 192, x + 18, 192), fill="#7b5142", width=2)
    image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(13)))
    draw = ImageDraw.Draw(image)
    for x, y, z in [
        (110, 235, 112),
        (400, 257, 129),
        (438, 261, 89),
        (43, 298, 226),
        (740, 357, 256),
        (657, 340, 135),
    ]:
        draw.rectangle((x - 3, y - z, x + 3, y), fill="#081d32")
        for k in range(4):
            d = z * (0.1 + 0.032 * k)
            t = y - z + k * 0.158 * z
            draw.polygon(
                [(x, t), (x - d, t + 0.405 * z), (x, t + 0.37 * z), (x + d, t + 0.405 * z)],
                fill="#081b31",
            )
            draw.line((x, t, x + d, t + 0.405 * z), fill="#638aa5", width=2)
    return image


# The two MIDI tracks exercise a shared tempo change. The companion waveform
# is rendered with the procedural ping voice, so the demo needs no sample bank.
def music(root):
    mid = mido.MidiFile(type=1, ticks_per_beat=480)
    tempo = mid.add_track("Pulse")
    tempo.append(mido.MetaMessage("set_tempo", tempo=500000))
    tempo.append(mido.MetaMessage("set_tempo", tempo=560000, time=2880))
    bus = Foley(7, seed=34)
    for group, keys in enumerate(((72, 79, 76, 74, 69, 72, 79, 76, 74), (48, 55, 53, 48))):
        track = mid.add_track(("Light", "Water")[group])
        unit = 480 * (group + 1)
        for i, note in enumerate(keys):
            tick = i * unit
            t = min(tick, 2880) / 960 + max(0, tick - 2880) * 0.56 / 480
            bus.ping(
                t,
                note,
                -20 - group,
                0.18 if not group else -0.18,
                1.66 + group * 0.3,
                1.0,
                True,
            )
            track.append(mido.Message("note_on", channel=group, note=note, velocity=53))
            track.append(mido.Message("note_off", channel=group, note=note, time=unit))
    mid.save(root / "theme.mid")
    sf.write(root / "music.wav", bus.fx, RATE, subtype="PCM_24")
    # Deliberately not a speech recording. Exercise both silence and mouth activity.
    t = np.arange(round(RATE * 1.36)) / RATE
    tone = 0.105 * np.sin(2 * np.pi * 238 * t) + 0.044 * np.sin(2 * np.pi * 476 * t)
    shape = sum(np.exp(-(((t - c) / 0.091) ** 2)) for c in (0.24, 0.48, 0.98, 1.14))
    sf.write(root / "signal.wav", tone * shape, RATE, subtype="PCM_24")


def create(root):
    root.mkdir(parents=True, exist_ok=True)
    landscape(False).save(root / "night.png")
    landscape(True).save(root / "dawn.png")
    cabin().save(root / "cabin.png")
    music(root)
    (root / "script.md").write_text(
        "## North shore\nThe signal came just before dawn.\n"
        "【Two short pulses】\n**Radio** Can you see the light?\n"
        "## Morning\n**Keeper** I can see it now.\n",
        encoding="utf-8",
    )
    data = {
        "script": "script.md",
        "fps": 30,
        "size": SIZE,
        "colors": {"Radio": "#a4e9ff", "Keeper": "#ffd08a"},
        "shots": [
            {
                "line": 1,
                "background": "night.png",
                "layer": "cabin.png",
                "zoom": [1, 1.08],
                "snow": 0.83,
                "light": 0.34,
            },
            {
                "line": 3,
                "background": "dawn.png",
                "layer": "cabin.png",
                "zoom": [1.08, 1.0],
                "snow": 0.24,
                "light": 0.85,
                "fade": 0.55,
            },
        ],
        "takes": {
            "1": {"seconds": 1.84},
            "2": {"voice": "signal.wav", "seconds": 1.83},
            "3": {"pause": 0.36, "seconds": 1.98},
        },
        "music": "music.wav",
        "music_db": -1.5,
        "effects": [
            {"at": 0.02, "name": "wind", "gain_db": -6},
            {"line": 2, "at": -0.18, "name": "click"},
            {"line": 3, "at": -0.24, "name": "snow_steps", "gain_db": -3},
        ],
    }
    config = root / "project.json"
    dump(config, data)
    return config
