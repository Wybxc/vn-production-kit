"""Extract the largest outer silhouette of an RGBA file as editable Bezier nodes."""

import argparse
import subprocess
from pathlib import Path

from PIL import Image


# Example: python "$KIT/scripts/outline.py" art.png build/backing.svg --radius 12 --sigma 3
# Use a .json destination for editable node handles. radius and sigma are pixels.
# Only the largest external silhouette is fitted. The source image stays intact.
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--radius", type=float, default=9.0)
    parser.add_argument("--sigma", type=float, default=2.0)
    parser.add_argument("--level", type=int, default=120)
    args = parser.parse_args()
    fmt = args.out.suffix.lower()[1:]
    if fmt not in ("json", "svg"):
        parser.error("Choose .svg or .json")
    with Image.open(args.image) as src:
        if "A" not in src.getbands() and "transparency" not in src.info:
            parser.error("Input needs alpha")
        a = src.convert("RGBA").getchannel("A")
    cmd = [
        "node",
        str(Path(__file__).with_suffix(".cjs")),
        *map(str, a.size),
        str(args.radius),
        str(args.sigma),
        str(args.level),
        fmt,
    ]
    data = subprocess.check_output(cmd, input=a.tobytes())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("xb") as dest:
        dest.write(data)


if __name__ == "__main__":
    main()
