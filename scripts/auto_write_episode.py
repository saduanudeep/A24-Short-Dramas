#!/usr/bin/env python3
"""
Automated serialized episode writer for A24 Short Dramas.
Reads story_bible.json, uses Gemini API (GEMINI_API_KEY) to write the next
cliffhanger episode with multi-voice dialogue, generates fallback cinema artwork
(or hooks into paid AI video providers later), and updates story_bible.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drama_visuals import generate_drama_backdrop

GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash",
]


def call_gemini_json(api_key: str, prompt: str) -> dict[str, Any]:
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.72, "responseMimeType": "application/json"},
    }
    body = json.dumps(payload).encode("utf-8")
    last_err: Exception | None = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            txt = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE).strip()
            return json.loads(txt)
        except Exception as exc:
            print(f"  [warn] Gemini {model} failed: {exc}", file=sys.stderr)
            last_err = exc
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:38].rstrip("-") or "next-part"


def build_prompt(bible: dict[str, Any], ep_num: int) -> str:
    return f"""You are the showrunner for a viral YouTube Shorts micro-drama series in pure simple English:

SERIES: {bible['series_title']} (Season {bible['season']})
GENRE: {bible['genre']}
PREMISE: {bible['premise']}
CHARACTERS:
{json.dumps(bible['characters'], indent=2)}

PREVIOUS EPISODES:
{json.dumps(bible['episodes_completed'][-4:], indent=2)}

UPCOMING ARC IDEAS:
{json.dumps(bible.get('upcoming_arc_ideas', []), indent=2)}

WRITE EPISODE {ep_num} (continuing DIRECTLY from the last cliffhanger!).
Rules:
- Pure simple English (global + urban India audience). Short punchy emotional sentences.
- Total spoken words across ALL dialogue lines: **105 to 125 words** (~45–55 seconds!).
- Allowed `character` values: "narrator", "aarav", "rohan", "meera", "assistant".
- EXACTLY 6 scenes:
  - Scene 1 (`animate: true`): 2-second cold-open recap/hook right off last episode's cliffhanger
  - Scene 2–4 (`animate: false`): Escalating conflict, arrogant mistake, emotional stakes
  - Scene 5 (`is_twist: true`, `animate: true`): Jaw-dropping karma / secret reveal moment!
  - Scene 6 (`animate: true`): Chilling cliffhanger setting up Episode {ep_num + 1}!

Return ONLY valid JSON:
{{
  "slug": "short-kebab-episode-slug",
  "title": "Curiosity-gap YouTube Shorts title under 75 chars (include Part {ep_num})",
  "description": "Short gripping summary + 'Watch Part {ep_num + 1} tomorrow at 7 PM IST' + 8 hashtags (#Shorts #ShortDrama #KarmaStory #PlotTwist #TheSilentFounder #A24Dramas ...)",
  "tags": ["8 to 12 tags"],
  "hook_banner": "SHORT 3-5 WORD HOOK",
  "thumbnail_badge": "PART {ep_num} • TWIST",
  "thumbnail_headline": "TWO SHORT\\nHOOK WORDS",
  "thumbnail_subhead": "SHORT PUNCHLINE",
  "episode_summary": "2-sentence summary to save in story_bible.json",
  "next_cliffhanger": "1-sentence cliffhanger note for Episode {ep_num + 1}",
  "scenes": [
    {{
      "mood": "lobby",
      "zoom": "in",
      "is_twist": false,
      "animate": true,
      "characters": ["aarav_ceo", "rohan"],
      "video_prompt": "Photorealistic live-action 9:16 cinema shot for Gemini Omni 1.2 Flash: describe camera movement, facial expressions, lighting, wardrobe, and physics. No text or subtitles.",
      "dialogue": [
        {{"character": "narrator", "text": "Short gripping line."}}
      ]
    }}
  ]
}}

Allowed `mood`: "lobby" | "tension" | "warm" | "reveal" | "cliffhanger".
Allowed `characters` keys (max 2 characters per scene): "aarav_ceo" | "aarav_janitor" | "rohan" | "meera" | "assistant".
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-write next serialized episode using Gemini + story_bible.json.")
    parser.add_argument("--bible", default="story_bible.json")
    parser.add_argument("--episodes-root", default="episodes")
    parser.add_argument("--github-output")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("Error: GEMINI_API_KEY not set.", file=sys.stderr)
        return 1

    bible_path = Path(args.bible)
    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    ep_num = int(bible.get("next_episode_number", len(bible.get("episodes_completed", [])) + 1))

    print(f"[auto_drama] Writing {bible['series_title']} S{bible['season']:02d}E{ep_num:02d}...")
    data = call_gemini_json(api_key, build_prompt(bible, ep_num))
    scenes = data.get("scenes", [])
    if len(scenes) != 6:
        raise ValueError(f"Expected 6 scenes, got {len(scenes)}")

    slug = slugify(data.get("slug") or data.get("title", f"ep{ep_num}"))
    ep_id = f"s{bible['season']:02d}e{ep_num:02d}_{slug}"
    ep_dir = Path(args.episodes_root) / ep_id
    assets = ep_dir / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (ep_dir / "clips").mkdir(parents=True, exist_ok=True)

    out_scenes = []
    for i, sc in enumerate(scenes):
        rel_img = f"assets/scene_{i+1}.jpg"
        generate_drama_backdrop(assets / f"scene_{i+1}.jpg", mood=sc.get("mood", "lobby"), seed=ep_num * 100 + i)
        chars = [str(c).strip().lower() for c in sc.get("characters", []) if str(c).strip()]
        out_scenes.append(
            {
                "image": rel_img,
                "zoom": sc.get("zoom", "in" if i % 2 == 0 else "out"),
                "is_twist": bool(sc.get("is_twist", i == 4)),
                "animate": bool(sc.get("animate", i in {0, 4, 5})),
                "characters": chars,
                "video_prompt": sc.get("video_prompt", ""),
                "dialogue": sc.get("dialogue", []),
            }
        )

    episode = {
        "id": ep_id,
        "episode_number": ep_num,
        "title": str(data["title"]).strip()[:100],
        "description": str(data["description"]).strip(),
        "tags": data.get("tags", []),
        "hook_banner": str(data.get("hook_banner", "")).upper(),
        "thumbnail_scene": 4,
        "thumbnail_badge": str(data.get("thumbnail_badge", f"PART {ep_num}")).upper(),
        "thumbnail_headline": str(data.get("thumbnail_headline", "WAIT FOR IT")).upper(),
        "thumbnail_subhead": str(data.get("thumbnail_subhead", f"PART {ep_num + 1} TOMORROW")).upper(),
        "next_episode_banner": f"PART {ep_num + 1} TOMORROW • 7 PM IST",
        "comment_cta": f"COMMENT 'PART {ep_num + 1}' TO UNLOCK THE NEXT TWIST!",
        "scenes": out_scenes,
    }
    (ep_dir / "episode.json").write_text(json.dumps(episode, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Update persistent story bible so the next episode remembers everything
    bible.setdefault("episodes_completed", []).append(
        {
            "episode": ep_num,
            "id": ep_id,
            "title": episode["title"],
            "summary": data.get("episode_summary", ""),
            "cliffhanger": data.get("next_cliffhanger", ""),
        }
    )
    bible["next_episode_number"] = ep_num + 1
    bible_path.write_text(json.dumps(bible, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"  Created: {ep_dir} | Title: {episode['title']}")
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as f:
            f.write(f"episode_dir={ep_dir.as_posix()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
