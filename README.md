# A24 Short Dramas — Serialized AI Micro-Drama Pipeline

Daily serialized **Karma / Secret-Identity Twist Micro-Dramas** in pure simple English — built for **binge-watching, repeat views, cliffhangers, and YouTube monetization safety**.

- **Schedule:** Daily at **7:00 PM IST (`13:30 UTC`)** via [`.github/workflows/daily_drama.yml`](.github/workflows/daily_drama.yml)
- **Season 1:** *The Silent Founder* (tracked persistently inside [`story_bible.json`](story_bible.json) so every episode picks up directly from the previous cliffhanger!)
- **Multi-Voice Acting:** Distinct Edge TTS voices & subtitle colors for `NARRATOR`, `AARAV`, `ROHAN`, `MEERA`, and `ASSISTANT`
- **Pluggable AI Video Providers:** Works **free right now** in `motion_comic` mode (cinematic stills + zoom-punch + `xfade` + thriller score + heartbeat/riser/slam SFX), and is pre-wired in [`scripts/video_providers.py`](scripts/video_providers.py) for paid video APIs (**Google Veo**, **Kling**, **Replicate**, **Runway**) whenever you want to upgrade!

## One-Time Setup on GitHub Secrets
Add these under **Settings → Secrets and variables → Actions → Repository secrets** (you can reuse the exact same secrets you already created for `A24-Creations`!):
- `GEMINI_API_KEY` *(required for auto-writing Part 2, Part 3, ...)*
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`

## Upgrading to Paid Moving AI Video Later
When you're ready to connect a paid AI video API:
1. Add one secret in GitHub: `VEO_API_KEY`, `KLING_API_KEY`, `REPLICATE_API_TOKEN`, or `RUNWAY_API_KEY`.
2. Add a Repository **Variable** named `VIDEO_PROVIDER` set to `veo`, `kling`, `replicate`, or `runway`.
3. Wire the provider's HTTP endpoint payload inside [`scripts/video_providers.py`](scripts/video_providers.py) — every scene's `episode.json` already saves a rich cinematic `video_prompt` ready to send!

## Local Render
```bash
pip install -r requirements.txt
python3 -u scripts/render_drama.py episodes/s01e01_the-silent-founder
```
