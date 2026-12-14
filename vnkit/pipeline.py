"""Public build steps. Keep source material separate from derived output."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from PIL import Image

from . import __version__
from .audio import mix, validate_bed, write_mouth
from .captions import Card, fonts
from .clock import Clock
from .files import asset, digest, dump, load, new_output
from .stage import animation, load_lut, render
from .timeline import compile_project, write_plan
from .video import check, encode


# Call this once before an expensive render. The returned paths stay local.
# The report only stores a combined digest, so moving the source tree is safe.
def inspect_project(config):
    """Check the entire project, including render dependencies, before opening an encoder."""
    config = Path(config).resolve()
    root = config.parent
    project = load(config)
    plan = compile_project(config)
    clock = Clock(plan["fps"])
    validate_bed(root, project, plan)
    faces = fonts(root, project, plan)
    for c in plan["cards"]:
        try:
            Card(c, tuple(plan["size"]), faces, project.get("colors", {}), clock)
        except ValueError as exc:
            raise ValueError(f"Card {c['line']}: {exc}") from exc
    load_lut(root, project)
    deps = {config, asset(root, project.get("script", "script.md"))}
    deps.update(asset(root, project[k]) for k in ("music", "font", "lut") if k in project)
    deps.update(
        asset(root, v["voice"]) for v in project.get("takes", {}).values() if "voice" in v
    )
    deps.update(asset(root, v["path"]) for v in project.get("effects", []) if "path" in v)
    w, h = plan["size"]
    for shot in plan["shots"]:
        bg = asset(root, shot["background"])
        deps.add(bg)
        with Image.open(bg) as im:
            im.verify()
        layers = set()
        if "layer" in shot:
            layers.add(asset(root, shot["layer"]))
        if "sequence" in shot:
            deps.add(asset(root, shot["sequence"]))
            layers.update(animation(root, shot, clock))
        for path in layers:
            with Image.open(path) as im:
                if im.width * h != im.height * w:
                    raise ValueError(f"Bad foreground aspect ratio: {path}")
                im.verify()
        deps.update(layers)
    return root, project, plan, deps


def fingerprint(root, deps):
    """A path and its content digest constitute one input. Moving the project is harmless."""
    table = {p.relative_to(root).as_posix(): digest(p) for p in sorted(deps)}
    return hashlib.sha256(json.dumps(table, sort_keys=True).encode()).hexdigest()


# CLI: vnkit plan source/project.json build/edit
# Use timeline.json to size shot sequences and mouth.json to drive the model.
def plan_only(config, output):
    root, project, plan, _ = inspect_project(config)
    with new_output(output, directory=True) as out:
        write_plan(plan, out)
        write_mouth(root, plan, out / "mouth.json")
    return dict(frames=plan["frames"], samples=plan["samples"], cards=len(plan["cards"]))


# Internal entry point. The caller owns the temporary directory.
# Mouth analysis and mixing only read shared recordings. Join both before encoding.
def build_into(config, out, metal=None):
    root, project, plan, deps = inspect_project(config)
    key = fingerprint(root, deps)
    write_plan(plan, out)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(write_mouth, root, plan, out / "mouth.json")
        levels = mix(root, project, plan, out)
        future.result()
    encode(render(root, project, plan, metal), plan, out)
    report = check(out / "film.mp4", plan)
    if fingerprint(root, deps) != key:
        raise ValueError("An input changed during the render")
    report.update(
        backend="metal" if metal else "cpu", input_sha256=key, version=__version__, **levels
    )
    dump(out / "report.json", report)
    return report


# CLI: vnkit build source/project.json build/take --metal "$KIT/build/stage"
# Omit --metal for a portable CPU render. Each take needs a new destination.
def build(config, output, metal=None):
    with new_output(output, directory=True) as out:
        return build_into(config, out, metal)


def demo(output, metal=None):
    from .example import create

    with new_output(output, directory=True) as out:
        config = create(out / "source")
        return build_into(config, out, metal)


# CLI: vnkit still source/project.json build/check.png --frame 90
# The frame number is absolute. A dissolve automatically primes the previous plate.
def still(config, number, output, metal=None):
    root, project, plan, _ = inspect_project(config)
    with (
        new_output(output) as dest,
        closing(render(root, project, plan, metal, number, number + 1)) as frames,
    ):
        next(frames).save(dest, format="PNG")
