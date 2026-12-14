"""Report backend prerequisites without loading project files or installing software."""

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path


def _query(binary, *args):
    if not shutil.which(binary):
        return ""
    try:
        result = subprocess.run(
            [binary, *args], capture_output=True, text=True, errors="replace", timeout=12
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def _binary(path):
    return path.is_file() and os.access(path, os.X_OK)


# Run vnkit doctor from the repository root to discover workers in build/.
# Set --device build/stage to ask a trusted macOS worker for the active GPU.
# Presence alone cannot guarantee access to audio units, model files or textures.
def diagnose(device=None):
    mac = sys.platform == "darwin"
    encoders = _query("ffmpeg", "-hide_banner", "-encoders")
    muxers = _query("ffmpeg", "-hide_banner", "-muxers")
    video = {
        "libx264": bool(re.search(r"\blibx264\b", encoders)),
        "aac": bool(re.search(r"\baac\b", encoders)),
        "streamhash": bool(re.search(r"\bstreamhash\b", muxers)),
        "ffprobe": bool(_query("ffprobe", "-version")),
    }
    node = _query("node", "--version").strip()
    major = re.match(r"v?(\d+)", node)
    scorelibs = _query("pkg-config", "--modversion", "libpng", "x264").splitlines()
    report = {
        "platform": platform.system(),
        "system_version": platform.mac_ver()[0] if mac else platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "ffmpeg": video,
        "cpu_movie": all(video.values()),
        "node": node or None,
        "node_20_plus": major is not None and int(major[1]) >= 20,
        "little_endian": sys.byteorder == "little",
        "fluidsynth_on_path": bool(shutil.which("fluidsynth")),
        "score_build": bool(
            len(scorelibs) == 2
            and shutil.which(os.environ.get("CXX", "c++"))
            and shutil.which("make")
        ),
        "apple_build_tools": bool(
            mac and _query("xcrun", "--find", "clang++") and shutil.which("make")
        ),
        "workers": {
            key: _binary(Path("build") / key) for key in ("stage", "mesh", "score", "sampler")
        },
        "metal_device": "not queried",
    }
    if device is not None:
        if mac:
            report["metal_device"] = (
                _query(str(Path(device).resolve()), "--device").strip() or "unavailable"
            )
        else:
            report["metal_device"] = "requires macOS"
    return report
