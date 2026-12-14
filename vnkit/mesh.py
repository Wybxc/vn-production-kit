"""Stream a baked performance through Metal and publish transparent PNG frames."""

import struct
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from .clock import Clock
from .files import dump, load, new_output

SHADER = Path(__file__).with_name("shaders") / "mesh.metal"


# Provide textures in the model's numeric atlas order. Mesh indices are local to
# one drawable. The native uploader rebases them into one shared index buffer.
def validate(source, textures):
    data = load(source / "mesh.json")
    meshes = data["meshes"]
    count = len(meshes)
    vertices = data["vertices"]
    Clock(data["fps"])
    if data["schema"] != 1 or not 1 <= count <= 50000 or not 1 <= vertices <= 3000000:
        raise ValueError("Invalid mesh header")
    n = data["frames"]
    stride = data["stride"]
    if (
        type(n) is not int
        or not 1 <= n <= 10000000
        or stride != vertices * 2 + 6 * count
        or (source / "geometry.f32").stat().st_size != 4 * n * stride
    ):
        raise ValueError("Wrong geometry length")
    if not 1 <= len(textures) <= 32:
        raise ValueError("Expected 1..32 textures")
    first = 0
    masks = set()
    total_indices = 0
    for m in meshes:
        size = len(m["uv"]) // 2
        if (
            len(m["uv"]) % 2
            or not np.isfinite(m["uv"]).all()
            or m["first"] != first
            or len(m["ix"]) % 3
            or not 0 <= m["tex"] < len(textures)
            or not 0 <= m["flags"] <= 255
            or m["flags"] & 3 == 3
            or any(type(j) is not int or not 0 <= j < size for j in m["ix"])
            or any(type(i) is not int or not 0 <= i < count for i in m["masks"])
        ):
            raise ValueError("Invalid mesh indices, UV, flag or texture")
        if m["masks"]:
            masks.add(tuple(sorted(m["masks"])))
        first += size
        total_indices += len(m["ix"])
    if first != vertices or len(masks) > 64 or not 0 < total_indices <= 24000000:
        raise ValueError("Check geometry or mask capacity")
    return data


# For a close-up pass (center_x, center_y, visible_height) in model units.
# Omit the view to fit the first frame. Re-fitting every frame causes camera jitter.
def projection(points, width, height, view):
    """Keep one fixed camera for the whole take. Coordinates are y-up in the model."""
    if view is None:
        lo = points.min(axis=0)
        hi = points.max(axis=0)
        cx, cy = (lo + hi) * 0.5
        extent = max(hi[1] - lo[1], (hi[0] - lo[0]) * height / width) * 1.06
    else:
        cx, cy, extent = view
    if not np.isfinite([cx, cy, extent]).all() or extent <= 1e-6:
        raise ValueError("Bad model view")
    sx = height / (width * extent)
    sy = -1 / extent
    return sx, sy, 0.5 - cx * sx, 0.5 - cy * sy


# The binary header is four little-endian uint32s and four float32s.
# Send static texture, UV and triangle data once, then send only the changing poses.
def upload(pipe, data, transform, textures):
    pipe.write(
        struct.pack(
            "<4I4f",
            data["frames"],
            data["vertices"],
            len(data["meshes"]),
            len(textures),
            *transform,
        )
    )
    for path in textures:
        with Image.open(path) as src:
            if max(src.size) > 8192:
                raise ValueError("Texture exceeds 8192")
            pipe.write(struct.pack("<2I", *src.size))
            pipe.write(src.convert("RGBA").convert("RGBa").tobytes())
    for m in data["meshes"]:
        pipe.write(
            struct.pack(
                "<5I", len(m["uv"]) // 2, m["tex"], m["flags"], len(m["ix"]), len(m["masks"])
            )
        )
        for k, kind in (("uv", "<f4"), ("ix", "<u4"), ("masks", "<u4")):
            pipe.write(np.asarray(m[k], dtype=kind).tobytes())


# CLI: vnkit mesh build/pose build/actor local/0.png local/1.png --size 1280 720
# Use the generated index.json as a shot's sequence field. Set shot duration first.
def raster(source, output, textures, exe, size=(1920, 1080), view=None):
    source = Path(source)
    w, h = size
    if not (1 <= w <= 8192 and 1 <= h <= 8192):
        raise ValueError("Bad image size")
    data = validate(source, textures)
    stride = 4 * data["stride"]
    cmd = [str(Path(exe).resolve()), str(SHADER), str(w), str(h)]
    with (
        new_output(output, directory=True) as out,
        (source / "geometry.f32").open("rb") as motion,
    ):
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            paths = []
            try:
                for f in range(data["frames"]):
                    frame = motion.read(stride)
                    values = np.frombuffer(frame, dtype="<f4")
                    if len(frame) != stride or not np.isfinite(values).all():
                        raise ValueError("Bad geometry frame")
                    if f == 0:
                        points = values[: 2 * data["vertices"]].reshape(-1, 2)
                        upload(child.stdin, data, projection(points, w, h, view), textures)
                    child.stdin.write(frame)
                    child.stdin.flush()
                    raw = child.stdout.read(w * h * 4)
                    if len(raw) != w * h * 4:
                        raise ValueError("Missing rasterized frame")
                    name = f"{f:07d}.png"
                    # Metal blends premultiplied RGB. Convert to straight alpha before writing PNG.
                    image = Image.frombytes("RGBa", (w, h), raw).convert("RGBA")
                    image.save(out / name, compress_level=2)
                    paths.append(name)
                child.stdin.close()
                if child.wait():
                    raise subprocess.CalledProcessError(child.returncode, cmd)
            except BaseException:
                if child.poll() is None:
                    child.kill()
                raise
        dump(out / "index.json", dict(fps=data["fps"], frames=paths))
    return dict(frames=len(paths), size=size)
