"""
services/token_refresh.py — Proactive OAuth token refresh scheduler.

Runs every 6 hours via APScheduler.
Any OAuthToken within TOKEN_REFRESH_DAYS_BEFORE_EXPIRY days of expiry
is silently refreshed in the background using the stored refresh token.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from config import settings
from core.security import decrypt_token, encrypt_token
from database import AsyncSessionLocal
from models import OAuthToken, Platform, SocialAccount

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _refresh_google(token_row: OAuthToken) -> None:
    from services.youtube import refresh_google_token

    refresh_tok = decrypt_token(token_row.refresh_token)
    new_tokens = await refresh_google_token(refresh_tok)

    token_row.access_token = encrypt_token(new_tokens["access_token"])
    if "refresh_token" in new_tokens:
        token_row.refresh_token = encrypt_token(new_tokens["refresh_token"])
    token_row.expires_at = datetime.utcnow() + timedelta(
        seconds=new_tokens.get("expires_in", 3600)
    )
    token_row.updated_at = datetime.utcnow()
    logger.info("Refreshed Google token for account_id=%d", token_row.account_id)


async def _refresh_tiktok(token_row: OAuthToken) -> None:
    from services.tiktok import refresh_tiktok_token

    refresh_tok = decrypt_token(token_row.refresh_token)
    new_tokens = await refresh_tiktok_token(refresh_tok)

    token_row.access_token = encrypt_token(new_tokens["access_token"])
    if "refresh_token" in new_tokens:
        token_row.refresh_token = encrypt_token(new_tokens["refresh_token"])
    token_row.expires_at = datetime.utcnow() + timedelta(
        seconds=new_tokens.get("expires_in", 86400)
    )
    token_row.updated_at = datetime.utcnow()
    logger.info("Refreshed TikTok token for account_id=%d", token_row.account_id)


async def proactive_token_refresh() -> None:
    """
    Called by scheduler every 6 hours.
    Refreshes any token expiring within TOKEN_REFRESH_DAYS_BEFORE_EXPIRY days.
    """
    cutoff = datetime.utcnow() + timedelta(days=settings.TOKEN_REFRESH_DAYS_BEFORE_EXPIRY)
    logger.info("Token refresh job running. cutoff=%s", cutoff.isoformat())

    async with AsyncSessionLocal() as session:
        # Fetch tokens that are near expiry and have a refresh_token
        result = await session.execute(
            select(OAuthToken).where(
                OAuthToken.expires_at <= cutoff,
                OAuthToken.refresh_token.isnot(None),
            )
        )
        tokens = result.scalars().all()
        logger.info("Found %d token(s) to refresh.", len(tokens))

        for token_row in tokens:
            try:
                # Look up the platform via SocialAccount
                acct_result = await session.execute(
                    select(SocialAccount).where(SocialAccount.id == token_row.account_id)
                )
                account = acct_result.scalars().first()
                if not account:
                    continue

                if account.platform == Platform.YOUTUBE:
                    await _refresh_google(token_row)
                elif account.platform == Platform.TIKTOK:
                    await _refresh_tiktok(token_row)
                # Facebook page tokens are long-lived; skip

                session.add(token_row)

            except Exception as exc:
                logger.error(
                    "Failed to refresh token for account_id=%d: %s",
                    token_row.account_id,
                    exc,
                )

        await session.commit()
    logger.info("Token refresh job complete.")


def start_scheduler() -> None:
    scheduler.add_job(
        proactive_token_refresh,
        trigger="interval",
        hours=6,
        id="token_refresh",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("APScheduler started. Token refresh every 6 hours.")


def stop_scheduler() -> None:
    scheduler.shutdown(wait=False)