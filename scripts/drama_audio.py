#!/usr/bin/env python3
"""
100% original, royalty-free cinematic thriller music & dramatic SFX generator
for A24 Short Dramas. Pure Python stdlib — zero copyright claims.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

SR = 48000


def _clamp(v: float) -> float:
    return max(-1.0, min(1.0, v))


def _write_stereo(path: Path, sl: list[float], sr: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        buf = bytearray(len(sl) * 4)
        for i, (l, r) in enumerate(zip(sl, sr)):
            struct.pack_into("<hh", buf, i * 4, int(_clamp(l) * 32767), int(_clamp(r) * 32767))
        wf.writeframes(buf)


def generate_drama_music_bed(out_wav: Path, duration: float, volume: float = 0.16) -> None:
    """
    Moody Netflix-thriller suspense underscore (C minor, slow tension escalation):
    - Deep dark bass drone (C2 -> Ab1 -> F1 -> G1)
    - Subtle ticking clock / heartbeat pulse intensifying in the second half
    - Haunting minor piano-like chime arpeggio
    """
    n = int(SR * duration)
    sl = [0.0] * n
    sr = [0.0] * n
    chord_roots = [65.41, 51.91, 43.65, 49.00]  # C2, Ab1, F1, G1
    arp_freqs = [261.63, 311.13, 392.00, 311.13, 246.94, 293.66, 392.00, 311.13]  # C4 Eb4 G4 Eb4 B3 D4 G4 Eb4
    fade_in = int(SR * 0.6)
    fade_out = int(SR * 1.4)

    for i in range(n):
        t = i / SR
        progress = t / max(1.0, duration)
        bar = int(t // 4.0) % 4
        rf = chord_roots[bar]

        # Warm dark cello-like drone pad
        drone = (
            0.55 * math.sin(math.tau * rf * t)
            + 0.28 * math.sin(math.tau * rf * 1.5 * t)
            + 0.18 * math.sin(math.tau * rf * 2.0 * t + 0.3 * math.sin(math.tau * 0.4 * t))
        ) * (0.45 + 0.25 * progress)

        # Slow ominous heartbeat thump (louder toward twist!)
        hb_period = 1.05 - 0.22 * progress
        hb_p = (t % hb_period) / hb_period
        hb1 = math.sin(math.tau * (58.0 * math.exp(-hb_p * 12.0) + 34.0) * (t % hb_period)) * math.exp(-hb_p * 16.0)
        hb_p2 = ((t + hb_period * 0.26) % hb_period) / hb_period
        hb2 = math.sin(math.tau * (52.0 * math.exp(-hb_p2 * 14.0) + 32.0) * (t % hb_period)) * math.exp(-hb_p2 * 22.0) * 0.55
        heartbeat = (hb1 + hb2) * (0.28 + 0.35 * progress)

        # Haunting glass/piano tension notes every 0.75s
        step_sec = 0.75
        step_idx = int(t // step_sec) % len(arp_freqs)
        sp = t % step_sec
        af = arp_freqs[step_idx]
        piano = (
            0.7 * math.sin(math.tau * af * t)
            + 0.3 * math.sin(math.tau * af * 2.0 * t)
        ) * math.exp(-sp * 4.5) * (0.14 + 0.10 * progress)

        env = 1.0
        if i < fade_in:
            env = i / max(1, fade_in)
        elif i > n - fade_out:
            env = max(0.0, (n - i) / max(1, fade_out))

        pan = 0.5 + 0.3 * math.sin(math.tau * 0.25 * t)
        base = drone + heartbeat
        sl[i] = (base + piano * (1.1 - pan)) * env * volume
        sr[i] = (base + piano * pan) * env * volume

    _write_stereo(out_wav, sl, sr)


def generate_drama_sfx_track(
    out_wav: Path,
    duration: float,
    cut_times: list[float],
    twist_time: float | None = None,
    cliffhanger_time: float | None = None,
    volume: float = 0.45,
) -> None:
    """
    Synced dramatic cinema SFX:
    - Opening sub-bass hit at t=0.05s
    - Soft cinematic whoosh at each scene cut
    - Massive tension riser + bass drop at the TWIST reveal
    - Final sharp dramatic slam on PART 2 cliffhanger
    """
    n = int(SR * duration)
    sl = [0.0] * n
    sr = [0.0] * n
    rng = random.Random(101)

    def add_boom(ts: float, peak: float = 0.9, decay: float = 3.2) -> None:
        s0 = max(0, int(ts * SR))
        ln = min(int(1.1 * SR), n - s0)
        for k in range(max(0, ln)):
            dt = k / SR
            freq = 125.0 * math.exp(-dt * 5.2) + 32.0
            env = math.exp(-dt * decay) * (1.0 - math.exp(-dt * 120.0))
            hit = math.sin(math.tau * freq * dt) * env * peak
            noise = rng.uniform(-1.0, 1.0) * math.exp(-dt * 24.0) * 0.22 * peak
            idx = s0 + k
            sl[idx] += (hit + noise) * volume
            sr[idx] += (hit + noise) * volume

    # Opening hook boom
    add_boom(0.05, peak=0.85, decay=3.8)

    # Subtle scene-cut whooshes
    w_len = int(0.36 * SR)
    for ts in cut_times:
        s0 = max(0, int((ts - 0.18) * SR))
        e0 = min(n, s0 + w_len)
        prev = 0.0
        for idx in range(s0, e0):
            u = (idx - s0) / max(1, w_len)
            env = math.sin(math.pi * u) ** 1.6
            alpha = 0.06 + 0.30 * math.sin(math.pi * u)
            prev = prev * (1.0 - alpha) + rng.uniform(-1.0, 1.0) * alpha
            sl[idx] += prev * env * 0.45 * volume * (1.1 - 0.4 * u)
            sr[idx] += prev * env * 0.45 * volume * (0.7 + 0.4 * u)

    # Twist riser + impact drop
    if twist_time and twist_time > 1.2:
        r_start = max(0, int((twist_time - 1.2) * SR))
        r_end = min(n, int(twist_time * SR))
        span = max(1, r_end - r_start)
        for idx in range(r_start, r_end):
            u = (idx - r_start) / span
            freq = 90.0 + (u ** 2.1) * 520.0
            val = math.sin(math.tau * freq * (idx - r_start) / SR) * (u ** 1.8) * 0.35 * volume
            sl[idx] += val
            sr[idx] += val
        add_boom(twist_time, peak=1.0, decay=2.6)

    # Cliffhanger slam
    if cliffhanger_time:
        add_boom(cliffhanger_time, peak=0.95, decay=2.4)

    _write_stereo(out_wav, sl, sr)
