"""Rasterize a dialogue card once and reveal it by measured line widths."""

import re

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

from .files import asset


# Pass the actual FreeType font. A width in characters will mismeasure mixed scripts.
# If no legal two-line layout fits, split the source card rather than cropping the text.
def wrap(text, font, width):
    """Balance two lines. Try to preserve Chinese phrase boundaries and Latin words."""
    if font.getlength(text) <= width:
        return [text]
    best = []
    for i in range(1, len(text)):
        if text[i].isspace():
            continue
        if (
            text[i - 1].isascii()
            and text[i - 1].isalnum()
            and text[i].isascii()
            and text[i].isalnum()
        ):
            continue
        a, b = text[:i].rstrip(), text[i:].lstrip()
        if not a or not b or b[0] in "”，。！？…、）♪」—：；,.!?)]" or a[-1] in "「“（([":
            continue
        left, right = font.getlength(a), font.getlength(b)
        if max(left, right) > width:
            continue
        score = abs(left - right) * 0.3 + max(0, right - left) * 0.1
        if a[-1] not in "，、。？！」,.!?":
            score += width * 0.14
        if b[0] in "的着呢吗了地得们":
            score += width * 0.08
        best.append((score, a, b))
    if not best:
        raise ValueError("Card does not fit two lines. Split it or use a shorter text.")
    return list(min(best)[1:])


# Set project.font to a project-relative .ttf, .otf or .ttc for CJK text.
# Use the exact speaker string as the key in colors, with a #rrggbb value.
def fonts(root, project, plan):
    path = asset(root, project["font"]) if "font" in project else None
    if not path and any(not (c["who"] + c["text"]).isascii() for c in plan["cards"]):
        raise ValueError("Provide a local font covering non-ASCII text via the font field")
    for color in project.get("colors", {}).values():
        if not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color):
            raise ValueError("Speaker colors require #rrggbb")
    width, height = plan["size"]
    base = max(10, round(min(height / 22, width / 31)))

    def face(px):
        return ImageFont.truetype(str(path), px) if path else ImageFont.load_default(size=px)

    return face(base), face(max(9, round(base * 0.87)))


def shadow(im, radius):
    alpha = im.getchannel("A").filter(ImageFilter.GaussianBlur(radius))
    base = Image.new("RGBA", im.size, (3, 10, 30, 0))
    base.putalpha(alpha.point(lambda v: int(v * 0.82)))
    canvas = Image.new("RGBA", im.size)
    canvas.alpha_composite(base, dest=(0, max(1, round(radius * 0.6))))
    canvas.alpha_composite(im)
    return canvas


# Construct once per card. Call apply(rgb_frame, absolute_frame) only while active.
# Reveal positions are normalized over both rows so the second row starts on time.
class Card:
    def __init__(self, card, size, faces, colors, clock):
        w, h = size
        font, name = faces
        x = round(w * 0.085)
        maxwidth = w - 2 * x
        if name.getlength(card["who"]) > maxwidth:
            raise ValueError("Speaker name too long")
        self.duration = card["end"] - card["start"]
        self.start = card["start"]
        self.fade = max(1, min(clock.frames(0.15), self.duration // 5))
        self.reveal = max(
            1, min(round(self.duration * 0.57), clock.frames(0.16 + 0.032 * len(card["text"])))
        )
        # Only the lower strip needs to be composited.
        bottom_h = round(0.394 * h)
        self.origin = (0, h - bottom_h)
        gradient = Image.new("RGBA", (w, bottom_h), (9, 17, 35, 0))
        v = np.linspace(0, 1, bottom_h).clip(0, 1)
        alpha = (230 * (v * v * (3 - 2 * v)) ** 0.72).astype(np.uint8)
        gradient.putalpha(Image.fromarray(alpha[:, None]).resize(gradient.size))
        labels = Image.new("RGBA", gradient.size)
        draw = ImageDraw.Draw(labels)
        if card["who"]:
            color = ImageColor.getrgb(colors.get(card["who"], "#b9ebff"))
            y = round(bottom_h * 0.435)
            draw.text((x, y), card["who"], anchor="lm", font=name, fill=color)
            t = x + round(name.getlength(card["who"]) + w * 0.013)
            if t < w - x:
                draw.line(
                    (t, y, min(t + w * 0.07, w - x), y),
                    fill=(*color, 140),
                    width=max(1, w // 1050),
                )
        gradient.alpha_composite(shadow(labels, max(0.85, h / 280)))
        self.base = gradient
        self.rows = []
        lines = wrap(card["text"], font, maxwidth)
        widths = [max(1, font.getlength(line)) for line in lines]
        cum = 0.0
        for j, (line, length) in enumerate(zip(lines, widths, strict=True)):
            image = Image.new("RGBA", gradient.size)
            baseline = round(
                bottom_h * (0.631 + j * 0.186 if card["who"] else 0.554 + j * 0.186)
            )
            ImageDraw.Draw(image).text(
                (x, baseline), line, font=font, fill="#fffefa", anchor="lm"
            )
            image = shadow(image, max(0.8, h / 310))
            bounds = image.getbbox()
            if bounds:
                cut = image.crop(bounds)
                self.rows.append((cut, bounds[:2], cum / sum(widths), length / sum(widths)))
            cum += length

    def apply(self, frame, number):
        elapsed = number - self.start
        if not 0 <= elapsed < self.duration:
            return frame
        layer = self.base.copy()
        progress = min(1, (elapsed + 1) / self.reveal)
        for image, xy, begin, portion in self.rows:
            if progress <= begin:
                continue
            pos = (progress - begin) / portion
            if pos >= 1:
                layer.alpha_composite(image, xy)
            else:
                t = np.clip((pos - np.linspace(0, 1, image.width) + 0.04) / 0.04, 0, 1)
                t = t * t * (3 - 2 * t)
                title = image.copy()
                title.putalpha(
                    Image.fromarray((np.asarray(image.getchannel("A")) * t).astype(np.uint8))
                )
                layer.alpha_composite(title, xy)
        opacity = min(1, (elapsed + 1) / self.fade, (self.duration - elapsed) / self.fade)
        if opacity < 1:
            layer.putalpha(layer.getchannel("A").point(lambda v: round(v * opacity)))
        result = frame.copy()
        result.paste(layer, self.origin, layer)
        return result
