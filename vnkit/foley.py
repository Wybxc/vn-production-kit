"""Procedural stereo foley. Each cue owns its generator and its 48 kHz bus."""

import math
from math import pi

import numpy as np
from scipy import signal as sig

from .clock import RATE as R

tau = 2 * np.pi


def frames(d):
    return int(round(R * d))


def ti(d):
    return np.arange(frames(d)) / R


def amp(z):
    return 10 ** (z / 20)


def norm(a, peak=True):
    return (
        a / (np.max(np.abs(a)) + 0.00000001)
        if peak
        else a / (np.sqrt(np.mean(a * a, dtype="float64")) + 0.00000001)
    )


def sine(t, f, p=0):
    return np.sin(t * tau * f + p)


def step(x):
    x = np.minimum(1, np.maximum(x, 0))
    return x * x * (3.0 - 2 * x)


def fade(t, a, b):
    return step(t / max(a, 0.00002)) * step((t[-1] - t) / max(0.00002, b))


# Quick export: vnkit foley snow_steps out/steps.wav --seed 7
# To layer cues in Python, create bus = Foley(4.0, seed=7), then call
# bus.steps(0.1, 4, 0.5, -24, snow=True) and bus.cloth(1.2, -31).
# Write bus.fx + bus.floor at 48000 Hz. Check the sum for clipping first.
# All time arguments use seconds. Pan runs from -1 (left) to +1 (right).
class Foley:
    def __init__(self, duration, seed=0):
        if not 0.01 <= duration <= 180:
            raise ValueError("Foley duration must be in [0.01,180] s")
        self.size = frames(duration)
        self.gen = np.random.default_rng(seed)
        self.r = self.gen.uniform
        self.fx = np.zeros((self.size, 2), dtype=np.float32)
        self.floor = np.zeros_like(self.fx)

    # Choose 0 < low < high < 23904 Hz. n counts mono samples, not seconds.
    def noise(self, n, low, high, order=2):
        """Unit-RMS band noise with a discarded filter warmup."""
        if not 0 < low < high < R * 0.498:
            raise ValueError([low, high])
        filt = sig.butter(order, [low, high], btype="band", fs=R, output="sos")
        q = self.gen.standard_normal(n + 1600, dtype=np.float32)
        return norm(sig.sosfilt(filt, q)[1600:], False)

    # Use peak=True for individual hits and peak=False for RMS-normalized beds.
    # The db argument sets a target before panning and optional early reflections.
    def place(self, stage, when, a, db, pan=0, reflect=0, peak=True):
        """Equal-power pan and early reflections on a stereo bus."""
        x = (amp(db) * norm(a, peak)).astype("f")

        def mix(when, src, p, g):
            u = frames(when)
            if u < 0:
                src = src[-u:]
                u = 0
            n = min(len(src), len(stage) - u)
            if n <= 0:
                return
            theta = math.pi / 4 * (p + 1)
            stage[u : u + n, 0] += np.float32(g * math.cos(theta)) * src[:n]
            stage[u : u + n, 1] += np.float32(g * math.sin(theta)) * src[:n]

        mix(when, x, pan, 1)
        if reflect > 0:
            b = sig.sosfilt(sig.butter(1, 4400, fs=R, output="sos"), x).astype("f")
            for lag, vol, tap in [
                (0.0094, 0.18, -0.41),
                (0.0177, 0.175, 0.55),
                (0.0311, 0.113, 0.13),
                (0.0448, 0.086, -0.42),
                (0.0591, 0.067, 0.28),
                (0.0834, 0.043, -0.64),
                (0.127, 0.022, 0.35),
                (0.18, 0.013, 0.13),
            ]:
                mix(when + lag, b, tap, vol * reflect)

    def sound(self, tm, a, db, pan=0, reflect=0.41):
        self.place(self.fx, tm, a, db, pan, reflect)

    # Use [tm, end] within the bus duration. span widens the stereo field.
    # Choose attack, release and period in seconds, low_hz and high_hz in Hz.
    def tide(
        self,
        tm,
        end,
        db,
        low_hz,
        high_hz,
        attack=1.15,
        release=1.18,
        p=0.0,
        span=0.61,
        gust=0.2,
        period=6,
        order=2,
    ):
        if not 0 <= tm < end or frames(end) > self.size or min(attack, release, period) <= 0:
            raise ValueError("Check ambience bounds and positive time constants")
        # Two decorrelated sources. Short blocks overlap, so no hiss floor is looped.
        for s in (-1, 1):
            pan = min(0.95, max(-0.95, p + s * span))
            a = tm
            while a < end - 0.011:
                b = min(a + 18.0, end)
                t = ti(b - a)
                q = self.noise(len(t), low_hz, high_hz, order)
                w = 1.0 + gust * (
                    0.54 * sine(t, 1 / self.r(period * 0.8, period * 1.27), self.r(0, 6))
                    + 0.35 * sine(t, 1 / self.r(period * 0.38, period * 0.59), self.r(0, 6))
                    + 0.22 * sine(t, 1 / self.r(period * 0.15, period * 0.23), self.r(0, 6))
                )
                w *= step((t + a - tm) / attack) * step((end - t - a) / release)
                if a > tm:
                    w *= np.sin(0.25 * np.pi * np.clip(t, 0, 2))
                if b < end:
                    w *= np.sin(0.25 * np.pi * np.clip(t[-1] - t, 0, 2))
                x = (w * q * amp(db - 3.01)).astype("f")
                u = frames(a)
                v = min(u + len(x), self.size)
                self.floor[u:v, 0] += np.float32(math.sqrt((1 - pan) / 2)) * x[: v - u]
                self.floor[u:v, 1] += np.float32(math.sqrt((1 + pan) / 2)) * x[: v - u]
                if b == end:
                    break
                a = b - 2

    # Example: bus.modal(0, 440, [(1, 1, 0.3), (2.1, 0.4, 0.1)], -20)
    # Each mode is (frequency ratio, relative amplitude, exponential decay in seconds).
    # The optional snap adds a short impact. d limits the generated tail.
    def modal(self, tm, freq, pairs, db, pan=0, d=1.0, snap=0, rise=0.0016, ref=0.65, bend=0):
        t = ti(d)
        a = np.zeros(len(t))
        for f, g, decay in pairs:
            ph = tau * f * freq * (t + bend * 0.023 * (1.0 - np.exp(-t / 0.023))) + self.r(
                -0.16, 0.16
            )
            a += g * np.sin(ph) * np.exp(-t / decay)
        if snap:
            a += snap * self.noise(len(t), 250, 9700) * np.exp(-t / 0.0045)
        a *= fade(t, rise, min(0.08, d * 0.27))
        self.sound(tm, a, db, pan, ref)

    def click(self, tm, db, pan, hz=670, metal=0.31):
        self.modal(
            tm,
            hz,
            [(1, 1, 0.017), (1.54, 0.55, 0.012), (3.92, metal, 0.006), (4.76, 0.21, 0.008)],
            db,
            pan,
            d=0.087,
            snap=0.44,
            rise=0.0004,
            bend=0.084,
        )

    def damp(self, tm, db, pan, hz=115):
        t = ti(0.31)
        z = self.noise(len(t), max(42, hz * 0.66), hz * 1.51)
        a = (0.82 * z + 0.76 * sine(t, hz) + 0.43 * sine(t, hz * 1.21)) * np.exp(-t / 0.066)
        a += 0.69 * self.noise(len(t), hz * 1.26, hz * 3.44) * np.exp(-t / 0.019)
        self.sound(tm, a * fade(t, 0.002, 0.062), db, pan)

    def ping(self, tm, key, db, pan=0, duration=0.81, ref=0.5, soft=False):
        f = 440 * 2 ** ((key - 69) / 12)
        t = ti(duration)
        A = (
            sine(t, f)
            + 0.14 * sine(t, 1.999 * f) * np.exp(-t / 0.21)
            + 0.092 * sine(t, 3.001 * f) * np.exp(-t / 0.11)
        )
        A += 0.052 * sine(t, 4.979 * f) * np.exp(-t / 0.121)
        self.sound(
            tm,
            A
            * fade(t, 0.011 if soft else 0.003, duration * 0.43)
            * np.exp(-t / (duration * 0.4)),
            db,
            pan,
            ref,
        )

    # Try bus.rail(0, 10, 1) on a ten-second bus for a braking train.
    # Leave at least 5.6 seconds for the full air-brake release.
    def rail(self, start, end, which):
        """Speed models 0 cruise, 1 brake, 2 accelerate."""

        if which not in (0, 1, 2) or not 0 <= start < end or frames(end) > self.size:
            raise ValueError("Check train preset and time bounds")
        dur = end - start

        def vel(t):
            if which == 0:
                return 0.93 + 0.035 * math.sin(0.076 * t)
            if which == 1:
                return max(0.055, min(0.95, (dur - t) ** 0.82 * 0.108))
            return min(1, 0.112 + t * 0.044) * (0.94 + 0.031 * math.sin(t * 0.185))

        def pant(t):
            return min(1, max(0.01, (dur - t) / (12.0 if which == 2 else 2.1)))

        # Parallel rails, paired wheelsets and resonant steel track joints.
        ends = 12 if which == 2 else 3.9 if which == 0 else 1.33
        self.tide(
            start,
            end,
            -34.1 if not which else -36.7,
            39,
            119,
            1.25 if which != 2 else 10,
            ends,
            span=0.24,
            gust=0.22,
            period=8,
        )
        self.tide(
            start,
            end,
            -40.4,
            129,
            360,
            2 if which != 2 else 14,
            ends,
            span=0.63,
            gust=0.24,
            period=7,
        )
        self.tide(
            start,
            end,
            -47.5,
            512,
            1670,
            2.2 if which != 2 else 15,
            ends,
            span=0.81,
            gust=0.39,
            period=5.1,
        )
        self.tide(
            start,
            end,
            -52.5,
            1880,
            4780,
            1 if which != 2 else 17,
            ends,
            span=0.76,
            gust=0.48,
            period=7.1,
        )
        if which == 0:
            self.tide(
                start,
                min(end, start + 13.4),
                -27,
                49,
                148,
                2.51,
                3.95,
                span=0.52,
                gust=0.28,
                period=4.1,
            )
            self.tide(
                start,
                min(end, start + 14.3),
                -35,
                174,
                590,
                3.82,
                3.95,
                span=0.41,
                gust=0.36,
                period=5.5,
            )
            self.tide(
                start,
                min(end, start + 13.95),
                -44,
                508,
                3911,
                4.01,
                3.55,
                span=0.7,
                gust=0.55,
                period=3.4,
            )
        t = 0.47 if which != 2 else 0.31
        while t < dur - 0.37:
            v = vel(t)
            z = start + t
            interval = 1.68 / v
            db = (-28.1 + 5.1 * (v - 0.9) + self.r(-2.1, 1.45)) + 20 * math.log10(pant(t))
            if which == 0 and t < 12:
                db += 3.6 * math.sin(t * pi / 12)
            for j, f in enumerate([0, 0.099, 0.34, 0.447]):
                when = z + f * interval
                if when >= end - 0.49:
                    break
                body = self.r(64, 85)
                p = (-0.49 if j < 2 else 0.3) + self.r(-0.19, 0.19)
                self.modal(
                    when,
                    body,
                    [
                        (1, 1, 0.085),
                        (1.73, 0.71, 0.044),
                        (3.34, 0.33, 0.035),
                        (4.77, 0.17, 0.014),
                        (9.17, 0.067, 0.025),
                    ],
                    db - [0, 2.2, 3.5, 6.7][j],
                    p,
                    0.337,
                    snap=0.033,
                    rise=0.0035,
                    ref=0.45,
                    bend=0.11,
                )
                if j < 2:
                    k = ti(0.27)
                    a = (
                        self.noise(len(k), 163.0, 1205.0)
                        + self.noise(len(k), 1300, 3920) * 0.33
                    ) * np.exp(-k / 0.033)
                    self.place(
                        self.floor,
                        when + self.r(0.004, 0.021),
                        a * fade(k, 0.0025, 0.05),
                        db - 6 - j * 3,
                        p,
                        0.23,
                    )
            t += interval * self.r(0.98, 1.02)
        # Slightly shifting, band-limited motor resonance; phase is continuous across blocks.
        phase = 0.0
        for ix in range(int(dur // 8) + 1):
            start0 = ix * 8
            if start0 >= dur:
                break
            d = min(dur - start0, 8)
            x = ti(d)
            ts = x + start0
            vs = np.interp(
                ts,
                np.arange(start0, start0 + 10),
                [vel(a) if a < dur else 0.05 for a in range(start0, start0 + 10)],
            )
            rate = 49.0 + 58 * vs + 0.62 * sine(ts, 0.189) + 0.184 * sine(ts, 0.681)
            ph = phase + tau / R * np.cumsum(rate)
            phase = ph[-1]
            y = (
                (np.sin(ph) + 0.28 * np.sin(ph * 2) + 0.081 * np.sin(ph * 5))
                * step((dur - ts) / ends)
                * step(ts / 1.3)
                * amp(-47.0)
            )
            z = frames(start + start0)
            self.floor[z : z + len(y), 0] += y
            self.floor[z : z + len(y), 1] += 0.86 * y
        if which == 1:
            u = ti(5.66)
            hiss = self.noise(len(u), 421, 2845)
            g = (
                sine(u, 1312.0) * 0.21
                + sine(u, 2440.0) * 0.16
                + self.noise(len(u), 1200, 1624) * 0.37
            )
            self.sound(end - 5.6, (0.62 * hiss + g) * fade(u, 1.58, 1.23), -26, -0.25, 0.57)
            self.damp(end - 0.73, -25.5, 0.22, 82)
            self.damp(end - 0.54, -29.1, -0.14, 109)
        if which == 2:
            for tm in [start + 0.47]:
                for j, (delta, pan) in enumerate(
                    [(0, -0.63), (0.134, 0.55), (0.361, -0.32), (0.485, 0.39)]
                ):
                    self.damp(tm + delta, -19.4 - 1.3 * j, pan, 83 + 17 * j)
                    self.modal(
                        tm + delta,
                        184,
                        [
                            (1, 1, 0.098),
                            (2.03, 0.58, 0.07),
                            (4.61, 0.23, 0.038),
                            (6.32, 0.14, 0.066),
                        ],
                        -23.4 - j,
                        pan,
                        0.46,
                        0.065,
                    )

    def outside(self, a, b, db, scale=1):
        # no loud high-frequency white noise: a distant, moving hollow wind
        for lo, hi, off, spread in [
            (70, 276, 0, 0.53),
            (298, 684, -5.5, 0.67),
            (637, 1930, -11, 0.8),
            (1840, 5620, -19, 0.95),
        ]:
            self.tide(
                a,
                b,
                db + off,
                lo,
                hi,
                1.52 * scale,
                2.25 * scale,
                span=spread,
                gust=0.66,
                period=self.r(6, 14),
            )
        for _k in range(max(1, round((b - a) / 11))):
            d = min(b - a, self.r(4, 9))
            t = ti(d)
            freq = self.r(320, 547)
            start = a + self.r(0, max(0.001, b - a - d))
            p = self.r(-0.73, 0.73)
            w = self.noise(len(t), freq * 0.926, freq * 1.095, 2) * fade(t, d * 0.41, d * 0.53)
            self.place(self.floor, start, w, db - 13 + self.r(-2, 3), p, 0.12, False)

    def room(self, a, b, db):
        self.tide(a, b, db, 47, 180, 1.5, 1.48, span=0.29, period=11)
        self.tide(a, b, db - 6.0, 242, 545, 1.92, 1.53, span=0.71, period=7)
        self.tide(a, b, db - 12.3, 664, 2693, 1.01, 1.76, span=0.82, period=19)

    def cloth(self, tm, db=-31, pan=0, d=0.74, large=False):
        # overlapping swishes and brief high-frequency fabric grains
        for j in range(4 if large else 3):
            length = d * self.r(0.29, 0.67)
            t = ti(length)
            low = self.r(168, 393) if not large else self.r(90, 239)
            x = self.noise(len(t), low, low * self.r(2.1, 3.3))
            x += self.noise(len(t), self.r(1070, 1540), self.r(2820, 4980)) * (
                0.47 if not large else 0.29
            )
            x += self.noise(len(t), 2570, 7370) * 0.106
            rasp = self.noise(len(t), 18.0, 93.0)
            x = (
                x
                * fade(t, length * self.r(0.19, 0.49), length * self.r(0.38, 0.64))
                * (1.0 + 0.27 * rasp)
            )
            self.sound(
                tm + j * d * 0.157, x, db + self.r(-2.4, 1.5), pan + self.r(-0.1, 0.1), 0.22
            )

    # spacing is the nominal interval before timing jitter. far is the total fade in dB.
    def steps(self, tm, count, spacing, db, snow=False, pan=0.14, far=0):
        z = tm
        for i in range(count):
            p = pan + (-0.143 if i % 2 else 0.143)
            g = db - far * i / max(count - 1, 1) + self.r(-1.6, 1.6)
            self.damp(z, g, p, self.r(78, 131))
            self.damp(z + self.r(0.086, 0.14), g - 6.0, p, self.r(128, 175))
            if snow:
                d = self.r(0.24, 0.38)
                t = ti(d)
                e = fade(t, 0.025, d * 0.79)
                crush = (
                    self.noise(len(t), 205, 1055) * 0.92
                    + self.noise(len(t), 1860, 4530) * 0.58
                    + self.noise(len(t), 3420, 8690) * 0.32
                )
                grains = np.zeros(len(t))
                for _k in range(83):
                    pos = round((self.r() ** 1.32) * (len(t) - 490))
                    b = self.r(0.33, 1.2)
                    grains[pos : pos + 460] += (
                        self.gen.standard_normal(460)
                        * b
                        * np.exp(-np.arange(460) / self.r(18, 138))
                    )
                self.sound(
                    z + 0.022,
                    (0.62 * grains + crush) * e * (0.94 + 0.33 * self.noise(len(t), 18, 66)),
                    g - 1,
                    p,
                    0.13,
                )
            else:
                t = ti(0.163)
                self.sound(
                    z + 0.045,
                    (self.noise(len(t), 168, 1110) + 0.29 * self.noise(len(t), 1648, 3320))
                    * fade(t, 0.01, 0.131),
                    g - 8,
                    p,
                    0.5,
                )
            z += spacing * self.r(0.91, 1.067)

    def sliding_door(self, tm, pan=-0.32):
        self.click(tm, -25.3, pan, 320)
        t = ti(1.18)
        servo = sine(t, 209) + 0.27 * sine(t, 431) + 0.16 * sine(t, 948)
        a = self.noise(len(t), 153, 515) + 0.39 * self.noise(len(t), 1170, 5800) + 0.22 * servo
        a *= fade(t, 0.18, 0.42) * (0.92 + 0.062 * sine(t, 38))
        self.sound(tm + 0.034, a, -20.7, pan, 0.75)
        self.damp(tm + 1.024, -22.3, pan + 0.08, 114.0)
        self.click(tm + 1.097, -28.5, pan + 0.12, 518)

    def handle(self, tm, pan, db, lock=False):
        if lock:
            self.ping(tm - 0.25, 81, db - 6, pan, 0.174)
            self.click(tm - 0.18, db - 6, pan, 1050)
        self.click(tm, db, pan, 735)
        self.click(tm + 0.082, db - 3, pan, 536)
        self.damp(tm + 0.25, db - 1, pan, 122)
        t = ti(0.697)
        self.sound(
            tm + 0.236,
            (self.noise(len(t), 114, 677) + 0.14 * self.noise(len(t), 1340, 2870))
            * fade(t, 0.095, 0.32),
            db - 7,
            pan,
            0.86,
        )
        self.damp(tm + 0.96, db, pan + 0.1, 93)
        self.click(tm + 1, db - 7, pan, 357)

    def porcelain(self, tm, f, db, p):
        self.modal(
            tm,
            f,
            [
                (1, 1, 0.126),
                (1.66, 0.47, 0.101),
                (2.43, 0.39, 0.087),
                (3.96, 0.19, 0.035),
                (5.71, 0.13, 0.013),
            ],
            db,
            p,
            0.49,
            0.21,
            ref=0.57,
        )
        self.damp(tm + 0.021, db - 2, p, self.r(162, 235))
        self.click(tm + 0.093, db - 8, p, 916, 0.36)

    def can(self, tm, p, db):
        self.modal(
            tm,
            509,
            [(1, 1, 0.077), (2.44, 0.6, 0.068), (4.73, 0.35, 0.034), (6.52, 0.28, 0.061)],
            db,
            p,
            0.28,
            0.12,
            rise=0.0009,
        )
        self.damp(tm + 0.003, db - 1, p, 194)

    def open_can(self, tm):
        self.click(tm, -23, -0.17, 1631)
        self.modal(
            tm + 0.064,
            1124,
            [(1, 1, 0.029), (1.93, 0.6, 0.026), (3.57, 0.59, 0.015)],
            -18.1,
            -0.21,
            0.173,
            0.23,
            rise=0.00043,
        )
        t = ti(0.36)
        x = self.noise(len(t), 1120, 5310) * 0.64 + self.noise(len(t), 520, 1620)
        self.sound(tm + 0.073, x * fade(t, 0.012, 0.31), -23.4, -0.13)
        self.modal(
            tm + 0.182,
            448,
            [(1, 1, 0.096), (2.28, 0.83, 0.07), (5.3, 0.32, 0.05), (9.7, 0.28, 0.024)],
            -19.6,
            -0.19,
            0.411,
            0.19,
            rise=0.00052,
        )
        self.click(tm + 0.264, -23.8, -0.119, 1750)
        self.can(tm + 0.436, -0.19, -30.4)

    def clink(self, tm):
        for z, h, p, g in [
            (0, 1362, -0.21, -17.4),
            (0.012, 1643, 0.26, -19.7),
            (0.079, 1378, -0.19, -23.8),
        ]:
            self.modal(
                tm + z,
                h,
                [
                    (1, 1, 0.29),
                    (1.012, 0.44, 0.165),
                    (2.57, 0.40, 0.20),
                    (3.79, 0.26, 0.08),
                    (4.84, 0.09, 0.042),
                ],
                g,
                p,
                1.55,
                0.20,
                rise=0.00054,
                ref=0.75,
            )
        # bubbles with a very short upward chirp
        t = ti(3.6)
        self.sound(
            tm + 0.11, self.noise(len(t), 3200, 11200) * fade(t, 0.16, 3.14), -35.0, 0.05, 0.17
        )
        for _j in range(185):
            z = tm + 0.089 + 3.54 * self.r() ** 1.59
            f = self.r(925, 4130)
            t = ti(self.r(0.012, 0.04))
            ph = tau * f * (t + 0.10 * t * t / t[-1])
            a = np.sin(ph) * np.exp(-t / 0.0088) * fade(t, 0.0006, 0.006)
            self.sound(z, a, self.r(-55, -40) - 1.59 * (z - tm), self.r(-0.43, 0.28), 0)

    def kettle(self, tm):
        self.click(tm, -25, 0.34, 684)
        self.tide(tm, tm + 5.6, -40.5, 260, 1240, 0.47, 1.05, 0.46, 0.21, 0.35, 2)
        self.tide(tm + 0.36, tm + 5.33, -44.9, 1510, 4800, 0.91, 0.76, 0.44, 0.19, 0.35, 2)
        for _j in range(43):
            st = tm + 1.42 + 2.91 * self.r()
            hz = self.r(319, 1055)
            self.modal(
                st,
                hz,
                [(1, 1, 0.014), (2, 0.43, 0.011)],
                self.r(-43, -35),
                self.r(0.26, 0.52),
                0.066,
                ref=0.28,
                bend=-0.21,
            )
        self.porcelain(tm + 4.62, 1026, -23.8, 0.46)

    def vibrate(self, tm, pan):
        for o, length in ((0, 0.304), (0.404, 0.266)):
            t = ti(length)
            p = step(t / 0.055) * step((length - t) / 0.079)
            phase = np.cumsum(113 + 45 * p + 3.1 * np.sin(t * 49)) * tau / R
            x = (
                np.sin(phase)
                + 0.34 * np.sin(2 * phase)
                + 0.199 * np.sin(3 * phase)
                + 0.11 * np.sin(4 * phase)
            ) * p
            x += self.noise(len(t), 489, 1596) * (0.5 + 0.52 * np.cos(phase)) * p * 0.162
            self.sound(tm + o, x, -21.3, pan, 0.48)
            self.damp(tm + o + 0.005, -36.5, pan, 143)

    def connect(self, tm, pan, isend=False):
        self.click(tm, -33, pan, 655)
        for j, key in enumerate((77, 72) if isend else (72, 77)):
            self.ping(tm + 0.106 * j, key, -27.5 - j * 1.35, pan, 0.196, 0.18, True)
        self.cloth(tm + 0.08, -36.2, pan, 0.385)

    def bell(self, tm, platform=False):
        pts = (
            [(0, 72), (0.321, 76), (0.636, 79), (1.09, 74), (1.62, 76)]
            if platform
            else [(0, 74), (0.245, 69), (0.515, 71), (0.846, 78)]
        )
        for k, (z, key) in enumerate(pts):
            g = -18.75 - (1 if k == 0 else 0)
            f = 440 * 2 ** ((key - 69) / 12)
            self.modal(
                tm + z,
                f,
                [(1, 1, 0.345), (2, 0.17, 0.19), (2.997, 0.10, 0.135), (4.011, 0.051, 0.081)],
                g,
                -0.19 if platform else 0.152,
                1.26,
                0.002,
                rise=0.012,
                ref=1.34,
            )
            self.ping(tm + z + 0.097, key, g - 12, 0.42 if platform else -0.25, 0.96, 1.6, True)

    def heart(self, tm, count, period, db=-22):
        for i in range(count):
            g = db - 4.5 * (i / max(1, count - 1)) ** 2 - 3 * math.exp(-i / 1.2)
            for dt, f, v in [(0, 67, g), (0.156, 87, g - 3.51)]:
                t = ti(0.24)
                x = (
                    (sine(t, f) + 0.38 * sine(t, f * 2.1) + 0.4 * self.noise(len(t), 40, 123))
                    * fade(t, 0.03, 0.193)
                    * np.exp(-t / 0.144)
                )
                self.sound(tm + dt, x, v, 0, 0.11)
            tm += period * self.r(0.956, 1.02)

    def applause(self, tm, d, db=-35, people=18):
        # Unpitched, quiet pulse cloud in the narrow band of the television speaker.
        for _i in range(people):
            offset = self.r(0, 0.51)
            p = self.r(0.17, 0.66)
            dur = self.r(0.235, 0.466)
            f = self.r(667, 1727)
            while offset < d:
                t = ti(0.122)
                f0 = f * self.r(0.87, 1.15)
                a = (
                    self.noise(len(t), f0 * 0.67, f0 * 1.47)
                    + 0.68 * self.noise(len(t), 1900, 4130)
                    + 0.12 * sine(t, f0 * 0.54)
                ) * np.exp(-t / 0.018)
                a *= fade(t, 0.00052, 0.022)
                self.sound(
                    tm + offset, a, db + self.r(-4.8, 1.2) - 13 * (offset / d) ** 2, p, 0.78
                )
                offset += dur * self.r(0.84, 1.16)
        self.tide(tm, tm + d, -44, 430, 2116, 0.42, 2.66, 0.49, 0.27, 0.26, 2.52)

    def crowd(self, tt, end, db):
        # Inarticulate room murmur, no spoken words. Slowly shifting bands and short cadences.

        self.tide(tt, end, db - 2, 163, 547, 1, 1.39, span=0.53, gust=0.22, period=5.3)
        self.tide(tt, end, db - 7, 512, 1706, 1, 1.39, span=0.78, gust=0.25, period=3.7)
        for side in [-1, 1]:
            a = tt + 0.38
            while a < end - 1.74:
                d = self.r(0.66, 1.69)
                t = ti(d)
                x = np.zeros(len(t))
                for _j in range(3):
                    low = self.r(130, 245)
                    x += self.noise(len(t), low, low * self.r(1.135, 1.28))
                    x += self.noise(len(t), low * 2.1, low * 4.2) * 0.41
                x *= fade(t, 0.33 * d, 0.41 * d) * (
                    0.67 + 0.25 * sine(t, self.r(2.87, 4.23), self.r(0, tau))
                )
                self.sound(a, x, db + 1.7 + self.r(-2.0, 2.3), side * self.r(0.32, 0.91), 0.78)
                a += self.r(1.1, 3.64)

    def paper(self, tm, p, g):
        for i, d in enumerate((0.125, 0.23, 0.116, 0.24)):
            t = ti(d)
            self.sound(
                tm + i * 0.124,
                (self.noise(len(t), 620, 2232) + self.noise(len(t), 3900, 9220) * 0.77)
                * fade(t, d * 0.26, d * 0.61),
                g - 1.3 * i,
                p,
                0.26,
            )

    def ticket(self, tm):
        for i in range(2):
            start = tm + i * 0.566
            self.click(start, -25, 0.18, 653)
            t = ti(0.443)
            x = self.noise(len(t), 294, 1890) * 0.49 + sine(t, 401) + 0.43 * sine(t, 826)
            x *= fade(t, 0.069, 0.066) * (0.51 + 0.49 * sine(t, 33))
            self.sound(start + 0.04, x, -26, 0.18)
            self.click(start + 0.439, -24, 0.15, 210)
            self.paper(start + 0.452, 0.17, -29)


# Presets are method, length in seconds (including decay), positional parameters.
# Add a preset here to expose it in the CLI and project effects list.
# Include reflections and quiet releases in the bus length.
PRESETS = {
    "click": ("click", 0.3, (0, -22, 0)),
    "cloth": ("cloth", 1.2, (0,)),
    "steps": ("steps", 2.6, (0, 4, 0.5, -23)),
    "snow_steps": ("steps", 2.6, (0, 4, 0.5, -23, True)),
    "sliding_door": ("sliding_door", 1.6, (0,)),
    "lock": ("handle", 1.9, (0.25, -0.2, -22, True)),
    "porcelain": ("porcelain", 0.8, (0, 1043, -22, 0.12)),
    "can": ("can", 0.6, (0, 0.12, -23)),
    "open_can": ("open_can", 1.0, (0,)),
    "clink": ("clink", 4.0, (0,)),
    "kettle": ("kettle", 5.8, (0,)),
    "vibrate": ("vibrate", 1.0, (0, 0.18)),
    "connect": ("connect", 0.8, (0, 0)),
    "hang_up": ("connect", 0.8, (0, 0, True)),
    "bell": ("bell", 2.4, (0,)),
    "platform": ("bell", 3.2, (0, True)),
    "heart": ("heart", 4.2, (0, 5, 0.78)),
    "applause": ("applause", 4.0, (0, 3.6)),
    "crowd": ("crowd", 6.0, (0, 6.0, -33)),
    "paper": ("paper", 0.9, (0, 0.16, -24)),
    "ticket": ("ticket", 2.0, (0,)),
    "rail": ("rail", 16.0, (0, 16.0, 0)),
    "brake": ("rail", 10.0, (0, 10.0, 1)),
    "depart": ("rail", 24.0, (0, 24.0, 2)),
    "wind": ("outside", 9.0, (0, 9.0, -33)),
    "room": ("room", 8.0, (0, 8.0, -38)),
}


def synthesize(name, seed=0):
    """Return unmastered stereo float32. Preserve the relative levels of cues."""
    if name not in PRESETS:
        raise ValueError(f"Unknown preset {name!r}")
    method, duration, args = PRESETS[name]
    bus = Foley(duration, seed)
    getattr(bus, method)(*args)
    return bus.floor + bus.fx
