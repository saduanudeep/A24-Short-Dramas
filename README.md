# A24 Short Dramas — Serialized AI Micro-Drama Pipeline

Daily serialized **Karma / Secret-Identity Twist Micro-Dramas** in pure simple English — built for **binge-watching, repeat views, cliffhangers, and YouTube monetization safety**.

- **Schedule:** Daily at **7:00 PM IST (`13:30 UTC`)** via [`.github/workflows/daily_drama.yml`](.github/workflows/daily_drama.yml)
- **Season 1:** *The Silent Founder* (tracked persistently inside [`story_bible.json`](story_bible.json) so every episode picks up directly from the previous cliffhanger!)
- **Multi-Voice Acting:** Distinct Edge TTS voices & speaker-colored captions for `NARRATOR`, `AARAV`, `ROHAN`, `MEERA`, and `ASSISTANT`
- **Realistic Moving AI Video (Hybrid Mode):** Pre-wired for **Google Gemini Omni 1.2 Flash** (`gemini-omni-1.2-flash`) via the v1beta Interactions API using your existing `GEMINI_API_KEY` — supports up to **6 locked character reference portraits** from [`characters/`](characters/README.md)!

> **Important API note (Dec 2026):** Google shut down **Veo 3.1 Preview** (`veo-3.1-*-preview`) in the Gemini API on **October 22, 2026**. The active official replacement on the same `GEMINI_API_KEY` is **`gemini-omni-1.2-flash`** (cheaper, native 9:16 vertical video, up to 6 character reference images). If someone sets `VIDEO_PROVIDER=veo`, it redirects automatically to `gemini-omni-1.2-flash`.

## How Hybrid Mode Saves ~60% on Video Cost

By default (`hybrid_mode: true` in [`config/series.json`](config/series.json)), only the **3 highest-impact scenes** per episode generate moving AI video:
- **Scene 1** (Hook — first 3 seconds)
- **Scene 5** (Plot Twist reveal)
- **Scene 6** (Cliffhanger ending)

Scenes 2–4 use cinematic `motion_comic` stills with Ken Burns motion, dialogue acting, music, and SFX.

| Resolution | Rate (`gemini-omni-1.2-flash`) | Hybrid 3 scenes (~21–24s) | Full 6 scenes (~48s) |
| --- | --- | --- | --- |
| `360p` (draft) | ~$0.023 / sec | **~$0.48–$0.55** (~₹40–₹48) | ~$1.10 |
| `720p` (default) | ~$0.070 / sec | **~$1.47–$1.68** (~₹125–₹145) | ~$3.36 |
| `1080p` | ~$0.104 / sec | **~$2.18–$2.50** (~₹185–₹215) | ~$4.99 |

> **Active default:** Free **`motion_comic`** mode is currently enabled so your daily **7:00 PM IST** run never calls paid APIs or hits billing errors. When you're ready to switch to moving AI video later, simply enable billing on Google AI Studio and set the GitHub variable `VIDEO_PROVIDER=gemini_omni` — no code changes needed!

## Enable Moving AI Video Later (2 Minutes)

1. Open **Google AI Studio** → **API keys** → enable **Pay-as-you-go / Billing** on the project that owns your `GEMINI_API_KEY`.
2. Add the remaining actor portraits in [`characters/`](characters/README.md) (`aarav_janitor.jpg`, `rohan.jpg`, `meera.jpg` — `aarav_ceo.jpg` is already included!).
3. Add GitHub **Repository Variables** (**Settings → Secrets and variables → Actions → Variables**):
   - `VIDEO_PROVIDER`: `gemini_omni` *(currently defaults to `motion_comic` = free)*
   - `VIDEO_RESOLUTION`: `720p` *(default)*, `360p` *(cheaper drafts)*, or `1080p`
   - `VIDEO_HYBRID_MODE`: `true` *(default, 3 clips/ep)* or `false` *(all 6 clips/ep)*

## Zero-Cost Manual Clip Override (Google Vids / Flow)

Want free moving clips without turning on paid API billing? Generate clips manually (e.g. in **Google Vids** or Flow) and drop them into:
```text
episodes/<episode_id>/clips/scene_1.mp4
episodes/<episode_id>/clips/scene_5.mp4
episodes/<episode_id>/clips/scene_6.mp4
```
The renderer uses local MP4s in `clips/` **automatically** before calling any paid API!

## One-Time Setup on GitHub Secrets

Under **Settings → Secrets and variables → Actions → Repository secrets**:
- `GEMINI_API_KEY` *(auto-writes episodes + calls `gemini-omni-1.2-flash` when billing is enabled)*
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`

## Local Render
```bash
pip install -r requirements.txt
python3 -u scripts/render_drama.py episodes/s01e01_the-silent-founder
```
