"""
services/youtube.py — YouTube Shorts / video resumable upload service.

Google's resumable upload protocol:
  1. POST to initiate → receive upload URI (Location header)
  2. PUT chunks to that URI until complete
  3. Final 200/201 response contains the video resource
"""

from __future__ import annotations

import json
import logging
import os

import httpx

logger = logging.getLogger(__name__)

YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
CHUNK_SIZE = 8 * 1024 * 1024   # 8 MB — must be multiple of 256 KB


async def publish_to_youtube(
    *,
    access_token: str,
    title: str,
    description: str,
    tmp_file_path: str,
    tags: list[str] | None = None,
    made_for_kids: bool = False,
    privacy: str = "public",
) -> str:
    """
    Upload a video to YouTube using the resumable upload protocol.
    Returns the YouTube video ID on success.
    """
    file_size = os.path.getsize(tmp_file_path)
    headers_auth = {"Authorization": f"Bearer {access_token}"}

    metadata = {
        "snippet": {
            "title": title[:100],         # YT title limit
            "description": description,
            "tags": tags or [],
            "categoryId": "22",            # "People & Blogs" — change as needed
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": made_for_kids,
        },
    }

    async with httpx.AsyncClient(timeout=None) as client:
        # ── Step 1: Initiate upload session ───────────────────────────────
        init_resp = await client.post(
            YT_UPLOAD_URL,
            params={"uploadType": "resumable", "part": "snippet,status"},
            headers={
                **headers_auth,
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "video/*",
                "X-Upload-Content-Length": str(file_size),
            },
            content=json.dumps(metadata).encode(),
        )
        init_resp.raise_for_status()
        upload_uri = init_resp.headers.get("Location")
        if not upload_uri:
            raise ValueError("YouTube did not return an upload URI")
        logger.info("YouTube resumable URI obtained.")

        # ── Step 2: Upload in chunks ───────────────────────────────────────
        with open(tmp_file_path, "rb") as f:
            start = 0
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break
                end = start + len(chunk) - 1
                content_range = f"bytes {start}-{end}/{file_size}"

                logger.info("YouTube upload: %s", content_range)

                put_resp = await client.put(
                    upload_uri,
                    headers={
                        "Content-Length": str(len(chunk)),
                        "Content-Range": content_range,
                    },
                    content=chunk,
                )

                # 308 Resume Incomplete → keep going
                # 200/201 → done
                if put_resp.status_code in (200, 201):
                    video_data = put_resp.json()
                    video_id = video_data["id"]
                    logger.info("YouTube upload complete. video_id=%s", video_id)
                    return video_id
                elif put_resp.status_code == 308:
                    # Advance start offset from Range response header
                    range_header = put_resp.headers.get("Range", f"bytes=0-{end}")
                    start = int(range_header.split("-")[1]) + 1
                else:
                    put_resp.raise_for_status()

    raise RuntimeError("YouTube upload loop exited without completion")


async def refresh_google_token(refresh_token: str) -> dict:
    """Exchange a Google refresh token for a new access token."""
    from config import settings

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        resp.raise_for_status()
        return resp.json()
