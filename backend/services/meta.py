"""
services/meta.py — Facebook/Meta publishing service.

Supports:
  - Photo posts  →  /{page_id}/photos
  - Video posts  →  /{page_id}/videos  (chunked resumable upload)
  - Text-only    →  /{page_id}/feed
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

META_GRAPH = "https://graph.facebook.com/v20.0"


async def publish_to_facebook(
    *,
    page_id: str,
    page_access_token: str,
    caption: str,
    tmp_file_path: str | None,
    media_type: str,
) -> str:
    """
    Publish content to a Facebook Page.
    Returns the platform post ID on success; raises on failure.
    """
    async with httpx.AsyncClient(timeout=120.0) as client:
        if not tmp_file_path or media_type == "text":
            return await _post_text(client, page_id, page_access_token, caption)
        elif media_type == "image":
            return await _post_photo(client, page_id, page_access_token, caption, tmp_file_path)
        else:
            return await _post_video(client, page_id, page_access_token, caption, tmp_file_path)


async def _post_text(client, page_id, token, caption) -> str:
    resp = await client.post(
        f"{META_GRAPH}/{page_id}/feed",
        data={"message": caption, "access_token": token},
    )
    resp.raise_for_status()
    return resp.json()["id"]


async def _post_photo(client, page_id, token, caption, file_path) -> str:
    with open(file_path, "rb") as f:
        resp = await client.post(
            f"{META_GRAPH}/{page_id}/photos",
            data={"caption": caption, "access_token": token},
            files={"source": f},
        )
    resp.raise_for_status()
    return resp.json()["id"]


async def _post_video(client, page_id, token, caption, file_path) -> str:
    """
    Facebook resumable video upload:
    1. Initialize upload session
    2. Upload file in 10 MB chunks
    3. Publish with metadata
    """
    file_size = os.path.getsize(file_path)
    CHUNK = 10 * 1024 * 1024  # 10 MB

    # Step 1: Start upload session
    start_resp = await client.post(
        f"https://graph-video.facebook.com/v20.0/{page_id}/videos",
        data={
            "upload_phase": "start",
            "file_size": file_size,
            "access_token": token,
        },
    )
    start_resp.raise_for_status()
    session_data = start_resp.json()
    upload_session_id = session_data["upload_session_id"]
    video_id = session_data["video_id"]

    logger.info("Meta upload session started: %s (video_id=%s)", upload_session_id, video_id)

    # Step 2: Transfer chunks
    with open(file_path, "rb") as f:
        offset = 0
        while True:
            chunk = f.read(CHUNK)
            if not chunk:
                break
            transfer_resp = await client.post(
                f"https://graph-video.facebook.com/v20.0/{page_id}/videos",
                data={
                    "upload_phase": "transfer",
                    "upload_session_id": upload_session_id,
                    "start_offset": offset,
                    "access_token": token,
                },
                files={"video_file_chunk": chunk},
            )
            transfer_resp.raise_for_status()
            next_offset = transfer_resp.json().get("start_offset", offset + len(chunk))
            logger.info("Meta chunk uploaded. offset=%d → %d", offset, next_offset)
            offset = int(next_offset)

    # Step 3: Finish (publish)
    finish_resp = await client.post(
        f"https://graph-video.facebook.com/v20.0/{page_id}/videos",
        data={
            "upload_phase": "finish",
            "upload_session_id": upload_session_id,
            "description": caption,
            "access_token": token,
        },
    )
    finish_resp.raise_for_status()

    logger.info("Meta video published. video_id=%s", video_id)
    return video_id
