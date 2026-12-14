"""Render ordered score chapters, cache silent H.264 and attach one continuous soundtrack."""

import hashlib
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import soundfile as sf

from .clock import RATE, Clock
from .files import asset, digest, dump, load, new_output, only
from .video import check, probe, timescale


# Each track points to a sync.txt next to 00.png, 00h.png, 01.png, 01h.png, etc.
# Supply a single stereo album that covers exactly the combined frame count.
def collection(config):
    config = Path(config).resolve()
    root = config.parent
    settings = load(config)
    only(settings, "audio tracks", "score")
    if not isinstance(settings.get("tracks"), list) or not settings["tracks"]:
        raise ValueError("No tracks")
    sections = []
    base = None
    total = 0
    for entry in settings["tracks"]:
        only(entry, "title sync", "track")
        title = entry.get("title")
        if not isinstance(title, str) or not title.strip() or any(ord(c) < 32 for c in title):
            raise ValueError("Need single-line chapter titles")
        sync = asset(root, entry["sync"])
        if sync.name != "sync.txt":
            raise ValueError("Expected sync.txt")
        with sync.open(encoding="utf-8") as f:
            w, h, fps, frames, count = map(int, f.readline().split())
        if not 1 <= count <= 50000 or not count <= frames <= 10000000:
            raise ValueError("Invalid score duration or page count")
        if base is None:
            base = (w, h, fps)
        if (w, h, fps) != base:
            raise ValueError("All tracks need matching canvas and fps")
        files = [sync]
        for i in range(count):
            for suffix in (".png", "h.png"):
                path = sync.parent / f"{i:02d}{suffix}"
                files.append(asset(root, str(path.relative_to(root))))
        sections.append(dict(title=title, files=files, start=total, frames=frames))
        total += frames
    clock = Clock(base[2])
    audio = asset(root, settings["audio"])
    info = sf.info(audio)
    if info.channels != 2 or info.samplerate != RATE or info.frames != clock.sample(total):
        raise ValueError(f"Album must be stereo at {RATE} Hz, {clock.sample(total)} samples")
    return sections, clock, audio, total


# Compute chapter boundaries from absolute frames to avoid cumulative rounding.
def metadata(sections, clock):
    text = [";FFMETADATA1"]
    for row in sections:
        title = "".join(("\\" if c in "\\=;#" else "") + c for c in row["title"])
        a = row["start"]
        text += [
            "[CHAPTER]",
            f"TIMEBASE=1/{RATE}",
            f"START={clock.sample(a)}",
            f"END={clock.sample(a + row['frames'])}",
            "title=" + title,
        ]
    return "\n".join(text) + "\n"


# CLI: vnkit recital score/album.json build/concert --cache build/score-cache
# A valid cache entry contains only silent picture. Audio and chapter names may
# change without invalidating the expensive page render.
def recital(config, output, executable, jobs=2, cache=None):
    sections, clock, audio, total = collection(config)
    if not 1 <= jobs <= 8:
        raise ValueError("Choose 1..8 parallel score jobs")
    exe = Path(executable).resolve()
    base = digest(exe) + ":threads2:qp15:"
    with new_output(output, directory=True) as out, TemporaryDirectory(dir=out) as folder:
        work = Path(folder)
        store = Path(cache).resolve() if cache else work
        if store.is_relative_to(Path(output).resolve()):
            raise ValueError("Keep the cache outside the output")
        store.mkdir(parents=True, exist_ok=True)
        keys = [
            hashlib.sha256(
                (base + "".join(digest(p) for p in row["files"])).encode()
            ).hexdigest()
            for row in sections
        ]
        unique = dict(zip(keys, sections, strict=True))

        def build(key):
            src = unique[key]["files"][0].parent
            item = store / key
            stream = item / "page.h264"
            if item.exists():
                if (item / "sha256").read_text().strip() != digest(stream):
                    raise ValueError(f"Damaged score cache: {key}")
                return True
            with new_output(item, directory=True) as temp:
                dest = temp / "page.h264"
                subprocess.run([str(exe), str(src), str(dest), "2", "15"], check=True)
                (temp / "sha256").write_text(digest(dest) + "\n")
            return False

        # Identical sections share a key. Submit each once, then join in album order.
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            hits = sum(pool.map(build, unique))
        with (work / "master.h264").open("wb") as target:
            for key in keys:
                with (store / key / "page.h264").open("rb") as f:
                    shutil.copyfileobj(f, target)
        (work / "chapters.txt").write_text(metadata(sections, clock), encoding="utf-8")
        album = out / "album.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-n",
                "-v",
                "error",
                "-r",
                str(clock.fps),
                "-f",
                "h264",
                "-i",
                str(work / "master.h264"),
                "-i",
                str(audio),
                "-f",
                "ffmetadata",
                "-i",
                str(work / "chapters.txt"),
                "-map",
                "0:v",
                "-map",
                "1:a:0",
                "-map_metadata",
                "2",
                "-map_chapters",
                "2",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "256k",
                "-movie_timescale",
                str(RATE),
                "-video_track_timescale",
                str(timescale(clock.fps)),
                "-movflags",
                "+faststart",
                str(album),
            ],
            check=True,
        )
        report = check(album)
        if report["frames"] != total or report["fps"] != str(clock.fps):
            raise ValueError("Recital clock mismatch")
        chapters = probe(album)["chapters"]
        summary = []
        for row, chapter in zip(sections, chapters, strict=True):
            a = row["start"]
            b = a + row["frames"]
            if chapter["tags"]["title"] != row["title"] or any(
                abs(Fraction(chapter[k + "_time"]) - t / clock.fps) > Fraction(1, 1000)
                for k, t in (("start", a), ("end", b))
            ):
                raise ValueError("Bad chapter timing or title")
            summary.append(dict(title=row["title"], start=clock.srt(a), end=clock.srt(b)))
        report.update(chapters=summary, cache_hits=hits)
        dump(out / "report.json", report)
    return report
