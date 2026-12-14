"""Compile scene cards and optional recordings into frame and sample intervals."""

from __future__ import annotations

import math
import re
from pathlib import Path

import soundfile as sf

from .clock import RATE, Clock
from .files import asset, dump, load, only


# Start a scene with '## Pier'. Use '**A** Hello.' for a speaker and '**' to clear it.
# The line field is a 1-based card ID, independent of blank lines and file line numbers.
def parse(text):
    """Each nonempty line in a scene is one card. Bare ** resets the speaker."""
    cards = []
    cues = []
    scene = None
    who = ""
    for number, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not s:
            continue
        if s == "**FIN**":
            break
        if s.startswith("## "):
            if cues:
                raise ValueError(f"Unattached cue before line {number}")
            scene = s[3:].strip("* ")
            who = ""
            if not scene:
                raise ValueError(f"Missing scene title at line {number}")
            continue
        if scene is None:
            continue
        if s.startswith("【") and s.endswith("】"):
            if not s[1:-1].strip():
                raise ValueError(f"Empty cue at line {number}")
            cues.append(s[1:-1].strip())
            continue
        if s in {"**", "****"}:
            who = ""
            continue
        m = re.fullmatch(r"\*\*(.+?)\*\*(.*)", s)
        if m:
            who, s = m[1].strip(), m[2].strip()
            if not s:
                continue
        cards.append(dict(line=len(cards) + 1, scene=scene, who=who, text=s, cues=cues))
        cues = []
    if not cards or cues:
        raise ValueError("Expected cards after a ## scene heading, without dangling cues")
    return cards


def reading_time(text, spoken):
    """Reading estimate for CJK, with reduced weight for Latin letters."""
    clean = re.sub(r"[，。！？……、「」♪——\s,.!?]", "", text)
    units = len(clean) - 0.5 * len(re.findall("[a-zA-Z]", clean))
    d = 1 + units / (6.45 if spoken else 6.05)
    d += (
        0.17 * text.count("，")
        + 0.26 * text.count("……")
        + 0.12 * text.count("。")
        + 0.22 * text.count("——")
    )
    return max(d, 1.76 if len(clean) < 5 else 2.12)


def seconds(n, name):
    if type(n) not in (int, float) or not math.isfinite(n) or not 0 <= n <= 86400:
        raise ValueError(f"{name} must be a nonnegative duration in seconds")
    return n


# Example: plan = compile_project('source/project.json')
# Keep frame ranges half-open. card.pre includes the leading pause, card.start
# is the first visible frame, and card.end is already the next card's pre.
def compile_project(config):
    config = Path(config)
    root = config.parent
    project = load(config)
    only(
        project, "script fps size takes shots font colors music music_db effects lut", "project"
    )
    clock = Clock(project.get("fps", 30))
    size = project.get("size", [1920, 1080])
    if (
        not isinstance(size, list)
        or len(size) != 2
        or not all(type(v) is int and 144 <= v <= 8192 and v % 2 == 0 for v in size)
    ):
        raise ValueError("size requires even [width,height] values between 144 and 8192")
    script = asset(root, project.get("script", "script.md"))
    cards = parse(script.read_text(encoding="utf-8-sig"))
    takes = project.get("takes", {})
    if not isinstance(takes, dict) or set(takes) - {str(c["line"]) for c in cards}:
        raise ValueError("takes must use existing card numbers as keys")
    shots = project.get("shots", [])
    if not isinstance(shots, list) or not shots:
        raise ValueError("Set shots starting at line 1")
    boundaries = {}
    for s in shots:
        only(s, "line background layer sequence zoom fade snow light", "shot")
        i = s.get("line")
        if type(i) is not int or not 1 <= i <= len(cards) or i <= max(boundaries, default=0):
            raise ValueError("Shot line numbers must be valid, unique and increasing")
        if "layer" in s and "sequence" in s:
            raise ValueError("A shot accepts one of layer and sequence")
        for name in ("background", "layer", "sequence"):
            if name in s:
                asset(root, s[name])
        if not s.get("background"):
            raise ValueError(f"Shot {i} needs a background")
        zoom = s.get("zoom", [1, 1])
        if (
            not isinstance(zoom, list)
            or len(zoom) != 2
            or not all(type(z) in (int, float) and 1 <= z <= 8 for z in zoom)
        ):
            raise ValueError("zoom needs two values in [1,8]")
        for name in ("snow", "light"):
            if not 0 <= seconds(s.get(name, 0), name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        boundaries[i] = {**s, "fade_frames": clock.frames(seconds(s.get("fade", 0), "fade"))}
    if 1 not in boundaries or boundaries[1]["fade_frames"]:
        raise ValueError(
            "The first shot must start on line 1 and cannot crossfade from a missing shot"
        )

    t = 0
    for card in cards:
        i = card["line"]
        if i in boundaries:
            shot = boundaries[i]
            shot["start"] = t
        cfg = takes.get(str(i), {})
        only(cfg, "pause seconds voice tail mouth soft gain_db", "take")
        a = t + clock.frames(
            seconds(cfg.get("pause", 0.16 if i in boundaries else 0.06), "pause")
        )
        minimum = seconds(
            cfg.get("seconds", reading_time(card["text"], bool(card["who"]))), "seconds"
        )
        b = a + max(1, clock.frames(minimum))
        if "voice" in cfg:
            info = sf.info(asset(root, cfg["voice"]))
            if info.samplerate != RATE or info.channels != 1 or info.frames <= 0:
                raise ValueError(f"Card {i} requires non-empty mono audio at {RATE} Hz")
            soft = cfg.get("soft", False)
            mouth = cfg.get("mouth", bool(card["who"]))
            gain = cfg.get("gain_db", 0)
            if (
                type(soft) is not bool
                or type(mouth) is not bool
                or type(gain) not in (float, int)
                or not -90 <= gain <= 24
            ):
                raise ValueError(f"Card {i}: check mouth, soft and gain_db")
            if mouth and not card["who"]:
                raise ValueError(f"Card {i}: mouth animation needs a speaker")
            start = clock.sample(a)
            # This pair uses absolute 48 kHz sample indices. Do not round the recording
            # itself to a whole frame. Only round the outgoing picture boundary.
            stop = start + info.frames
            tail = round(seconds(cfg.get("tail", 0.24), "tail") * RATE)
            b = max(b, clock.cover(stop + tail))
            card["voice"] = dict(
                path=cfg["voice"], start=start, stop=stop, mouth=mouth, soft=soft, gain_db=gain
            )
        elif set(cfg) - {"pause", "seconds"}:
            raise ValueError(f"Card {i}: voice options require a recording")
        card.update(start=a, end=b, pre=t, shot=shot["line"])
        t = b
        shot["end"] = t
    for shot in boundaries.values():
        if shot["fade_frames"] > shot["end"] - shot["start"]:
            raise ValueError(f"Fade exceeds duration of shot {shot['line']}")
    for f in ("music", "font", "lut"):
        if f in project:
            asset(root, project[f])
    if not isinstance(project.get("colors", {}), dict):
        raise ValueError("colors must map speaker names to colors")
    return dict(
        schema=1,
        fps=str(clock.fps),
        rate=RATE,
        size=size,
        frames=t,
        samples=clock.sample(t),
        cards=cards,
        shots=list(boundaries.values()),
    )


# The caller creates folder. SRT and timeline.json use the same edit decisions.
def write_plan(plan, folder):
    clock = Clock(plan["fps"])
    dump(folder / "timeline.json", plan)
    blocks = []
    for card in plan["cards"]:
        text = card["text"]
        if card["who"]:
            text = card["who"] + "　" + text
        blocks.append(
            f"{card['line']}\n{clock.srt(card['start'])} --> {clock.srt(card['end'])}\n{text}\n"
        )
    (folder / "captions.srt").write_text("\n".join(blocks), encoding="utf-8")


# Pass an absolute zero-based frame index. The movie endpoint is out of range.
def shot_for(plan, f):
    if not 0 <= f < plan["frames"]:
        raise IndexError(f)
    return next(s for s in reversed(plan["shots"]) if f >= s["start"])


def preroll(plan, start):
    """A partial dissolve reads the preceding shot's final frame, even mid-transition."""
    s = shot_for(plan, start)
    return s["start"] - 1 if start < s["start"] + s["fade_frames"] else None
