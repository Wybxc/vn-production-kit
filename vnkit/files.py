"""File boundaries used by the CLIs."""

import hashlib
import json
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path


def read_json(file):
    return Path(file).read_text(encoding="utf-8-sig")


def load(file):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError(f"Duplicate JSON key: {key}")
            out[key] = value
        return out

    return json.loads(read_json(file), object_pairs_hook=unique)


def dump(file, data):
    Path(file).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def only(mapping, allowed, what):
    if not isinstance(mapping, dict):
        raise ValueError(f"Expected a JSON object for {what}")
    extra = set(mapping) - set(allowed.split())
    if extra:
        raise ValueError(f"{what}: unknown option(s) {sorted(extra)}")


def digest(file):
    h = hashlib.sha256()
    with Path(file).open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


# Resolve asset names against the input manifest, never against the launch directory.
# Resolve symlinks before checking containment so a link cannot escape the project.
def asset(root, rel):
    if not isinstance(rel, str) or Path(rel).is_absolute():
        raise ValueError(f"Expected a project-relative file name, got {rel!r}")
    root = Path(root).resolve()
    file = (root / rel).resolve()
    if not file.is_relative_to(root) or not file.is_file():
        raise ValueError(f"Missing asset or path outside project: {rel}")
    return file


# Usage: with new_output('out/take.wav') as tmp: write_the_wave(tmp)
# Write all files under tmp for directory=True. Exceptions discard only the stage.
@contextmanager
def new_output(destination, directory=False):
    """Stage on the same volume. Never truncate an unrelated file on failure."""
    dest = Path(destination).absolute()
    if os.path.lexists(dest):
        raise FileExistsError(f"{dest} already exists, choose a fresh output")
    dest.parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=".vnkit-", dir=dest.parent))
    stage = folder / dest.name
    try:
        if directory:
            stage.mkdir()
        yield stage
        if os.path.lexists(dest):
            raise FileExistsError(dest)
        if directory:
            stage.rename(dest)
        else:
            if not stage.is_file() or not stage.stat().st_size:
                raise ValueError("Empty output")
            os.link(stage, dest)
    finally:
        shutil.rmtree(folder)
