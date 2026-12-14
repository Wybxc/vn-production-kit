"""CPU preview compositor and a binary pipe to the macOS Metal backend."""

import struct
import subprocess
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .captions import Card, fonts
from .clock import Clock
from .files import asset, load, only
from .timeline import preroll, shot_for

SHADER = Path(__file__).with_name("shaders") / "stage.metal"


# For a Hald CLUT of level 8, flatten 64 samples per axis with red varying fastest.
# Specify its 512 x 512 RGB image in project.lut. Omit lut for pre-graded artwork.
def load_lut(root, project):
    if "lut" not in project:
        return None
    with Image.open(asset(root, project["lut"])) as src:
        if src.size != (512, 512):
            raise ValueError("Expected a 512x512 Hald 8 lookup image")
        return src.convert("RGB")


def planes(path, size, alpha):
    if path is None:
        return Image.new("RGBA", size)
    with Image.open(path) as im:
        if alpha and im.width * size[1] != im.height * size[0]:
            raise ValueError(f"Foreground aspect ratio differs from canvas: {path.name}")
        return ImageOps.fit(
            im.convert("RGBA" if alpha else "RGB"), size, method=Image.Resampling.LANCZOS
        )


# Use shot.sequence = 'actor/index.json' instead of layer for animation.
# Image paths inside the manifest are relative to that manifest, including frame 0.
def animation(root, shot, clock):
    path = asset(root, shot["sequence"])
    manifest = load(path)
    only(manifest, "frames fps", "sequence")
    files = manifest.get("frames")
    if not isinstance(files, list) or len(files) != shot["end"] - shot["start"]:
        raise ValueError("An image sequence needs one image per shot frame, including pauses")
    if Clock(manifest.get("fps", 0)) != clock:
        raise ValueError("Image sequence fps differs")
    if not all(isinstance(file, str) and not Path(file).is_absolute() for file in files):
        raise ValueError("Use relative image paths in the sequence manifest")
    return [asset(root, str(path.parent.relative_to(root) / file)) for file in files]


def zoomed(image, zoom):
    if zoom == 1:
        return image
    w, h = image.size
    dx = w * 0.5 * (1 - 1 / zoom)
    dy = h * 0.5 * (1 - 1 / zoom)
    return image.transform(
        (w, h), Image.Transform.EXTENT, (dx, dy, w - dx, h - dy), Image.Resampling.BILINEAR
    )


class Weather:
    """A portable preview of the four parallax layers in stage.metal."""

    def __init__(self, size):
        rng = np.random.default_rng(453)
        self.layers = []
        self.scale = size[1] / 1080
        for gap, speed, wind, radius, opacity in (
            (46, 39, 26, 2.9, 0.73),
            (79, 67, 43, 5.1, 0.67),
            (135, 114, 85, 8, 0.48),
            (246, 145, 90, 17, 0.26),
        ):
            n = round((size[0] + 64) * (size[1] + 64) / (self.scale * gap) ** 2)
            self.layers.append((rng.random((n, 4)), speed, wind, radius, opacity))

    def render(self, background, t, strength):
        mask = Image.new("L", background.size)
        draw = ImageDraw.Draw(mask)
        w, h = background.size
        for seed, speed, wind, radius, opacity in self.layers:
            x, y, r, a = seed.T
            x = (x * (w + 32) + self.scale * (9 * np.sin(t * 1.9 + a * 6.28) - t * wind)) % (
                w + 32
            ) - 16
            y = (y * (h + 32) + self.scale * (5 * np.cos(t * 1.3 + r * 6.28) + t * speed)) % (
                h + 32
            ) - 16
            r = np.maximum(0.45, radius * self.scale * (0.35 + 0.85 * r) * 0.65)
            level = (255 * strength * opacity * (0.27 + 0.73 * a)).astype(int)
            for cx, cy, rad, alpha in zip(x, y, r, level, strict=True):
                draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=int(alpha))
        return Image.composite(
            Image.new("RGB", (w, h), (227, 242, 255)),
            background,
            mask.filter(ImageFilter.GaussianBlur(max(0.45, self.scale * 1.25))),
        )


# The CPU path shares the camera and edit clock. Its particle and rim models are
# approximations, so compare geometry and timing rather than pixel hashes.
class CPU:
    def __init__(self, size, lut):
        self.weather = Weather(size)
        self.grade = None
        if lut is not None:
            self.grade = ImageFilter.Color3DLUT(
                64, (np.asarray(lut, dtype=np.float32) / 255).reshape(-1, 3)
            )

    def draw(self, bg, fg, t, zoom, snow, light):
        frame = zoomed(bg, zoom)
        if snow:
            frame = self.weather.render(frame, t, snow)
        if fg is not None:
            layer = zoomed(fg, zoom)
            alpha = layer.getchannel("A")
            if light:
                # A soft highlight confined to the inside of the matte.
                dist = max(1, round(layer.height * 0.016))
                coverage = ImageChops.offset(alpha, -dist, dist)
                coverage.paste(alpha.crop((0, 0, layer.width, dist)), (0, 0))
                coverage.paste(
                    alpha.crop((layer.width - dist, 0, layer.width, layer.height)),
                    (layer.width - dist, 0),
                )
                rim = ImageChops.subtract(
                    alpha, coverage.filter(ImageFilter.GaussianBlur(dist * 0.56))
                )
                layer = Image.composite(
                    Image.new("RGB", frame.size, (247, 237, 224)),
                    layer.convert("RGB"),
                    rim.point(lambda v: round(v * light * 0.45)),
                )
            # Avoid changing the source image on unzoomed frames.
            frame = frame.copy()
            frame.paste(layer, (0, 0), alpha)
        return frame.filter(self.grade) if self.grade else frame


# Build with `make -C "$KIT" metal`, then pass --metal "$KIT/build/stage" to demo, build or still.
# Do not mutate a cached source image. A new object signals a texture upload.
class Metal:
    def __init__(self, process, size, lut):
        self.proc = process
        self.size = size
        self.lut = lut
        self.first = True
        self.bg = self.fg = None

    def draw(self, bg, fg, t, zoom, snow, light):
        replace_bg = self.first or self.bg is not bg
        replace_fg = self.first or self.fg is not fg
        pipe = self.proc.stdin
        # Match Params in native/stage.mm and shaders/stage.metal. The first header
        # can be followed by a LUT. Updated planes always follow in background-first order.
        pipe.write(
            struct.pack(
                "<8f", t, zoom, snow, light, replace_bg, replace_fg, self.lut is not None, 0
            )
        )
        if self.first and self.lut is not None:
            pipe.write(self.lut.convert("RGBA").tobytes())
        if replace_bg:
            pipe.write(bg.convert("RGBA").tobytes())
        if replace_fg:
            if fg is None:
                pipe.write(bytes(self.size[0] * self.size[1] * 4))
            else:
                pipe.write(fg.convert("RGBa").tobytes())
        pipe.flush()
        count = self.size[0] * self.size[1] * 4
        data = self.proc.stdout.read(count)
        if len(data) != count:
            raise RuntimeError("Short output from Metal compositor")
        self.first = False
        self.bg, self.fg = bg, fg
        return Image.frombytes("RGBA", self.size, data).convert("RGB")


@contextmanager
def backend(size, lut, metal=None):
    if not metal:
        yield CPU(size, lut)
        return
    cmd = [str(Path(metal).resolve()), str(SHADER), *map(str, size)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            yield Metal(child, size, lut)
            child.stdin.close()
            child.stdout.close()
            rc = child.wait()
            if rc:
                raise subprocess.CalledProcessError(rc, cmd)
        except BaseException:
            if child.poll() is None:
                child.kill()
            raise


# For a cut preview, call render(root, project, plan, start=40, end=50).
# Close the iterator if you stop early so the persistent GPU process can exit.
def render(root, project, plan, metal=None, start=0, end=None):
    """Yield RGB frames, including deterministic seeks into a dissolve."""
    root = Path(root).resolve()
    end = plan["frames"] if end is None else end
    if not 0 <= start < end <= plan["frames"]:
        raise ValueError("Bad frame range")
    size = tuple(plan["size"])
    clock = Clock(plan["fps"])
    faces = fonts(root, project, plan)
    load_plane = lru_cache(maxsize=3)(planes)
    cards = plan["cards"]
    k = next(i for i, c in enumerate(cards) if c["end"] > start)
    title = None
    previous = None
    held = None
    current = None
    with backend(size, load_lut(root, project), metal) as device:

        def draw(f):
            nonlocal current, bg, fg, seq
            if current is None or f >= current["end"]:
                current = shot_for(plan, f)
                bg = load_plane(asset(root, current["background"]), size, False)
                fg = (
                    load_plane(asset(root, current["layer"]), size, True)
                    if "layer" in current
                    else None
                )
                seq = animation(root, current, clock) if "sequence" in current else None
            index = f - current["start"]
            ratio = index / max(1, current["end"] - current["start"] - 1)
            ratio = ratio * ratio * (3 - 2 * ratio)
            z0, z1 = current.get("zoom", (1, 1))
            layer = fg if seq is None else planes(seq[index], size, True)
            return device.draw(
                bg,
                layer,
                float(f / clock.fps),
                z0 + ratio * (z1 - z0),
                current.get("snow", 0),
                current.get("light", 0),
            )

        bg = fg = seq = None
        warm = preroll(plan, start)
        if warm is not None:
            previous = draw(warm)
        for f in range(start, end):
            image = draw(f)
            j = f - current["start"]
            if j < current["fade_frames"]:
                if held is None or j == 0:
                    held = previous
                u = (j + 1) / current["fade_frames"]
                image = Image.blend(held, image, u * u * (3 - 2 * u))
            else:
                held = None
            previous = image
            if f >= cards[k]["end"]:
                k += 1
                title = None
            if f >= cards[k]["start"]:
                if title is None:
                    title = Card(cards[k], size, faces, project.get("colors", {}), clock)
                image = title.apply(image, f)
            yield image
