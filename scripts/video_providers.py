#!/usr/bin/env python3
"""
Pluggable AI video/visual provider interface for A24 Short Dramas.

Active mode is controlled by:
  - env var `VIDEO_PROVIDER` (overrides config), or
  - `config/series.json` -> "video_provider"

Supported providers:
  - "gemini_omni" (DEFAULT): Google Gemini Omni 1.2 Flash (`gemini-omni-1.2-flash`)
      via the v1beta Interactions API using your existing `GEMINI_API_KEY`.
      Supports up to 6 character reference images for consistent actors across scenes
      and native 9:16 vertical video. Requires paid billing on Google AI Studio;
      automatically falls back to `motion_comic` if key is missing or free-tier.
  - "motion_comic" (FREE): cinematic still frames + Ken Burns + camera shake + xfade
  - "veo"          (ALIAS): Veo 3.1 Preview shut down Oct 22, 2026 — redirects to `gemini_omni`
  - "kling"        (STUB): Kling AI API via KLING_API_KEY
  - "replicate"    (STUB): Replicate video model via REPLICATE_API_TOKEN
  - "runway"       (STUB): Runway Gen-4 API via RUNWAY_API_KEY

Manual override:
  Drop any custom MP4 clip (e.g. from Google Vids / Flow) into:
    episodes/<ep>/clips/scene_1.mp4  (1-indexed)
  and the renderer will use it directly before calling any paid API.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

INTERACTIONS_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_OMNI_MODEL = "gemini-omni-1.2-flash"
MAX_REFERENCE_IMAGES = 6
ALLOWED_RESOLUTIONS = {"360p", "720p", "1080p", "4k"}

# Circuit breaker so if Scene 1 hits billing/quota errors (402/403/429),
# later scenes skip redundant API calls during the same render run.
_OMNI_CIRCUIT_BROKEN_REASON: str | None = None


def reset_provider_state() -> None:
    global _OMNI_CIRCUIT_BROKEN_REASON
    _OMNI_CIRCUIT_BROKEN_REASON = None


def get_active_provider(series_cfg: dict[str, Any]) -> str:
    return os.environ.get("VIDEO_PROVIDER", series_cfg.get("video_provider", "motion_comic")).strip().lower()


def get_video_settings(series_cfg: dict[str, Any]) -> dict[str, Any]:
    cfg = dict(series_cfg.get("video_settings", {}))
    if os.environ.get("VIDEO_MODEL"):
        cfg["model"] = os.environ["VIDEO_MODEL"].strip()
    if os.environ.get("VIDEO_RESOLUTION"):
        cfg["resolution"] = os.environ["VIDEO_RESOLUTION"].strip().lower()
    if os.environ.get("VIDEO_HYBRID_MODE"):
        cfg["hybrid_mode"] = os.environ["VIDEO_HYBRID_MODE"].strip().lower() in {"1", "true", "yes"}

    cfg.setdefault("model", DEFAULT_OMNI_MODEL)
    res = str(cfg.get("resolution", "720p")).lower()
    cfg["resolution"] = res if res in ALLOWED_RESOLUTIONS else "720p"
    cfg.setdefault("aspect_ratio", "9:16")
    cfg.setdefault("clip_duration_seconds", 8)
    cfg.setdefault("hybrid_mode", True)
    cfg.setdefault("animated_scene_indices", [0, 4, 5])
    cfg.setdefault("use_native_audio", False)
    return cfg


def should_animate_scene(scene: dict[str, Any], scene_idx: int, series_cfg: dict[str, Any]) -> bool:
    """Determine whether a scene should use paid AI video in hybrid or full mode."""
    settings = get_video_settings(series_cfg)
    if not settings.get("hybrid_mode", True):
        return True
    if "animate" in scene:
        return bool(scene["animate"])
    indices = {int(i) for i in settings.get("animated_scene_indices", [0, 4, 5])}
    return scene_idx in indices


def find_manual_clip(ep_dir: Path, scene_idx: int) -> Path | None:
    """Check episodes/<ep>/clips/scene_N.mp4 (1-indexed) before calling any API."""
    clips_dir = ep_dir / "clips"
    if not clips_dir.is_dir():
        return None
    for name in (f"scene_{scene_idx + 1}.mp4", f"scene_{scene_idx + 1:02d}.mp4"):
        candidate = clips_dir / name
        if candidate.is_file() and candidate.stat().st_size > 10_000:
            return candidate
    return None


def resolve_character_refs(
    scene: dict[str, Any],
    series_cfg: dict[str, Any],
    repo_root: Path,
) -> list[tuple[str, Path]]:
    """
    Resolve character reference portrait files for a scene from `characters/`.
    Supports variant keys like "aarav_ceo" or "aarav_janitor" as well as base keys ("rohan", "meera").
    Capped at MAX_REFERENCE_IMAGES (6) per Gemini Omni 1.2 Flash docs.
    """
    cast = series_cfg.get("cast", {})
    requested = [str(c).strip().lower() for c in scene.get("characters", []) if str(c).strip()]
    resolved: list[tuple[str, Path]] = []
    seen_paths: set[Path] = set()

    for key in requested:
        rel_path: str | None = None
        label = key.replace("_", " ").title()

        if key in cast:
            rel_path = cast[key].get("reference_image")
            label = cast[key].get("display_name", key).title()
        elif "_" in key:
            base, variant = key.split("_", 1)
            base_cfg = cast.get(base, {})
            variants = base_cfg.get("reference_variants", {})
            if variant in variants:
                rel_path = variants[variant]
                label = f"{base_cfg.get('display_name', base).title()} ({variant})"
            elif base_cfg.get("reference_image"):
                rel_path = base_cfg["reference_image"]
                label = base_cfg.get("display_name", base).title()

        if not rel_path:
            continue

        full = (repo_root / rel_path).resolve()
        if full.is_file() and full not in seen_paths:
            seen_paths.add(full)
            resolved.append((label, full))
            if len(resolved) >= MAX_REFERENCE_IMAGES:
                break

    return resolved


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".png":
        return "image/png"
    if ext == ".webp":
        return "image/webp"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "image/jpeg"


def _poll_file_active(file_uri: str, api_key: str, timeout_s: int = 90) -> bool:
    """Poll Gemini Files API metadata until a URI-delivered video is ACTIVE."""
    m = re.search(r"/files/([^/:?]+)", file_uri)
    if not m:
        return True
    file_id = m.group(1)
    meta_url = f"https://generativelanguage.googleapis.com/v1beta/files/{file_id}"
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        req = urllib.request.Request(meta_url, headers={"x-goog-api-key": api_key}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                meta = json.loads(resp.read().decode("utf-8"))
            state = str(meta.get("state", "")).upper()
            if state in {"", "ACTIVE"}:
                return True
            if state == "FAILED":
                print(f"  [provider:gemini_omni] File {file_id} processing FAILED.", file=sys.stderr)
                return False
        except Exception as exc:
            print(f"  [provider:gemini_omni] Polling file status warning: {exc}", file=sys.stderr)
        time.sleep(3)
    print(f"  [provider:gemini_omni] Timed out waiting for file {file_id} to become ACTIVE.", file=sys.stderr)
    return False


def _extract_video_from_response(resp_json: dict[str, Any], api_key: str, out_mp4: Path) -> Path | None:
    """Parse `steps[].content[]` from the Interactions API REST response and save MP4."""
    video_item: dict[str, Any] | None = None
    for step in resp_json.get("steps", []):
        if step.get("type") == "model_output":
            for item in step.get("content", []):
                if item.get("type") == "video":
                    video_item = item
                    break
        if video_item:
            break

    if not video_item:
        print("  [provider:gemini_omni] Response did not include a video output step.", file=sys.stderr)
        return None

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if video_item.get("data"):
        raw_bytes = base64.b64decode(video_item["data"])
        out_mp4.write_bytes(raw_bytes)
    elif video_item.get("uri"):
        uri = str(video_item["uri"])
        if not _poll_file_active(uri, api_key):
            return None
        dl_url = uri if "alt=media" in uri else f"{uri}{'&' if '?' in uri else '?'}alt=media"
        req = urllib.request.Request(dl_url, headers={"x-goog-api-key": api_key}, method="GET")
        with urllib.request.urlopen(req, timeout=180) as resp:
            out_mp4.write_bytes(resp.read())
    else:
        print("  [provider:gemini_omni] Video item had neither inline `data` nor `uri`.", file=sys.stderr)
        return None

    if not out_mp4.is_file() or out_mp4.stat().st_size < 10_000:
        print("  [provider:gemini_omni] Saved MP4 was unexpectedly empty or corrupted.", file=sys.stderr)
        return None
    return out_mp4


def _build_omni_prompt(prompt: str, char_refs: list[tuple[str, Path]], used_scene_still: bool) -> str:
    clean_prompt = prompt.strip() or "Dramatic vertical cinema close-up inside a moody modern office."
    prefix_parts = []
    if char_refs:
        names = ", ".join(label for label, _ in char_refs)
        prefix_parts.append(
            f"Use the provided reference portrait(s) for {names} to keep their face, age, hair, and clothing "
            "consistent throughout the shot."
        )
    elif used_scene_still:
        prefix_parts.append(
            "Animate the provided starting frame with smooth, realistic camera movement and natural acting."
        )
    prefix_parts.append(
        "Photorealistic live-action vertical 9:16 cinema footage, realistic lighting and physics, "
        "expressive acting, no on-screen text, no captions, no watermarks."
    )
    return " ".join(prefix_parts) + " " + clean_prompt


def generate_gemini_omni_clip(
    prompt: str,
    api_key: str,
    out_mp4: Path,
    duration: float = 8.0,
    model: str = DEFAULT_OMNI_MODEL,
    resolution: str = "720p",
    aspect_ratio: str = "9:16",
    char_refs: list[tuple[str, Path]] | None = None,
    fallback_image_path: Path | None = None,
) -> Path | None:
    """Call Google's Interactions API (`gemini-omni-1.2-flash`) over HTTPS REST."""
    global _OMNI_CIRCUIT_BROKEN_REASON
    if _OMNI_CIRCUIT_BROKEN_REASON:
        print(
            f"  [provider:gemini_omni] Skipping API call ({_OMNI_CIRCUIT_BROKEN_REASON}); falling back to motion_comic.",
            file=sys.stderr,
        )
        return None

    refs = (char_refs or [])[:MAX_REFERENCE_IMAGES]
    input_items: list[dict[str, Any]] = []
    used_scene_still = False

    if refs:
        for _label, img_p in refs:
            input_items.append(
                {
                    "type": "image",
                    "mime_type": _guess_mime(img_p),
                    "data": base64.b64encode(img_p.read_bytes()).decode("ascii"),
                }
            )
    elif fallback_image_path and fallback_image_path.is_file():
        used_scene_still = True
        input_items.append(
            {
                "type": "image",
                "mime_type": _guess_mime(fallback_image_path),
                "data": base64.b64encode(fallback_image_path.read_bytes()).decode("ascii"),
            }
        )

    final_prompt = _build_omni_prompt(prompt, refs, used_scene_still)
    input_items.append({"type": "text", "text": final_prompt})

    # Clamp to 3..10s when sending multiple images (interpolation/reference safe range)
    max_s = 10 if len(refs) >= 2 else 15
    dur_s = max(3, min(max_s, int(round(duration))))

    payload = {
        "model": model,
        "input": input_items,
        "response_format": {
            "type": "video",
            "aspect_ratio": aspect_ratio,
            "duration": f"{dur_s}s",
            "resolution": resolution if resolution in ALLOWED_RESOLUTIONS else "720p",
            "delivery": "uri",
        },
    }

    print(
        f"  [provider:gemini_omni] Generating {dur_s}s @ {payload['response_format']['resolution']} "
        f"({len(refs)} char ref(s), scene_still={used_scene_still}) via {model}..."
    )

    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        INTERACTIONS_ENDPOINT,
        data=body,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            resp_json = json.loads(resp.read().decode("utf-8"))
        saved = _extract_video_from_response(resp_json, api_key, out_mp4)
        if saved:
            mb = saved.stat().st_size / (1024 * 1024)
            print(f"  [provider:gemini_omni] Saved AI clip: {saved.name} ({mb:.2f} MB)")
        return saved
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        if exc.code in {402, 403, 429}:
            _OMNI_CIRCUIT_BROKEN_REASON = (
                f"HTTP {exc.code} — enable paid billing / prepaid credits for Gemini Omni on Google AI Studio"
            )
            print(f"  [provider:gemini_omni] {_OMNI_CIRCUIT_BROKEN_REASON}. Falling back to motion_comic.", file=sys.stderr)
        elif exc.code == 404:
            _OMNI_CIRCUIT_BROKEN_REASON = f"HTTP 404 — model '{model}' unavailable on v1beta/interactions"
            print(f"  [provider:gemini_omni] {_OMNI_CIRCUIT_BROKEN_REASON}. Falling back to motion_comic.", file=sys.stderr)
        else:
            print(f"  [provider:gemini_omni] HTTP {exc.code}: {err_body}. Falling back to motion_comic.", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"  [provider:gemini_omni] Request failed ({exc}); falling back to motion_comic.", file=sys.stderr)
        return None


def generate_scene_video_if_configured(
    provider: str,
    prompt: str,
    image_path: Path | None,
    out_mp4: Path,
    duration: float = 8.0,
    char_refs: list[tuple[str, Path]] | None = None,
    video_settings: dict[str, Any] | None = None,
) -> Path | None:
    """
    Generate a moving AI video clip for a scene when a paid provider is enabled
    and its API key is present. Returns `out_mp4` on success, or `None` to fall back
    cleanly to the free `motion_comic` renderer.
    """
    provider = (provider or "motion_comic").lower().strip()
    if provider == "motion_comic":
        return None

    settings = video_settings or {}
    if provider == "veo":
        print(
            "  [provider:veo] Note: veo-3.1-preview was shut down Oct 22, 2026; redirecting to gemini-omni-1.2-flash.",
            file=sys.stderr,
        )
        provider = "gemini_omni"

    if provider == "gemini_omni":
        key = (os.environ.get("VEO_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
        if not key:
            print("  [provider:gemini_omni] No GEMINI_API_KEY set; falling back to motion_comic.", file=sys.stderr)
            return None
        target_dur = float(settings.get("clip_duration_seconds", duration))
        return generate_gemini_omni_clip(
            prompt=prompt,
            api_key=key,
            out_mp4=out_mp4,
            duration=min(duration, target_dur) if duration > 0 else target_dur,
            model=str(settings.get("model", DEFAULT_OMNI_MODEL)),
            resolution=str(settings.get("resolution", "720p")),
            aspect_ratio=str(settings.get("aspect_ratio", "9:16")),
            char_refs=char_refs,
            fallback_image_path=image_path,
        )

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
