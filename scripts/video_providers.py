#!/usr/bin/env python3
"""
Pluggable AI video/visual provider interface for A24 Short Dramas.

Active mode is controlled by:
  - env var `VIDEO_PROVIDER` (overrides config), or
  - `config/series.json` -> "video_provider"

Supported providers:
  - "motion_comic" (DEFAULT, FREE): cinematic still frames + Ken Burns + camera shake + xfade
  - "veo"       (FUTURE PAID): Google Veo API via GEMINI_API_KEY / VEO_API_KEY
  - "kling"     (FUTURE PAID): Kling AI API via KLING_API_KEY
  - "replicate" (FUTURE PAID): Replicate video model via REPLICATE_API_TOKEN
  - "runway"    (FUTURE PAID): Runway Gen-4 API via RUNWAY_API_KEY

When a paid video provider key is not configured, every adapter gracefully falls back
to "motion_comic" so daily 7:00 PM IST runs never break!
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any


def get_active_provider(series_cfg: dict[str, Any]) -> str:
    return os.environ.get("VIDEO_PROVIDER", series_cfg.get("video_provider", "motion_comic")).strip().lower()


def generate_scene_video_if_configured(
    provider: str,
    prompt: str,
    image_path: Path | None,
    out_mp4: Path,
    duration: float = 6.0,
) -> Path | None:
    """
    Generate a moving AI video clip for a scene when a paid provider is enabled
    and its API key is present. Returns `out_mp4` on success, or `None` to fall back
    cleanly to the free `motion_comic` renderer.
    """
    provider = (provider or "motion_comic").lower().strip()
    if provider == "motion_comic":
        return None

    if provider == "veo":
        key = os.environ.get("VEO_API_KEY") or os.environ.get("GEMINI_API_KEY", "")
        if not key:
            print("  [provider:veo] No VEO_API_KEY set; falling back to motion_comic.", file=sys.stderr)
            return None
        # Hook ready for Google Veo image-to-video / text-to-video endpoint.
        print("  [provider:veo] Adapter stub active — add your Veo model endpoint here to enable paid generation.", file=sys.stderr)
        return None

    if provider == "kling":
        if not os.environ.get("KLING_API_KEY"):
            print("  [provider:kling] No KLING_API_KEY set; falling back to motion_comic.", file=sys.stderr)
            return None
        print("  [provider:kling] Adapter stub active — wire Kling image-to-video API payload here.", file=sys.stderr)
        return None

    if provider == "replicate":
        if not os.environ.get("REPLICATE_API_TOKEN"):
            print("  [provider:replicate] No REPLICATE_API_TOKEN set; falling back to motion_comic.", file=sys.stderr)
            return None
        print("  [provider:replicate] Adapter stub active — wire Replicate prediction call here.", file=sys.stderr)
        return None

    if provider == "runway":
        if not os.environ.get("RUNWAY_API_KEY"):
            print("  [provider:runway] No RUNWAY_API_KEY set; falling back to motion_comic.", file=sys.stderr)
            return None
        print("  [provider:runway] Adapter stub active — wire Runway image-to-video API call here.", file=sys.stderr)
        return None

    print(f"  [provider:{provider}] Unknown provider; falling back to motion_comic.", file=sys.stderr)
    return None
