"""Extract a normalized performance curve or a split point from one mono take."""

import numpy as np
from scipy.ndimage import gaussian_filter1d

from .clock import Clock


def _mono(data):
    x = np.asarray(data, dtype=np.float64)
    if x.ndim != 1 or not len(x) or not np.isfinite(x).all():
        raise ValueError("Expected nonempty, finite mono samples")
    return x


DEFAULT_CLOCK = Clock()


# CLI: vnkit mouth mono.wav lips.json --speaker A --fps 30
# Python: first, values = mouth_curve(mono, Clock(30), start=4800)
# Place values[0] at frame first, even for a take starting partway through a frame.
# Use amount near 0.3 for a restrained performance. Omit inner speech from lip tracks.
def mouth_curve(data, clock=DEFAULT_CLOCK, start=0, amount=0.656):
    """Return (first global frame, float aperture per frame), no silent tail.

    Compare vowel-band and fricative energy in fixed 3200-sample windows.
    Keep the spectral bands unchanged at frame rates other than 30 Hz.
    """
    x = _mono(data)
    if start < 0 or int(start) != start or not 0 <= amount <= 1:
        raise ValueError("start must be a sample index and amount must be in [0,1]")
    first = clock.frame(start)
    if clock.sample(first) > start:
        first -= 1
    last = clock.cover(start + len(x))
    width = 3200
    shift = round(0.29 * 1600)
    # Two channels of energies, not two channels of sound. Bound window memory.
    energy = np.empty((last - first, 2), dtype=np.float64)
    pad = max(shift + start - clock.sample(first), width)
    padded = np.pad(x, (pad, width))
    basis = np.arange(width)[None, :] + pad - start - shift
    hann = np.hanning(width)
    for a in range(0, len(energy), 256):
        sub = energy[a : a + 256]
        ids = np.array([clock.sample(f) for f in range(first + a, first + a + len(sub))])
        windows = padded[ids[:, None] + basis]
        # At 48 kHz each bin spans 15 Hz. Emphasize 150–2730 Hz and reduce the
        # opening driven by higher-frequency consonants.
        power = abs(np.fft.rfft(windows * hann, axis=1)) ** 2
        sub[:, 0] = power[:, 10:182].sum(axis=1)
        sub[:, 1] = power[:, 182:480].sum(axis=1)
    vowel, high = energy.T
    z = 10 * np.log10(1e-9 + vowel / max(np.percentile(vowel, 91), 1e-5))
    frac = np.sqrt(vowel / (vowel + 0.95 * high + 1e-5))
    mouth = np.clip((z + 25) / 26, 0, 1) ** 1.15 * (0.36 + 0.64 * frac) * amount
    return first, gaussian_filter1d(mouth, 0.47 * float(clock.fps) / 30)


# CLI: vnkit pause mono.wav --near 0.6
# The argument is a fraction of the take. The return value is a sample index.
# Check the suggested pause by ear before using it as a subtitle boundary.
def split_point(data, expected=0.5):
    """Suggest a sample near an inter-clause pause. Caller decides whether to cut."""
    x = _mono(data)
    if not 0.1 <= expected <= 0.86:
        raise ValueError("Expected split must be in [.1,.86]")
    steps = len(x) // 480
    if steps < 10:
        raise ValueError("Need at least 100 ms for pause detection")
    power = gaussian_filter1d((x[: steps * 480].reshape(steps, 480) ** 2).mean(1), 3.3)
    if power.max() < 1e-12:
        raise ValueError("Cannot detect a pause in silence")
    pos = (np.arange(steps) + 0.5) / steps
    cost = (
        np.clip(10 * np.log10(power / power.max() + 1e-9), -55, -1)
        + 800 * (pos - expected) ** 2
    )
    cost[(pos < 0.1) | (pos > 0.86)] = np.inf
    return int(np.argmin(cost)) * 480 + 240
