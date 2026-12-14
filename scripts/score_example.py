"""Generate two tiny score plates and a matching two-part tone for testing the renderer."""

import argparse
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

from vnkit.clock import RATE
from vnkit.files import dump, new_output


# Run `python "$KIT/scripts/score_example.py" build/pages` after installing vnkit.
# Use `vnkit recital build/pages/album.json build/concert` after `make -C "$KIT" score`.
def create(out):
    tracks = []
    audio = []
    for j, title in enumerate(("01   Lanterns", "02   Echo")):
        root = out / f"song-{j + 1}"
        root.mkdir()
        img = Image.new("L", (640, 360), 255)
        mask = Image.new("L", img.size, 255)
        page = ImageDraw.Draw(img)
        heads = ImageDraw.Draw(mask)
        page.text((320, 66), title, fill=0, anchor="mm", font=ImageFont.load_default(size=28))
        for y in range(150, 211, 15):
            page.line((55, y, 585, y), fill=0, width=1)
        # Header: width, height, integer fps, frame count, page count.
        # Page: zero-based number, first frame, exclusive end, note rectangle count.
        rows = ["640 360 30 60 1", "0 0 60 4"]
        for i, d in enumerate(([0, 2, 4, 5], [5, 4, 2, 0])[j]):
            x, y = 123 + 126 * i, 210 - round(d * 7.5)
            box = (x - 10, y - 7, x + 10, y + 7)
            page.ellipse(box, fill=0)
            page.line((x + 9, y, x + 9, y - 47), fill=0, width=2)
            heads.ellipse(box, fill=0)
            rows.append(f"{15 * i} {15 * (i + 1)} " + " ".join(map(str, box)))
            t = np.arange(RATE // 2) / RATE
            f = 329.62756 * 2 ** ([0, 0, 3, 0, 7, 8][d] / 12)
            audio.append(0.17 * np.sin(2 * np.pi * t * f) * np.sin(2 * np.pi * t) ** 2)
        # Append one cursor record per frame: center x, top, bottom, width in pixels.
        rows.extend(f"{123 + 126 * f / 15} 120 237 13" for f in range(60))
        (root / "sync.txt").write_text("\n".join(rows) + "\n")
        img.save(root / "00.png")
        mask.save(root / "00h.png")
        tracks.append(dict(title=title, sync=f"song-{j + 1}/sync.txt"))
    sf.write(
        out / "album.wav",
        np.repeat(np.concatenate(audio)[:, None], 2, axis=1),
        RATE,
        subtype="PCM_24",
    )
    dump(out / "album.json", dict(audio="album.wav", tracks=tracks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with new_output(args.output, directory=True) as dest:
        create(dest)
