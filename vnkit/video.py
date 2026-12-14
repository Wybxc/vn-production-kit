"""Encode RGB frames, inspect every video PTS, and replace picture without touching AAC."""

import json
import re
import subprocess as sp
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from .clock import RATE, Clock
from .files import new_output


def probe(file):
    return json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_chapters",
                "-show_format",
                "-of",
                "json",
                str(Path(file).resolve()),
            ]
        )
    )


def packets(file, selector):
    return sp.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            selector,
            "-show_entries",
            "packet=pts,duration",
            "-of",
            "csv=p=0",
            str(Path(file).resolve()),
        ]
    )


def audio_hash(file):
    data = sp.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(Path(file).resolve()),
            "-map",
            "0:a",
            "-c",
            "copy",
            "-f",
            "streamhash",
            "-hash",
            "sha256",
            "-",
        ],
        text=True,
    )
    # ffmpeg's streamhash format v1 uses SHA256=..., v2 uses a size and a digest.
    result = []
    for row in data.splitlines():
        if not row or row.startswith("#"):
            continue
        match = re.search(r"([a-fA-F0-9]{64})\s*$", row)
        if not match:
            raise ValueError("Unexpected streamhash output")
        result.append(match[1].lower())
    return result


def streams(file):
    info = probe(file)
    v = [x for x in info["streams"] if x["codec_type"] == "video"]
    a = [x for x in info["streams"] if x["codec_type"] == "audio"]
    if len(v) != 1:
        raise ValueError("Expected exactly one video stream")
    return v[0], a


# Check presentation order, since a stream with B-frames can be stored out of order.
# The expected first PTS is zero and no point on the grid may be missing.
def verify_grid(file, video, fps, frames):
    step = 1 / (fps * Fraction(video["time_base"]))
    if step.denominator != 1 or int(video["nb_frames"]) != frames:
        raise ValueError("Non-integral tick step or wrong frame count")
    pts = sorted(
        int(row.partition(b",")[0]) for row in packets(file, "v:0").splitlines() if row
    )
    if len(pts) != frames or any(pts[i] != i * int(step) for i in range(frames)):
        raise ValueError("Missing, duplicated or displaced video timestamp")
    if video.get("start_pts") != 0 or int(video["duration_ts"]) != frames * step:
        raise ValueError("Unexpected picture duration")


# CLI: vnkit check build/demo/film.mp4 --timeline build/demo/timeline.json
# Omit --timeline for a one-track score video. Audio hashes cover compressed packets.
def check(file, plan=None):
    video, audio = streams(file)
    if not audio or video["codec_name"] != "h264" or video["pix_fmt"] != "yuv420p":
        raise ValueError("Expected H.264/YUV420p and at least one audio track")
    fps = Clock(video["avg_frame_rate"]).fps
    frames = int(video["nb_frames"])
    size = [video["width"], video["height"]]
    if plan is not None:
        if (Clock(plan["fps"]).fps, plan["frames"], plan["size"]) != (fps, frames, size):
            raise ValueError("Video differs from the timeline")
        if len(audio) != 2 or video.get("color_space") != "bt709":
            raise ValueError("Expected two tracks and BT.709")
        if [v["disposition"]["default"] for v in audio] != [1, 0]:
            raise ValueError("Unexpected audio track selection")
    verify_grid(file, video, fps, frames)
    length = Clock(fps).sample(frames)
    samples = []
    for stream in audio:
        n = Fraction(stream["time_base"]) * stream["duration_ts"] * RATE
        if (
            stream["codec_name"] != "aac"
            or int(stream["sample_rate"]) != RATE
            or stream["channels"] != 2
            or stream["start_pts"] != 0
            or abs(n - length) > 1
        ):
            raise ValueError(f"Unexpected audio format, start, or length ({n} vs {length})")
        samples.append(int(n))
    hashes = audio_hash(file)
    if len(hashes) != len(audio):
        raise ValueError("Missing audio hash")
    return dict(
        fps=str(fps), frames=frames, size=size, audio_samples=samples, aac_sha256=hashes
    )


def timescale(fps):
    return 90000 if 90000 % fps.numerator == 0 else fps.numerator


# Pass a closable RGB iterator and a directory containing both mixed WAVs.
# Do not use -shortest. A truncated recording should fail the duration check.
def encode(images, plan, folder):
    """Pipe RGB directly to x264. The stage directory is private until all checks pass."""
    fps = Clock(plan["fps"]).fps
    w, h = plan["size"]
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-n",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{w}x{h}",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
        "-i",
        str(folder / "mix.wav"),
        "-i",
        str(folder / "music-effects.wav"),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-map",
        "2:a",
        "-map_metadata",
        "-1",
        "-vf",
        "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
        "-c:v",
        "libx264",
        "-crf",
        "16",
        "-tune",
        "animation",
        "-preset",
        "medium",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
        "-c:a",
        "aac",
        "-b:a",
        "224k",
        "-ar",
        "48000",
        "-disposition:a:0",
        "default",
        "-disposition:a:1",
        "0",
        "-metadata:s:a:0",
        "handler_name=Full mix",
        "-metadata:s:a:1",
        "handler_name=Music and effects",
        "-video_track_timescale",
        str(timescale(fps)),
        "-movie_timescale",
        str(RATE),
        "-movflags",
        "+faststart",
        str(folder / "film.mp4"),
    ]
    count = 0
    with closing(images), sp.Popen(cmd, stdin=sp.PIPE) as encoder:
        try:
            for image in images:
                if image.size != (w, h) or image.mode != "RGB":
                    raise ValueError("RGB canvas mismatch")
                encoder.stdin.write(image.tobytes())
                count += 1
            encoder.stdin.close()
            if encoder.wait():
                raise sp.CalledProcessError(encoder.returncode, cmd)
        except BaseException:
            if encoder.poll() is None:
                encoder.kill()
            raise
    if count != plan["frames"]:
        raise ValueError("Frame count mismatch")


# CLI: vnkit replace master.mp4 corrected.mp4 out/revision.mp4
# The second file supplies only picture. Use matching size, rate and frame count.
def replace_picture(master, picture, output):
    """Only accept a compatible picture. Keep track metadata and compressed audio."""
    if Path(output).suffix.lower() != ".mp4":
        raise ValueError("Output must be .mp4")
    original = check(master)
    v, a = streams(master)
    p, _ = streams(picture)
    if any(
        v.get(k) != p.get(k)
        for k in ("width", "height", "codec_name", "pix_fmt", "color_space", "avg_frame_rate")
    ):
        raise ValueError("Picture format differs")
    fps = Clock(original["fps"]).fps
    verify_grid(picture, p, fps, original["frames"])
    with new_output(output) as tmp:
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-n",
                "-i",
                str(Path(master).resolve()),
                "-i",
                str(Path(picture).resolve()),
                "-map",
                "1:v:0",
                "-map",
                "0:a",
                "-c",
                "copy",
                "-map_metadata",
                "0",
                "-map_chapters",
                "0",
                "-movie_timescale",
                str(RATE),
                "-video_track_timescale",
                str(timescale(fps)),
                "-movflags",
                "+faststart",
                str(tmp),
            ],
            check=True,
        )
        result = check(tmp)
        if result != original:
            raise ValueError("Audio hash or timing changed")
        _, b = streams(tmp)
        for i, (left, right) in enumerate(zip(a, b, strict=True)):
            if any(left.get(k) != right.get(k) for k in ("tags", "time_base", "disposition")):
                raise ValueError("Audio metadata changed")
            if packets(master, f"a:{i}") != packets(tmp, f"a:{i}"):
                raise ValueError("An audio packet was moved or resized")
    return result
