# Locked Character Reference Portraits

These portrait images keep your main cast's **face, age, hair, and wardrobe consistent** across every episode when generating moving AI video with **Gemini Omni 1.2 Flash** (`gemini-omni-1.2-flash`).

## Expected filenames

| Character | File | Role in *The Silent Founder* | Status |
| --- | --- | --- | --- |
| Aarav (Founder / CEO) | `aarav_ceo.jpg` | Sharp charcoal-black suit, calm poised South Asian man (50s) | Added |
| Aarav (Undercover Janitor) | `aarav_janitor.jpg` | Same man in a faded grey lobby janitor uniform | Add portrait |
| Rohan (Arrogant VP) | `rohan.jpg` | Sleek navy suit, smug smile, South Asian man (30s) | Add portrait |
| Meera (Kind Analyst) | `meera.jpg` | Simple dark blazer, warm expression, South Asian woman (20s) | Add portrait |

## How Gemini Omni uses these files

- Each episode scene lists the characters present in `"characters": ["aarav", "rohan"]`.
- `scripts/video_providers.py` automatically sends matching portrait(s) from this folder (up to **6 reference images per request**, max 3 per character) alongside the scene prompt to `POST https://generativelanguage.googleapis.com/v1beta/interactions`.
- For scenes where Aarav is undercover (lobby, stairwell), use `"aarav_janitor"` in `"characters"`; for boardroom / reveal scenes, use `"aarav_ceo"` (or `"aarav"`).

## Tips for uploading your own portraits
- Clear front-facing or 3/4 portrait, neutral/cinematic lighting, no text or watermarks.
- JPEG or PNG, ideally 3:4 or 9:16 portrait orientation (under 2 MB each keeps API payloads fast).
- Keep the exact filenames above so workflows pick them up automatically.
