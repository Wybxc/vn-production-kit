"""One absolute clock, half-open intervals. Never add rounded per-frame lengths."""

from dataclasses import dataclass
from fractions import Fraction

# Use Clock('30000/1001') for NTSC video. Passing 29.97 requests a different rate.
# An audio sample here means one point in time across all channels.
RATE = 48_000


@dataclass(frozen=True)
class Clock:
    fps: Fraction | str | int = 30

    def __post_init__(self):
        try:
            fps = Fraction(str(self.fps))
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError("Invalid frame rate. Try 30 or 30000/1001") from exc
        if not 1 <= fps <= 240 or fps.numerator > 10**6:
            raise ValueError("Use a frame rate from 1 to 240, e.g. 30 or 30000/1001")
        object.__setattr__(self, "fps", fps)

    # For frames [a, b), slice PCM as audio[clock.sample(a):clock.sample(b)].
    # At fractional rates, neighboring frame intervals may differ by one sample.
    def sample(self, frame: int) -> int:
        return round(frame * RATE / self.fps)

    # Use frame() for the nearest cut. Use cover() to keep the final spoken sample.
    def frame(self, sample: int) -> int:
        return round(sample * self.fps / RATE)

    def cover(self, end_sample: int) -> int:
        """First frame boundary at or beyond an exclusive sample end."""
        f = self.frame(end_sample)
        return f if self.sample(f) >= end_sample else f + 1

    def frames(self, seconds: float) -> int:
        return round(Fraction(str(seconds)) * self.fps)

    def srt(self, frame: int) -> str:
        sec, ms = divmod(round(frame * 1000 / self.fps), 1000)
        mins, sec = divmod(sec, 60)
        hrs, mins = divmod(mins, 60)
        return f"{hrs:02}:{mins:02}:{sec:02},{ms:03}"
