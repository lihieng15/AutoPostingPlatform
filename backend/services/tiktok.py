"""
services/tiktok.py — TikTok Content Posting API (Direct Post) service.

Flow:
  1. POST /v2/post/publish/video/init/   → get upload_url + publish_id
  2. PUT binary video data to upload_url (chunked)
  3. The video moves through TikTok's processing pipeline automatically
"""

from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger(__name__)

TIKTOK_API = "https://open.tiktokapis.com/v2"
CHUNK_SIZE = 5 * 1024 * 1024   # 5 MB chunks


async def publish_to_tiktok(
    *,
    access_token: str,
    caption: str,
    tmp_file_path: str,
    privacy_level: str = "PUBLIC_TO_EVERYONE",
    disable_duet: bool = False,
    disable_stitch: bool = False,
    disable_comment: bool = False,
) -> str:
    """
    Upload video to TikTok using the Direct Post API.
    Returns the publish_id on success.
    """
    file_size = os.path.getsize(tmp_file_path)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=UTF-8",
    }

    async with httpx.AsyncClient(timeout=None) as client:
        # ── Step 1: Init upload ────────────────────────────────────────────
        init_payload = {
            "post_info": {
                "title": caption[:2200],       # TikTok caption limit
                "privacy_level": privacy_level,
                "disable_duet": disable_duet,
                "disable_stitch": disable_stitch,
                "disable_comment": disable_comment,
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": file_size,
                "chunk_size": CHUNK_SIZE,
                "total_chunk_count": _chunk_count(file_size),
            },
        }

        init_resp = await client.post(
            f"{TIKTOK_API}/post/publish/video/init/",
            headers=headers,
            json=init_payload,
        )
        init_resp.raise_for_status()
        data = init_resp.json().get("data", {})
        upload_url = data["upload_url"]
        publish_id = data["publish_id"]
        logger.info("TikTok upload init. publish_id=%s", publish_id)

        # ── Step 2: Upload chunks ──────────────────────────────────────────
        with open(tmp_file_path, "rb") as f:
            chunk_index = 0
            offset = 0
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break
                end = offset + len(chunk) - 1
                logger.info("TikTok chunk %d: bytes %d-%d/%d", chunk_index, offset, end, file_size)

                put_resp = await client.put(
                    upload_url,
                    headers={
                        "Content-Range": f"bytes {offset}-{end}/{file_size}",
                        "Content-Length": str(len(chunk)),
                        "Content-Type": "video/mp4",
                    },
                    content=chunk,
                )
                put_resp.raise_for_status()
                offset = end + 1
                chunk_index += 1

        logger.info("TikTok upload complete. publish_id=%s", publish_id)
        return publish_id


async def refresh_tiktok_token(refresh_token: str) -> dict:
    """Exchange a TikTok refresh token for a new access/refresh token pair."""
    from config import settings

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            "https://open.tiktokapis.com/v2/oauth/token/",
            data={
                "client_key": settings.TIKTOK_CLIENT_KEY,
                "client_secret": settings.TIKTOK_CLIENT_SECRET,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        return resp.json().get("data", {})


def _chunk_count(file_size: int) -> int:
    count = file_size // CHUNK_SIZE
    if file_size % CHUNK_SIZE:
        count += 1
    return count
