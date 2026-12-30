#!/usr/bin/env python3
"""
Atmospheric dark-cinema fallback frame generator for automated GitHub Actions runs
when no external AI image/video API key is configured.
Produces moody 1080x1920 frames with dramatic lighting shafts, silhouettes,
rain/dust particles, and high-contrast noir palettes.
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

MOODS = {
    "lobby": ((10, 18, 30), (24, 16, 12), (245, 184, 65), (56, 189, 248)),
    "tension": ((18, 8, 14), (8, 10, 20), (239, 68, 68), (245, 184, 65)),
    "warm": ((18, 14, 10), (10, 12, 22), (251, 191, 36), (253, 230, 138)),
    "reveal": ((6, 12, 26), (18, 12, 8), (255, 214, 10), (56, 189, 248)),
    "cliffhanger": ((8, 6, 14), (16, 6, 10), (239, 68, 68), (255, 214, 10)),
}


def generate_drama_backdrop(
    out_path: Path,
    mood: str = "lobby",
    seed: int = 1,
    width: int = 1080,
    height: int = 1920,
) -> None:
    rng = random.Random(seed)
    top, bot, ga, gb = MOODS.get(mood, MOODS["lobby"])

    col = Image.new("RGBA", (1, height))
    px = col.load()
    for y in range(height):
        t = y / max(1, height - 1)
        px[0, y] = (
            int(top[0] + (bot[0] - top[0]) * t),
            int(top[1] + (bot[1] - top[1]) * t),
            int(top[2] + (bot[2] - top[2]) * t),
            255,
        )
    img = col.resize((width, height), Image.Resampling.NEAREST)

    # Diagonal cinema light shaft
    beam = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beam)
    sx = rng.randint(120, 420)
    bd.polygon([(sx, 0), (sx + 260, 0), (width - 60, height), (sx + 80, height)], fill=(*ga, 34))
    beam = beam.filter(ImageFilter.GaussianBlur(radius=60))
    img.alpha_composite(beam)

    # Ambient rim glow
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = width // 2, int(height * 0.48)
    gd.ellipse((cx - 320, cy - 340, cx + 320, cy + 340), fill=(*gb, 52))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=95))
    img.alpha_composite(glow)

    # Architectural silhouette windows / rain streaks
    arch = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ad = ImageDraw.Draw(arch)
    for x in range(110, width - 80, 170):
        ad.rectangle((x, 420, x + 95, 1180), fill=(255, 255, 255, 10), outline=(*ga, 35), width=2)
    # Center poised figure silhouette (head + broad shoulders)
    ad.ellipse((cx - 72, cy - 235, cx + 72, cy - 85), fill=(8, 10, 18, 225))
    ad.polygon(
        [(cx - 210, cy + 380), (cx - 175, cy - 35), (cx, cy - 95), (cx + 175, cy - 35), (cx + 210, cy + 380)],
        fill=(8, 10, 18, 232),
    )
    # Floating golden dust motes
    for _ in range(55):
        dx = rng.randint(40, width - 40)
        dy = rng.randint(380, 1460)
        dr = rng.randint(2, 5)
        c = ga if rng.random() > 0.4 else gb
        ad.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), fill=(*c, rng.randint(45, 145)))

    img.alpha_composite(arch)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(str(out_path), "JPEG", quality=92)
