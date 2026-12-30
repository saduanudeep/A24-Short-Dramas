#!/usr/bin/env python3
"""
A24 Short Dramas — Cinematic Multi-Voice Vertical Micro-Drama Renderer
Builds a 1080x1920 (9:16) YouTube Short with:
- Multi-voice character dialogue (Narrator, Aarav, Rohan, Meera, Assistant)
- Speaker-colored word-highlighted cinematic subtitles
- Pluggable AI video provider support (motion_comic default; ready for Veo/Kling/Replicate/Runway)
- Dynamic xfade transitions & twist zoom-punch
- Original C-minor thriller underscore + heartbeat + riser + twist boom + cliffhanger slam
- Minimal cinema header ("THE SILENT FOUNDER • EP 01") & "PART 2 TOMORROW • 7 PM IST" end card
- Movie-poster hook thumbnail + copy-paste metadata.txt

Usage:
    python3 scripts/render_drama.py episodes/s01e01_the-silent-founder
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from mutagen.mp3 import MP3
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drama_audio import generate_drama_music_bed, generate_drama_sfx_track
from video_providers import (
    find_manual_clip,
    generate_scene_video_if_configured,
    get_active_provider,
    get_video_settings,
    reset_provider_state,
    resolve_character_refs,
    should_animate_scene,
)

FONT_CANDIDATES = {
    "black": [
        "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Black.ttf",
        "/usr/share/fonts/truetype/lato/Lato-Black.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "bold": [
        "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Bold.ttf",
        "/usr/share/fonts/truetype/lato/Lato-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "medium": [
        "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf",
        "/usr/share/fonts/truetype/lato/Lato-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
}

TRANSITIONS = ["fadeblack", "smoothleft", "fade", "zoomin", "fadeblack"]


def load_font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES.get(weight, FONT_CANDIDATES["bold"]):
        if Path(p).exists():
            return ImageFont.truetype(p, size=size)
    return ImageFont.load_default()


def hex_to_rgba(h: str, a: int = 255) -> tuple[int, int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def rgb_to_ass(h: str) -> str:
    h = h.lstrip("#")
    return f"&H00{h[4:6].upper()}{h[2:4].upper()}{h[0:2].upper()}&"


def run_ffmpeg(cmd: list[str]) -> None:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{' '.join(cmd)}\n\n{res.stderr[-2200:]}")


# ---------------------------------------------------------------------------
# Multi-voice TTS synthesis
# ---------------------------------------------------------------------------

async def _synth_edge(text: str, out_mp3: Path, voice: str, rate: str, pitch: str) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    words: list[dict[str, Any]] = []
    with open(out_mp3, "wb") as f:
        async for ch in comm.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append(
                    {
                        "text": ch["text"],
                        "start": ch["offset"] / 1e7,
                        "end": (ch["offset"] + ch["duration"]) / 1e7,
                    }
                )
    return words


def synthesize_line(text: str, out_mp3: Path, char_cfg: dict[str, Any]) -> tuple[float, list[dict[str, Any]]]:
    primary = char_cfg.get("edge_voice", "en-US-GuyNeural")
    rate = char_cfg.get("rate", "+4%")
    pitch = char_cfg.get("pitch", "+0Hz")
    attempts = [(primary, pitch), (primary, pitch), ("en-US-GuyNeural", pitch)]
    words: list[dict[str, Any]] = []
    ok = False

    for i, (v, p) in enumerate(attempts):
        try:
            words = asyncio.run(_synth_edge(text, out_mp3, v, rate, p))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                print(f"        [{char_cfg.get('display_name', 'VOICE')}] {v} ({len(words)} words)")
                ok = True
                break
        except Exception as exc:
            print(f"        [warn] TTS attempt {i+1} ({v}) failed: {exc}", file=sys.stderr)
            time.sleep(1.5 * (i + 1))

    if not ok:
        from gtts import gTTS

        gTTS(text, lang="en").save(str(out_mp3))

    dur = float(MP3(str(out_mp3)).info.length)
    if not words:
        tokens = text.split()
        step = dur / max(len(tokens), 1)
        words = [{"text": tok, "start": i * step, "end": (i + 1) * step} for i, tok in enumerate(tokens)]
    return dur, words


# ---------------------------------------------------------------------------
# Cinematic overlays & movie-poster hook thumbnail
# ---------------------------------------------------------------------------

def draw_gradient(img: Image.Image, y0: int, y1: int, a0: int, a1: int) -> None:
    h = max(1, y1 - y0)
    col = Image.new("RGBA", (1, h), (0, 0, 0, 0))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = (5, 7, 14, int(a0 + (a1 - a0) * (t ** 1.15)))
    img.alpha_composite(col.resize((img.width, h), Image.Resampling.NEAREST), (0, y0))


def build_scene_overlay(
    out_png: Path,
    scene: dict[str, Any],
    episode: dict[str, Any],
    series_cfg: dict[str, Any],
    scene_idx: int,
    total_scenes: int,
) -> None:
    w = series_cfg["video"]["width"]
    h = series_cfg["video"]["height"]
    theme = series_cfg["theme"]
    gold = hex_to_rgba(theme["accent"], 255)
    red = hex_to_rgba(theme["danger"], 255)
    white = (255, 255, 255, 255)

    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    # Subtle cinematic widescreen letterbox tint + dark caption zone
    draw_gradient(ov, 0, 320, 220, 0)
    draw_gradient(ov, 1180, h, 0, 240)
    d = ImageDraw.Draw(ov)

    # Top cinema series bug (clean, uncluttered so artwork shines!)
    ep_num = int(episode.get("episode_number", 1))
    f_ep = load_font("black", 24)
    f_series = load_font("bold", 22)
    ep_badge = f"EP {ep_num:02d}"
    eb = d.textbbox((0, 0), ep_badge, font=f_ep)
    d.rounded_rectangle((66, 56, 66 + (eb[2] - eb[0]) + 28, 56 + (eb[3] - eb[1]) + 18), radius=8, fill=red)
    d.text((80, 64 - eb[1]), ep_badge, font=f_ep, fill=white)
    d.text((66 + (eb[2] - eb[0]) + 42, 65), series_cfg.get("series_title", "THE SILENT FOUNDER").upper(), font=f_series, fill=(241, 245, 249, 235))

    # Right corner brand mark
    brand = series_cfg.get("brand_name", "A24 DRAMAS").upper()
    bb = d.textbbox((0, 0), brand, font=load_font("medium", 22))
    d.text((w - 66 - (bb[2] - bb[0]), 65), brand, font=load_font("medium", 22), fill=gold)

    # Hook banner only on Scene 1 (first 3 seconds feel!)
    if scene_idx == 0 and episode.get("hook_banner"):
        hb_txt = episode["hook_banner"].upper()
        f_hk = load_font("black", 32)
        ht = d.textbbox((0, 0), hb_txt, font=f_hk)
        hw, hh = ht[2] - ht[0], ht[3] - ht[1]
        hx = (w - (hw + 48)) // 2
        hy = 138
        d.rounded_rectangle((hx, hy, hx + hw + 48, hy + hh + 24), radius=12, fill=(8, 12, 22, 220), outline=gold, width=3)
        d.text((hx + 24, hy + 11 - ht[1]), hb_txt, font=f_hk, fill=gold)

    # Dramatic PART N+1 cliffhanger banner on final scene
    if scene_idx == total_scenes - 1:
        next_label = episode.get("next_episode_banner", f"PART {ep_num + 1} TOMORROW • {series_cfg.get('schedule_label', '7 PM IST')}").upper()
        f_nxt = load_font("black", 36)
        nt = d.textbbox((0, 0), next_label, font=f_nxt)
        nw, nh = nt[2] - nt[0], nt[3] - nt[1]
        nx = (w - (nw + 56)) // 2
        ny = 1140
        d.rounded_rectangle((nx, ny, nx + nw + 56, ny + nh + 30), radius=14, fill=red, outline=gold, width=4)
        d.text((nx + 28, ny + 14 - nt[1]), next_label, font=f_nxt, fill=white)

        cta = episode.get("comment_cta", f"COMMENT 'PART {ep_num + 1}' FOR NEXT EPISODE!").upper()
        f_cta = load_font("bold", 26)
        ct = d.textbbox((0, 0), cta, font=f_cta)
        d.text(((w - (ct[2] - ct[0])) // 2, ny + nh + 52), cta, font=f_cta, fill=gold)

    # Tiny AI storytelling disclosure footer (transparent & clean)
    disc = "Original AI-generated fiction • A24 Dramas" if scene.get("_used_ai_video") else "Original AI-illustrated fiction • A24 Dramas"
    f_ds = load_font("medium", 20)
    db = d.textbbox((0, 0), disc, font=f_ds)
    d.text(((w - (db[2] - db[0])) // 2, 1625), disc, font=f_ds, fill=(203, 213, 225, 145))

    ov.save(str(out_png), "PNG")


def build_thumbnail(bg_path: Path, out_png: Path, episode: dict[str, Any], series_cfg: dict[str, Any]) -> None:
    w = series_cfg["video"]["width"]
    h = series_cfg["video"]["height"]
    theme = series_cfg["theme"]
    gold = hex_to_rgba(theme["accent"], 255)
    red = hex_to_rgba(theme["danger"], 255)
    white = (255, 255, 255, 255)

    img = Image.open(bg_path).convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
    draw_gradient(img, 0, 740, 235, 20)
    draw_gradient(img, 1180, h, 0, 245)
    d = ImageDraw.Draw(img)

    # Sleek cinema poster frame
    d.rectangle((16, 16, w - 16, h - 16), outline=gold, width=8)

    ep_num = int(episode.get("episode_number", 1))
    badge = episode.get("thumbnail_badge", f"PART {ep_num} • KARMA DRAMA").upper()
    f_b = load_font("black", 40)
    bt = d.textbbox((0, 0), badge, font=f_b)
    bw, bh = bt[2] - bt[0], bt[3] - bt[1]
    bx = (w - (bw + 60)) // 2
    by = 148
    d.rounded_rectangle((bx, by, bx + bw + 60, by + bh + 30), radius=14, fill=red, outline=white, width=3)
    d.text((bx + 30, by + 13 - bt[1]), badge, font=f_b, fill=white)

    headline = episode.get("thumbnail_headline", "FIRED THE\nOWNER?!").upper()
    f_big = load_font("black", 126)
    y = by + bh + 72
    for idx_l, line in enumerate(headline.split("\n")[:2]):
        lb = d.textbbox((0, 0), line, font=f_big)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        lx = (w - lw) // 2
        col = gold if idx_l == 1 else white
        d.text((lx + 8, y + 10), line, font=f_big, fill=(0, 0, 0, 220))
        d.text((lx, y), line, font=f_big, fill=col, stroke_width=6, stroke_fill=(5, 7, 14, 255))
        y += lh + 22

    sub = episode.get("thumbnail_subhead", "WAIT FOR THE TWIST").upper()
    f_sub = load_font("black", 44)
    sb = d.textbbox((0, 0), sub, font=f_sub)
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    sx = (w - (sw + 60)) // 2
    sy = 1490
    d.rounded_rectangle((sx, sy, sx + sw + 60, sy + sh + 30), radius=14, fill=gold)
    d.text((sx + 30, sy + 13 - sb[1]), sub, font=f_sub, fill=(8, 10, 18, 255))

    ft = f"{series_cfg.get('series_title', 'THE SILENT FOUNDER').upper()}"
    fb = d.textbbox((0, 0), ft, font=load_font("bold", 32))
    d.text(((w - (fb[2] - fb[0])) // 2, 1690), ft, font=load_font("bold", 32), fill=(241, 245, 249, 230))

    img.convert("RGB").save(str(out_png), "PNG", optimize=True)


# ---------------------------------------------------------------------------
# Speaker-colored ASS subtitles
# ---------------------------------------------------------------------------

def _ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    return f"{int(sec // 3600)}:{int((sec % 3600) // 60):02d}:{sec % 60:05.2f}"


def _esc(t: str) -> str:
    return t.replace("{", "(").replace("}", ")").replace("\\", "")


def build_ass_subtitles(out_ass: Path, words: list[dict[str, Any]], series_cfg: dict[str, Any]) -> None:
    w = series_cfg["video"]["width"]
    h = series_cfg["video"]["height"]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Drama,Roboto Black,66,&H00FFFFFF&,&H0041B8F5&,&H0005070E&,&H9005070E&,-1,0,0,0,100,100,1,0,1,7,4,2,82,130,385,1
Style: Speaker,Roboto Bold,34,&H0041B8F5&,&H0041B8F5&,&H0005070E&,&H9005070E&,-1,0,0,0,100,100,2,0,1,4,2,2,82,130,492,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for wd in words:
        if cur and (wd["line_idx"] != cur[-1]["line_idx"]):
            chunks.append(cur)
            cur = []
        cur.append(wd)
        if len(cur) >= 4 or (wd["text"].endswith((".", "?", "!", "—", ",")) and len(cur) >= 2):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    lines: list[str] = []
    for ch in chunks:
        c_start = ch[0]["start"]
        c_end = ch[-1]["end"]
        speaker = ch[0]["speaker"]
        sp_color = rgb_to_ass(ch[0]["color"])
        # Show speaker tag above dialogue (except narrator)
        if speaker and speaker != "NARRATOR":
            lines.append(
                f"Dialogue: 1,{_ass_time(c_start)},{_ass_time(c_end)},Speaker,,0,0,0,,{{\\c{sp_color}}}{_esc(speaker)}"
            )
        for i, act in enumerate(ch):
            s0 = act["start"]
            e0 = ch[i + 1]["start"] if i + 1 < len(ch) else c_end
            if e0 <= s0:
                e0 = s0 + 0.08
            parts = []
            for j, wd in enumerate(ch):
                t_up = _esc(wd["text"])
                if j == i:
                    parts.append(f"{{\\c{sp_color}\\fscx109\\fscy109}}{t_up}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                else:
                    parts.append(t_up)
            lines.append(f"Dialogue: 0,{_ass_time(s0)},{_ass_time(e0)},Drama,,0,0,0,,{' '.join(parts)}")

    out_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Clip rendering (supports paid AI video clips OR free motion-comic)
# ---------------------------------------------------------------------------

def _probe_duration(path: Path) -> float:
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", str(path),
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
        )
        return float(res.stdout.strip()) if res.stdout.strip() else 0.0
    except Exception:
        return 0.0


def _extract_thumbnail_frame(video_path: Path, out_jpg: Path, frac: float = 0.70) -> bool:
    dur = _probe_duration(video_path)
    ts = max(0.0, min(max(0.0, dur - 0.15), dur * frac)) if dur > 0 else 0.5
    res = subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{ts:.3f}", "-i", str(video_path),
            "-frames:v", "1", "-q:v", "2", str(out_jpg),
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
    )
    return res.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size > 5000


def render_scene_clip(
    image_path: Path,
    ai_video_path: Path | None,
    overlay_png: Path,
    out_mp4: Path,
    duration: float,
    fps: int,
    width: int,
    height: int,
    zoom_mode: str = "in",
    dramatic_punch: bool = False,
) -> None:
    if ai_video_path and ai_video_path.exists():
        src_dur = _probe_duration(ai_video_path)
        use_slowmo = src_dur > 0.5 and src_dur < duration and (duration / src_dur) <= 2.4
        if use_slowmo:
            stretch = duration / src_dur
            print(f"      [pacing] Smooth cinematic slow-mo ({src_dur:.1f}s -> {duration:.1f}s, {stretch:.2f}x)")
            vf = (
                f"[0:v]setpts={stretch:.4f}*PTS,"
                f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
                f"fps={fps},format=rgba[bg];[1:v]format=rgba[ov];"
                f"[bg][ov]overlay=0:0:shortest=0:format=auto,format=yuv420p[v]"
            )
            in_args = ["-i", str(ai_video_path)]
        else:
            vf = (
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
                f"fps={fps},format=rgba[bg];[1:v]format=rgba[ov];"
                f"[bg][ov]overlay=0:0:shortest=0:format=auto,format=yuv420p[v]"
            )
            in_args = ["-stream_loop", "-1", "-i", str(ai_video_path)]
        run_ffmpeg([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *in_args, "-i", str(overlay_png),
            "-filter_complex", vf, "-map", "[v]", "-t", f"{duration:.3f}",
            "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-an", str(out_mp4),
        ])
        return

    frames = max(1, int(math.ceil(duration * fps)))
    if dramatic_punch:
        z_expr = f"if(lt(on,14),1.00+0.14*(on/14),1.14-0.06*((on-14)/{max(1, frames-14)}))"
    elif zoom_mode == "out":
        z_expr = f"1.12-0.12*(on/{frames})"
    else:
        z_expr = f"1.00+0.12*(on/{frames})"

    vf = (
        f"[0:v]scale={int(width * 1.35)}:{int(height * 1.35)}:force_original_aspect_ratio=increase,"
        f"crop={int(width * 1.35)}:{int(height * 1.35)},"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s={width}x{height}:fps={fps},format=rgba[bg];"
        f"[1:v]format=rgba[ov];"
        f"[bg][ov]overlay=0:0:shortest=0:format=auto,format=yuv420p[v]"
    )
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(image_path), "-i", str(overlay_png),
        "-filter_complex", vf, "-map", "[v]", "-t", f"{duration:.3f}",
        "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-an", str(out_mp4),
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a multi-voice AI Short Drama episode.")
    parser.add_argument("episode_dir", help="Episode folder containing episode.json")
    parser.add_argument("--config", default="config/series.json")
    parser.add_argument("--keep-build", action="store_true")
    args = parser.parse_args()

    ep_dir = Path(args.episode_dir).resolve()
    config_path = Path(args.config).resolve()
    repo_root = config_path.parent.parent
    episode = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    series_cfg = json.loads(config_path.read_text(encoding="utf-8"))
    cast = series_cfg["cast"]
    provider = get_active_provider(series_cfg)
    video_settings = get_video_settings(series_cfg)
    reset_provider_state()

    w = series_cfg["video"]["width"]
    h = series_cfg["video"]["height"]
    fps = series_cfg["video"]["fps"]
    trans_dur = float(series_cfg["video"].get("transition_duration", 0.30))

    out_dir = ep_dir / "output"
    build_dir = ep_dir / "_build"
    out_dir.mkdir(parents=True, exist_ok=True)
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    scenes = episode["scenes"]
    mode_lbl = "hybrid" if video_settings.get("hybrid_mode", True) else "full"
    print(f"[A24 Dramas] Rendering: {episode['title']}")
    print(
        f"  Scenes: {len(scenes)} | Provider: {provider} ({mode_lbl}, {video_settings['resolution']}) "
        f"| {w}x{h} @ {fps}fps"
    )

    scene_clips: list[Path] = []
    scene_wavs: list[Path] = []
    scene_durs: list[float] = []
    timeline_words: list[dict[str, Any]] = []
    cursor = 0.0
    line_counter = 0
    twist_time: float | None = None
    ai_video_count = 0

    for idx, sc in enumerate(scenes):
        print(f"  [{idx + 1}/{len(scenes)}] Acting lines & rendering scene...")
        dialogue = sc.get("dialogue", [])
        if not dialogue and sc.get("narration"):
            dialogue = [{"character": "narrator", "text": sc["narration"]}]

        local_t = 0.14
        line_wavs: list[Path] = []
        line_delays: list[float] = []

        for l_idx, turn in enumerate(dialogue):
            ch_key = str(turn.get("character", "narrator")).lower()
            ch_cfg = cast.get(ch_key, cast["narrator"])
            mp3_p = build_dir / f"s{idx:02d}_l{l_idx:02d}.mp3"
            wav_p = build_dir / f"s{idx:02d}_l{l_idx:02d}.wav"

            dur, wds = synthesize_line(turn["text"], mp3_p, ch_cfg)
            run_ffmpeg([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(mp3_p), "-ar", "48000", "-ac", "2", str(wav_p),
            ])
            for wd in wds:
                timeline_words.append(
                    {
                        "text": wd["text"],
                        "start": cursor + local_t + wd["start"],
                        "end": cursor + local_t + wd["end"],
                        "speaker": ch_cfg.get("display_name", "NARRATOR"),
                        "color": ch_cfg.get("subtitle_color", "#FFD60A"),
                        "line_idx": line_counter,
                    }
                )
            line_wavs.append(wav_p)
            line_delays.append(local_t)
            local_t += dur + 0.22
            line_counter += 1

        extra_tail = 1.1 if idx == len(scenes) - 1 else 0.30
        scene_dur = round(local_t + extra_tail, 3)
        if sc.get("is_twist"):
            twist_time = cursor + 0.15

        # Mix dialogue turns into single scene WAV
        sc_wav = build_dir / f"scene_{idx:02d}.wav"
        ins: list[str] = []
        flt: list[str] = []
        lbls: list[str] = []
        for k, (lp, dl) in enumerate(zip(line_wavs, line_delays)):
            ins.extend(["-i", str(lp)])
            ms = int(round(dl * 1000))
            flt.append(f"[{k}:a]adelay={ms}|{ms},apad=whole_dur={scene_dur:.3f}[d{k}]")
            lbls.append(f"[d{k}]")
        flt.append(f"{''.join(lbls)}amix=inputs={len(lbls)}:duration=first:normalize=0[so]")
        run_ffmpeg([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *ins, "-filter_complex", ";".join(flt), "-map", "[so]",
            "-t", f"{scene_dur:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(sc_wav),
        ])

        img_path = ep_dir / sc["image"]
        ai_vid = find_manual_clip(ep_dir, idx)
        if ai_vid:
            print(f"      [manual clip] Using {ai_vid.relative_to(ep_dir)}")
        elif should_animate_scene(sc, idx, series_cfg):
            char_refs = resolve_character_refs(sc, series_cfg, repo_root)
            ai_vid = generate_scene_video_if_configured(
                provider,
                sc.get("video_prompt", sc.get("visual_description", "")),
                img_path if img_path.exists() else None,
                build_dir / f"ai_{idx:02d}.mp4",
                duration=scene_dur,
                char_refs=char_refs,
                video_settings=video_settings,
            )
        else:
            print("      [hybrid] Still scene (motion_comic) to keep API cost low.")

        sc_render_meta = dict(sc)
        if ai_vid and ai_vid.exists():
            ai_video_count += 1
            sc_render_meta["_used_ai_video"] = True

        ov_png = build_dir / f"ov_{idx:02d}.png"
        build_scene_overlay(ov_png, sc_render_meta, episode, series_cfg, idx, len(scenes))

        clip_mp4 = build_dir / f"clip_{idx:02d}.mp4"
        render_scene_clip(
            img_path, ai_vid, ov_png, clip_mp4, scene_dur, fps, w, h,
            zoom_mode=sc.get("zoom", "in"),
            dramatic_punch=bool(sc.get("is_twist", False)),
        )

        scene_clips.append(clip_mp4)
        scene_wavs.append(sc_wav)
        scene_durs.append(scene_dur)
        cursor += scene_dur - (trans_dur if idx < len(scenes) - 1 else 0.0)
        print(f"      scene duration: {scene_dur:.2f}s (timeline: {cursor:.2f}s)")

    # Concatenate with xfade
    v_inputs: list[str] = []
    for p in scene_clips:
        v_inputs.extend(["-i", str(p)])
    v_parts: list[str] = []
    prev = "0:v"
    cum = scene_durs[0]
    cut_times: list[float] = []
    for i in range(1, len(scene_clips)):
        off = max(0.0, cum - trans_dur)
        cut_times.append(off + trans_dur * 0.5)
        tr = TRANSITIONS[(i - 1) % len(TRANSITIONS)]
        v_parts.append(f"[{prev}][{i}:v]xfade=transition={tr}:duration={trans_dur:.3f}:offset={off:.3f}[v{i}]")
        prev = f"v{i}"
        cum = off + scene_durs[i]

    raw_vid = build_dir / "raw_vid.mp4"
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *v_inputs, "-filter_complex", ";".join(v_parts), "-map", f"[{prev}]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-an", str(raw_vid),
    ])
    total_dur = cum

    # Align full dialogue track to xfade timeline
    a_in: list[str] = []
    a_fl: list[str] = []
    a_lb: list[str] = []
    t_cur = 0.0
    for i, (wp, sd) in enumerate(zip(scene_wavs, scene_durs)):
        a_in.extend(["-i", str(wp)])
        ms = int(round(t_cur * 1000))
        a_fl.append(f"[{i}:a]adelay={ms}|{ms},apad=whole_dur={total_dur:.3f}[sa{i}]")
        a_lb.append(f"[sa{i}]")
        t_cur += sd - trans_dur
    voice_full = build_dir / "voice_full.wav"
    a_fl.append(f"{''.join(a_lb)}amix=inputs={len(a_lb)}:duration=first:normalize=0[va]")
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *a_in, "-filter_complex", ";".join(a_fl), "-map", "[va]",
        "-t", f"{total_dur:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(voice_full),
    ])

    audio_cfg = series_cfg.get("audio", {})
    music_wav = build_dir / "music.wav"
    sfx_wav = build_dir / "sfx.wav"
    generate_drama_music_bed(music_wav, total_dur, volume=float(audio_cfg.get("music_volume", 0.16)))
    generate_drama_sfx_track(
        sfx_wav, total_dur, cut_times=cut_times,
        twist_time=twist_time,
        cliffhanger_time=max(0.0, total_dur - 1.35),
        volume=float(audio_cfg.get("sfx_volume", 0.45)),
    )

    ass_path = build_dir / "captions.ass"
    build_ass_subtitles(ass_path, timeline_words, series_cfg)
    ass_esc = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")

    accent_hex = "0x" + series_cfg["theme"]["accent"].lstrip("#")
    out_mp4 = out_dir / "short.mp4"
    vf = (
        f"[0:v]drawbox=x=0:y=0:w={w}:h=12:color=white@0.20:t=fill[tr];"
        f"color=c={accent_hex}:s={w}x12:r={fps}:d={total_dur:.3f}[bar];"
        f"[tr][bar]overlay=x='-w+w*t/{total_dur:.3f}':y=0:eval=frame:shortest=1,"
        f"ass='{ass_esc}'[vout]"
    )
    af = (
        "[1:a]loudnorm=I=-14:TP=-1.2:LRA=11[vox];"
        "[2:a]volume=1.0[mus];[3:a]volume=1.0[sfx];"
        "[vox][mus][sfx]amix=inputs=3:duration=first:dropout_transition=0:normalize=0[aout]"
    )
    run_ffmpeg([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(raw_vid), "-i", str(voice_full), "-i", str(music_wav), "-i", str(sfx_wav),
        "-filter_complex", f"{vf};{af}", "-map", "[vout]", "-map", "[aout]",
        "-r", str(fps), "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}", str(out_mp4),
    ])

    th_idx = int(episode.get("thumbnail_scene", 0))
    th_bg = ep_dir / scenes[th_idx]["image"]
    th_clip = find_manual_clip(ep_dir, th_idx)
    if th_clip:
        extracted = build_dir / "thumb_bg.jpg"
        if _extract_thumbnail_frame(th_clip, extracted, frac=0.70):
            print(f"  [thumbnail] Extracted photorealistic frame from {th_clip.name}")
            th_bg = extracted
    build_thumbnail(th_bg, out_dir / "thumbnail.png", episode, series_cfg)

    meta_txt = (
        f"TITLE:\n{episode['title']}\n\n"
        f"DURATION:\n{total_dur:.1f}s (9:16 • 1080x1920)\n\n"
        f"DESCRIPTION:\n{episode['description']}\n\n"
        f"TAGS:\n{', '.join(episode.get('tags', []))}\n"
    )
    (out_dir / "metadata.txt").write_text(meta_txt, encoding="utf-8")

    if not args.keep_build:
        shutil.rmtree(build_dir)

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(
        f"\nDONE!\n"
        f"  Video:     {out_mp4} ({size_mb:.2f} MB, {total_dur:.2f}s)\n"
        f"  Visuals:   {ai_video_count} moving AI clip(s), {len(scenes) - ai_video_count} motion_comic scene(s)\n"
        f"  Thumbnail: {out_dir / 'thumbnail.png'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
