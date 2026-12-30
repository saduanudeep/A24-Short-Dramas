#!/usr/bin/env python3
"""YouTube Data API v3 uploader for A24 Short Dramas (Category 24 = Entertainment)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
TOKEN_URI = "https://oauth2.googleapis.com/token"


def get_youtube_client(secrets_path: Path, token_path: Path):
    cid = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    csec = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if cid and csec and rtok:
        creds = Credentials(token=None, refresh_token=rtok, token_uri=TOKEN_URI, client_id=cid, client_secret=csec, scopes=SCOPES)
        creds.refresh(Request())
        return build("youtube", "v3", credentials=creds)

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES) if token_path.exists() else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not secrets_path.exists():
                raise FileNotFoundError(f"Missing {secrets_path} or YOUTUBE_* env vars.")
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
            creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("episode_dir", nargs="?")
    parser.add_argument("--setup-auth", action="store_true")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--secrets", default="client_secrets.json")
    parser.add_argument("--token", default="token.json")
    args = parser.parse_args()

    if args.setup_auth:
        flow = InstalledAppFlow.from_client_secrets_file(args.secrets, SCOPES)
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
        Path(args.token).write_text(creds.to_json(), encoding="utf-8")
        print("Saved token.json. Copy client_id, client_secret, refresh_token into GitHub Secrets.")
        return 0

    if not args.episode_dir:
        parser.error("episode_dir required")

    ep_dir = Path(args.episode_dir).resolve()
    ep = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    video = ep_dir / "output" / "short.mp4"
    thumb = ep_dir / "output" / "thumbnail.png"

    yt = get_youtube_client(Path(args.secrets), Path(args.token))
    body = {
        "snippet": {
            "title": ep["title"][:100],
            "description": ep["description"][:5000],
            "tags": ep.get("tags", []),
            "categoryId": "24",  # Entertainment
            "defaultLanguage": "en",
        },
        "status": {"privacyStatus": args.privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video), chunksize=-1, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    print(f"Uploaded! Studio URL: https://studio.youtube.com/video/{vid}/edit")
    print(f"Watch URL:  https://youtube.com/shorts/{vid}")
    if thumb.exists():
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/png")).execute()
            print("Custom thumbnail uploaded.")
        except HttpError as exc:
            print(f"[warn] Thumbnail skipped ({exc.reason})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
