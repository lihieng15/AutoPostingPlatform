"""
routers/manual_token.py — Manually add a social account using a direct access token.
No OAuth flow needed. User pastes token from Graph API Explorer or any source.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from core.deps import get_current_user
from core.security import encrypt_token
from database import get_session
from models import OAuthToken, Platform, SocialAccount, User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/accounts", tags=["accounts"])


class ManualTokenRequest(BaseModel):
    platform:     Platform
    access_token: str
    # Optional — if not provided we fetch from the platform API
    account_name: str = ""
    account_id:   str = ""


async def _first(session, stmt):
    result = await session.execute(stmt)
    return result.scalars().first()


@router.post("/connect-token")
async def connect_with_token(
    body: ManualTokenRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """
    Connect a social account by pasting an access token directly.
    No OAuth dance required.
    """
    if body.platform == Platform.FACEBOOK:
        return await _connect_facebook_token(
            session, current_user.id, body.access_token
        )
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Manual token connection not yet supported for {body.platform}"
        )


async def _connect_facebook_token(session, owner_id: int, token: str) -> dict:
    """
    Given a User Access Token or Page Access Token:
    1. Try /me/accounts to get all managed pages
    2. Store each page with its page-level token
    """
    saved_accounts = []

    async with httpx.AsyncClient(timeout=15) as client:
        # First try to get pages from user token
        pages_resp = await client.get(
            "https://graph.facebook.com/v20.0/me/accounts",
            params={
                "access_token": token,
                "fields": "id,name,access_token,picture",
            },
        )

        if pages_resp.status_code == 200:
            pages = pages_resp.json().get("data", [])

            for page in pages:
                # Check if account already exists
                existing = await _first(
                    session,
                    select(SocialAccount).where(
                        SocialAccount.owner_id == owner_id,
                        SocialAccount.platform == Platform.FACEBOOK,
                        SocialAccount.platform_account_id == page["id"],
                    ),
                )

                if not existing:
                    account = SocialAccount(
                        owner_id=owner_id,
                        platform=Platform.FACEBOOK,
                        platform_account_id=page["id"],
                        display_name=page["name"],
                        profile_picture_url=page.get("picture", {}).get("data", {}).get("url"),
                        is_active=True,
                    )
                    session.add(account)
                    await session.flush()
                else:
                    account = existing

                # Upsert token
                tok = await _first(
                    session,
                    select(OAuthToken).where(OAuthToken.account_id == account.id),
                )
                if not tok:
                    tok = OAuthToken(account_id=account.id)
                    session.add(tok)

                # Use page-specific token if available, else user token
                page_token = page.get("access_token", token)
                tok.access_token = encrypt_token(page_token)
                tok.refresh_token = None
                tok.expires_at    = None   # Page tokens are long-lived
                tok.scope         = "pages_manage_posts,pages_read_engagement"
                tok.updated_at    = datetime.utcnow()

                saved_accounts.append(page["name"])

            await session.commit()

            if saved_accounts:
                return {
                    "success": True,
                    "message": f"Connected {len(saved_accounts)} Facebook Page(s)",
                    "accounts": saved_accounts,
                }
            else:
                # Token might be a page token directly, not a user token
                # Try to get page info directly
                me_resp = await client.get(
                    "https://graph.facebook.com/v20.0/me",
                    params={"access_token": token, "fields": "id,name,picture"},
                )
                if me_resp.status_code == 200:
                    me = me_resp.json()
                    existing = await _first(
                        session,
                        select(SocialAccount).where(
                            SocialAccount.owner_id == owner_id,
                            SocialAccount.platform == Platform.FACEBOOK,
                            SocialAccount.platform_account_id == me["id"],
                        ),
                    )
                    if not existing:
                        account = SocialAccount(
                            owner_id=owner_id,
                            platform=Platform.FACEBOOK,
                            platform_account_id=me["id"],
                            display_name=me.get("name", "My Page"),
                            profile_picture_url=me.get("picture", {}).get("data", {}).get("url"),
                            is_active=True,
                        )
                        session.add(account)
                        await session.flush()
                    else:
                        account = existing

                    tok = await _first(
                        session,
                        select(OAuthToken).where(OAuthToken.account_id == account.id),
                    )
                    if not tok:
                        tok = OAuthToken(account_id=account.id)
                        session.add(tok)

                    tok.access_token = encrypt_token(token)
                    tok.updated_at   = datetime.utcnow()
                    await session.commit()

                    return {
                        "success": True,
                        "message": f"Connected page: {me.get('name')}",
                        "accounts": [me.get("name")],
                    }

                raise HTTPException(
                    status_code=400,
                    detail="No pages found for this token. Make sure you manage at least one Facebook Page."
                )

        else:
            error = pages_resp.json().get("error", {})
            raise HTTPException(
                status_code=400,
                detail=f"Facebook API error: {error.get('message', pages_resp.text)}"
            )