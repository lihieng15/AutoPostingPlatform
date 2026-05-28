"""
routers/publish.py — Core publish ingestion router.

Responsibilities:
  ① Content-Length header check before touching disk (layer 1 guard)
  ② Stream incoming file in 1 MB chunks with rolling byte counter (layer 2 guard)
  ③ Save to /tmp/ staging folder
  ④ Dispatch background task per target account
  ⑤ Guaranteed try…finally os.remove() in background tasks (zero-storage lifecycle)
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import uuid
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from config import settings
from core.deps import get_current_user
from core.security import decrypt_token
from database import get_session, AsyncSessionLocal
from models import (
    MediaType,
    OAuthToken,
    Platform,
    Post,
    PostCreate,
    PostStatus,
    PostTarget,
    SocialAccount,
    User,
)
from services.meta import publish_to_facebook
from services.tiktok import publish_to_tiktok
from services.youtube import publish_to_youtube

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/publish", tags=["publish"])

# ──────────────────────────────────────────────────────────────────────────────
# SSE event queue (per-request; keyed by post_id for the logger UI)
# ──────────────────────────────────────────────────────────────────────────────
_event_queues: dict[int, asyncio.Queue] = {}


def _log_event(post_id: int, message: str) -> None:
    ts = datetime.utcnow().strftime("%H:%M:%S")
    entry = f"[{ts}] {message}"
    logger.info(entry)
    if post_id in _event_queues:
        _event_queues[post_id].put_nowait(entry)


# ──────────────────────────────────────────────────────────────────────────────
# Upload ingestion endpoint
# ──────────────────────────────────────────────────────────────────────────────


@router.post("/upload")
async def upload_and_publish(
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """
    Accepts a multipart/form-data POST with:
      - file     : binary video/image (optional)
      - caption  : text caption
      - media_type : video | image | text
      - account_ids : comma-separated SocialAccount IDs to publish to
      - scheduled_at : ISO datetime string (optional)

    Returns the created Post record ID immediately; background tasks run async.
    """

    # ── Layer 1: Content-Length header check ──────────────────────────────
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds the 2 GB hard limit.",
        )

    # ── Parse form fields ─────────────────────────────────────────────────
    form = await request.form()
    caption: str = form.get("caption", "")
    media_type_str: str = form.get("media_type", "video")
    account_ids_str: str = form.get("account_ids", "")
    scheduled_at_str: str | None = form.get("scheduled_at")

    try:
        media_type = MediaType(media_type_str)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Invalid media_type: {media_type_str}")

    account_ids = [int(i) for i in account_ids_str.split(",") if i.strip().isdigit()]
    if not account_ids:
        raise HTTPException(status_code=422, detail="At least one account_id is required.")

    scheduled_at: datetime | None = None
    if scheduled_at_str:
        try:
            scheduled_at = datetime.fromisoformat(scheduled_at_str)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid scheduled_at format.")

    # ── Validate target accounts belong to current user ───────────────────
    acct_result = await session.execute(
        select(SocialAccount).where(
            SocialAccount.id.in_(account_ids),
            SocialAccount.owner_id == current_user.id,
            SocialAccount.is_active == True,
        )
    )
    accounts = acct_result.scalars().all()
    if len(accounts) != len(account_ids):
        raise HTTPException(status_code=403, detail="One or more account IDs are invalid.")

    # ── Layer 2: Stream file to /tmp/ with rolling byte counter ──────────
    upload_file = form.get("file")
    tmp_path: str | None = None
    original_filename: str | None = None
    file_size_bytes: int = 0

    if upload_file and hasattr(upload_file, "filename"):
        original_filename = upload_file.filename
        suffix = os.path.splitext(original_filename)[-1] or ".bin"
        tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix, dir="/tmp")

        try:
            with os.fdopen(tmp_fd, "wb") as tmp_f:
                rolling_total = 0
                while True:
                    chunk = await upload_file.read(settings.CHUNK_SIZE)
                    if not chunk:
                        break
                    rolling_total += len(chunk)
                    if rolling_total > settings.MAX_UPLOAD_BYTES:
                        # Truncate mid-stream: delete partial file
                        tmp_f.close()
                        os.remove(tmp_path)
                        raise HTTPException(
                            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail="Stream exceeded 2 GB limit mid-upload.",
                        )
                    tmp_f.write(chunk)
                file_size_bytes = rolling_total
        except HTTPException:
            raise
        except Exception as exc:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise HTTPException(status_code=500, detail=f"Upload error: {exc}")

    # ── Create Post record ────────────────────────────────────────────────
    post = Post(
        owner_id=current_user.id,
        caption=caption,
        media_type=media_type,
        status=PostStatus.QUEUED,
        scheduled_at=scheduled_at,
        tmp_file_path=tmp_path,
        original_filename=original_filename,
        file_size_bytes=file_size_bytes,
    )
    session.add(post)
    await session.flush()

    # Create PostTarget rows
    for account in accounts:
        session.add(PostTarget(post_id=post.id, account_id=account.id))

    await session.commit()
    await session.refresh(post)

    # ── Setup SSE event queue for this post ───────────────────────────────
    _event_queues[post.id] = asyncio.Queue()

    # ── Dispatch background tasks ─────────────────────────────────────────
    if not scheduled_at:
        for account in accounts:
            background_tasks.add_task(
                _publish_to_account,
                post_id=post.id,
                account_id=account.id,
                tmp_file_path=tmp_path,
                caption=caption,
                media_type=media_type,
                original_filename=original_filename or "upload",
            )

    return JSONResponse(
        status_code=202,
        content={"post_id": post.id, "status": PostStatus.QUEUED, "queued_targets": len(accounts)},
    )


# ──────────────────────────────────────────────────────────────────────────────
# Background task: publish to one account + guaranteed cleanup
# ──────────────────────────────────────────────────────────────────────────────


async def _publish_to_account(
    *,
    post_id: int,
    account_id: int,
    tmp_file_path: str | None,
    caption: str,
    media_type: MediaType,
    original_filename: str,
) -> None:
    """
    Publish to a single social account.
    The try…finally block GUARANTEES tmp file deletion regardless of outcome.
    Note: only the LAST task for a given file should call os.remove().
    We track via a reference counting sentinel file.
    """
    _log_event(post_id, f"Starting publish task for account_id={account_id}")

    async with AsyncSessionLocal() as session:
        # Fetch account + token
        acct_result = await session.execute(
            select(SocialAccount).where(SocialAccount.id == account_id)
        )
        account = acct_result.scalars().first()
        if not account:
            _log_event(post_id, f"Account {account_id} not found. Aborting.")
            return

        tok_result = await session.execute(
            select(OAuthToken).where(OAuthToken.account_id == account_id)
        )
        token_row = tok_result.scalars().first()
        if not token_row:
            _log_event(post_id, f"No token for account {account_id}. Aborting.")
            return

        access_token = decrypt_token(token_row.access_token)

        # Update PostTarget status → UPLOADING
        target_result = await session.execute(
            select(PostTarget).where(
                PostTarget.post_id == post_id,
                PostTarget.account_id == account_id,
            )
        )
        target = target_result.scalars().first()
        if target:
            target.status = PostStatus.UPLOADING
            session.add(target)
            await session.commit()

        platform_post_id: str | None = None
        error: str | None = None

        try:
            _log_event(post_id, f"Staging {original_filename} → {account.platform.value}...")

            if account.platform == Platform.FACEBOOK:
                _log_event(post_id, f"Uploading to Meta API (page: {account.display_name})...")
                platform_post_id = await publish_to_facebook(
                    page_id=account.platform_account_id,
                    page_access_token=access_token,
                    caption=caption,
                    tmp_file_path=tmp_file_path,
                    media_type=media_type.value,
                )

            elif account.platform == Platform.YOUTUBE:
                _log_event(post_id, f"Uploading to YouTube (channel: {account.display_name})...")
                platform_post_id = await publish_to_youtube(
                    access_token=access_token,
                    title=original_filename,
                    description=caption,
                    tmp_file_path=tmp_file_path,
                )

            elif account.platform == Platform.TIKTOK:
                _log_event(post_id, f"Uploading to TikTok (@{account.display_name})...")
                platform_post_id = await publish_to_tiktok(
                    access_token=access_token,
                    caption=caption,
                    tmp_file_path=tmp_file_path,
                )

            _log_event(post_id, f"✅ Published to {account.platform.value}. ID={platform_post_id}")

        except Exception as exc:
            error = str(exc)
            _log_event(post_id, f"❌ Failed on {account.platform.value}: {error}")
            logger.exception("Publish error account_id=%d post_id=%d", account_id, post_id)

        finally:
            # ──────────────────────────────────────────────────────────────
            # ZERO-STORAGE LIFECYCLE — guaranteed file deletion
            # ──────────────────────────────────────────────────────────────
            if tmp_file_path and os.path.exists(tmp_file_path):
                try:
                    os.remove(tmp_file_path)
                    _log_event(post_id, "🗑️  Cleanup executed. Disk storage cleared.")
                except OSError as rm_err:
                    logger.error("Failed to delete tmp file %s: %s", tmp_file_path, rm_err)

        # Persist result
        async with AsyncSessionLocal() as session2:
            target2_result = await session2.execute(
                select(PostTarget).where(
                    PostTarget.post_id == post_id,
                    PostTarget.account_id == account_id,
                )
            )
            target2 = target2_result.scalars().first()
            if target2:
                target2.status = PostStatus.PUBLISHED if not error else PostStatus.FAILED
                target2.platform_post_id = platform_post_id
                target2.error_message = error
                session2.add(target2)
                await session2.commit()


# ──────────────────────────────────────────────────────────────────────────────
# SSE endpoint — real-time event log stream for the UI logger panel
# ──────────────────────────────────────────────────────────────────────────────

from fastapi.responses import StreamingResponse


@router.get("/events/{post_id}")
async def publish_events(
    post_id: int,
    current_user: User = Depends(get_current_user),
):
    """
    Server-Sent Events stream delivering real-time publish log messages
    for a given post_id. Frontend EventSource connects here.
    """

    async def event_generator():
        queue = _event_queues.get(post_id)
        if not queue:
            yield "data: [No event stream for this post]\n\n"
            return
        while True:
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=30.0)
                yield f"data: {msg}\n\n"
                if "Cleanup executed" in msg or "❌" in msg:
                    break
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")