"""
routers/auth.py — OAuth2 routes for Meta, Google, TikTok + internal login/register.
After OAuth callback, redirects to a local success page instead of frontend URL.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse, HTMLResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from config import settings
from core.security import (
    create_access_token,
    encrypt_token,
    hash_password,
    verify_password,
)
from database import get_session
from models import OAuthToken, Platform, SocialAccount, User, UserCreate

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


# ── Success page shown after OAuth ────────────────────────────────────────────

SUCCESS_HTML = """
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <title>Connected!</title>
  <style>
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{
      font-family: 'Segoe UI', sans-serif;
      background: #0d0f12;
      color: #e8eaf0;
      display: flex;
      align-items: center;
      justify-content: center;
      height: 100vh;
    }}
    .card {{
      background: #111318;
      border: 1px solid #1e2128;
      border-radius: 16px;
      padding: 40px 48px;
      text-align: center;
      max-width: 420px;
    }}
    .icon {{ font-size: 52px; margin-bottom: 16px; }}
    h1 {{ font-size: 22px; font-weight: 700; color: #f0f2f5; margin-bottom: 8px; }}
    p {{ font-size: 14px; color: #636878; line-height: 1.6; }}
    .platform {{
      display: inline-block;
      background: {bg};
      color: {color};
      border: 1px solid {border};
      border-radius: 20px;
      padding: 4px 14px;
      font-size: 12px;
      font-weight: 600;
      margin: 12px 0 16px;
    }}
    .hint {{
      margin-top: 20px;
      font-size: 12px;
      color: #3a3f4f;
    }}
  </style>
</head>
<body>
  <div class="card">
    <div class="icon">✅</div>
    <h1>Account Connected!</h1>
    <div class="platform">{platform_label}</div>
    <p>{message}</p>
    <p class="hint">You can close this tab and go back to OmniPublish Studio.<br>
    Click <strong>🔄 Refresh</strong> in the app to see your account.</p>
  </div>
</body>
</html>
"""

ERROR_HTML = """
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <title>Connection Failed</title>
  <style>
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{
      font-family: 'Segoe UI', sans-serif;
      background: #0d0f12;
      color: #e8eaf0;
      display: flex;
      align-items: center;
      justify-content: center;
      height: 100vh;
    }}
    .card {{
      background: #111318;
      border: 1px solid #2a1515;
      border-radius: 16px;
      padding: 40px 48px;
      text-align: center;
      max-width: 480px;
    }}
    .icon {{ font-size: 52px; margin-bottom: 16px; }}
    h1 {{ font-size: 22px; font-weight: 700; color: #f87171; margin-bottom: 12px; }}
    p {{ font-size: 13px; color: #636878; line-height: 1.6; }}
    pre {{
      background: #0a0c0f;
      border: 1px solid #1e2128;
      border-radius: 8px;
      padding: 12px;
      font-size: 11px;
      color: #f87171;
      text-align: left;
      margin-top: 16px;
      overflow-x: auto;
      white-space: pre-wrap;
    }}
  </style>
</head>
<body>
  <div class="card">
    <div class="icon">❌</div>
    <h1>Connection Failed</h1>
    <p>{message}</p>
    <pre>{detail}</pre>
    <p style="margin-top:16px; font-size:12px; color:#3a3f4f;">Close this tab and try again from the app.</p>
  </div>
</body>
</html>
"""


def success_page(platform: str, message: str) -> HTMLResponse:
    styles = {
        "facebook": ("#1877F2", "rgba(24,119,242,0.15)", "rgba(24,119,242,0.4)", "Facebook"),
        "youtube":  ("#FF0000", "rgba(255,0,0,0.12)",   "rgba(255,0,0,0.35)",   "YouTube"),
        "tiktok":   ("#E8FF5A", "rgba(232,255,90,0.10)","rgba(232,255,90,0.3)", "TikTok"),
    }
    color, bg, border, label = styles.get(platform, ("#E8FF5A", "#1a1d24", "#2a2e38", platform))
    html = SUCCESS_HTML.format(
        color=color, bg=bg, border=border,
        platform_label=label,
        message=message,
    )
    return HTMLResponse(content=html)


def error_page(message: str, detail: str = "") -> HTMLResponse:
    html = ERROR_HTML.format(message=message, detail=detail)
    return HTMLResponse(content=html, status_code=400)


# ── Helper ────────────────────────────────────────────────────────────────────

async def _first(session: AsyncSession, stmt):
    result = await session.execute(stmt)
    return result.scalars().first()


# ── Internal auth ─────────────────────────────────────────────────────────────

@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(body: UserCreate, session: AsyncSession = Depends(get_session)):
    existing = await _first(session, select(User).where(User.email == body.email))
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        email=body.email,
        full_name=body.full_name,
        hashed_password=hash_password(body.password),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return {"id": user.id, "email": user.email}


@router.post("/login")
async def login(
    form: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_session),
):
    user = await _first(session, select(User).where(User.email == form.username))
    if not user or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    token = create_access_token({"sub": str(user.id)})
    return {"access_token": token, "token_type": "bearer"}


# ── Upsert helper ─────────────────────────────────────────────────────────────

async def _upsert_account_and_token(
    *, session, owner_id, platform, platform_account_id,
    display_name, profile_picture_url, access_token,
    refresh_token, expires_at, scope, raw_metadata,
) -> SocialAccount:
    account = await _first(
        session,
        select(SocialAccount).where(
            SocialAccount.owner_id == owner_id,
            SocialAccount.platform == platform,
            SocialAccount.platform_account_id == platform_account_id,
        ),
    )
    if not account:
        account = SocialAccount(
            owner_id=owner_id, platform=platform,
            platform_account_id=platform_account_id,
            display_name=display_name,
            profile_picture_url=profile_picture_url,
        )
        session.add(account)
        await session.flush()

    tok = await _first(session, select(OAuthToken).where(OAuthToken.account_id == account.id))
    if not tok:
        tok = OAuthToken(account_id=account.id)
        session.add(tok)

    tok.access_token  = encrypt_token(access_token)
    tok.refresh_token = encrypt_token(refresh_token) if refresh_token else None
    tok.expires_at    = expires_at
    tok.scope         = scope
    tok.raw_metadata  = json.dumps(raw_metadata) if raw_metadata else None
    tok.updated_at    = datetime.utcnow()

    await session.commit()
    return account


async def _get_or_create_user(session, email: str, full_name: str = "") -> User:
    """Find user by email or create a new one linked to the admin account."""
    user = await _first(session, select(User).where(User.email == email))
    if not user:
        # Link to first admin user if exists, otherwise create standalone
        admin = await _first(session, select(User).where(User.email == "admin@local.com"))
        if admin:
            return admin   # attach social accounts to the admin user

        user = User(
            email=email,
            full_name=full_name,
            hashed_password=hash_password("placeholder"),
        )
        session.add(user)
        await session.flush()
    return user


# ── META / FACEBOOK ───────────────────────────────────────────────────────────

META_AUTH_URL  = "https://www.facebook.com/v20.0/dialog/oauth"
META_TOKEN_URL = "https://graph.facebook.com/v20.0/oauth/access_token"
# Only use scopes that don't require App Review
# pages_manage_posts and email require review — excluded for dev/local use
META_SCOPES = "public_profile,pages_show_list,pages_read_engagement"


@router.get("/meta/login")
async def meta_login():
    params = {
        "client_id":     settings.META_APP_ID,
        "redirect_uri":  settings.META_REDIRECT_URI,
        "scope":         META_SCOPES,
        "response_type": "code",
    }
    return RedirectResponse(f"{META_AUTH_URL}?{urlencode(params)}")


@router.get("/meta/callback")
async def meta_callback(
    request: Request,
    session: AsyncSession = Depends(get_session),
    code: str = None,
    error: str = None,
    error_description: str = None,
):
    # User denied permission
    if error:
        return error_page(
            "Facebook login was cancelled or denied.",
            f"{error}: {error_description or ''}"
        )

    if not code:
        return error_page("No authorization code received from Facebook.")

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            # Exchange code for user access token
            token_resp = await client.get(
                META_TOKEN_URL,
                params={
                    "client_id":     settings.META_APP_ID,
                    "client_secret": settings.META_APP_SECRET,
                    "redirect_uri":  settings.META_REDIRECT_URI,
                    "code":          code,
                },
            )
            if token_resp.status_code != 200:
                return error_page(
                    "Failed to exchange code for token.",
                    token_resp.text
                )
            user_access_token = token_resp.json().get("access_token", "")

            # Get user info
            me_resp = await client.get(
                "https://graph.facebook.com/v20.0/me",
                params={"access_token": user_access_token, "fields": "id,email,name"},
            )
            me = me_resp.json()

            # Get managed pages
            pages_resp = await client.get(
                "https://graph.facebook.com/v20.0/me/accounts",
                params={
                    "access_token": user_access_token,
                    "fields": "id,name,picture,access_token",
                },
            )
            pages = pages_resp.json().get("data", [])

        user = await _get_or_create_user(
            session,
            email=me.get("email", f"fb_{me.get('id')}@omnipublish.local"),
            full_name=me.get("name", ""),
        )

        saved = 0
        for page in pages:
            await _upsert_account_and_token(
                session=session,
                owner_id=user.id,
                platform=Platform.FACEBOOK,
                platform_account_id=page["id"],
                display_name=page["name"],
                profile_picture_url=page.get("picture", {}).get("data", {}).get("url"),
                access_token=page["access_token"],
                refresh_token=None,
                expires_at=None,
                scope=META_SCOPES,
                raw_metadata={"user_fb_id": me.get("id")},
            )
            saved += 1

        if saved == 0:
            return error_page(
                "No Facebook Pages found.",
                "Make sure your Facebook account manages at least one Page.\n"
                "Personal profiles are not supported — you need a Facebook Page."
            )

        return success_page(
            "facebook",
            f"Successfully connected {saved} Facebook Page(s).\n"
            f"Logged in as: {me.get('name', 'Unknown')}"
        )

    except Exception as e:
        logger.exception("Meta OAuth error")
        return error_page("An unexpected error occurred.", str(e))


# ── GOOGLE / YOUTUBE ──────────────────────────────────────────────────────────

GOOGLE_AUTH_URL  = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_SCOPES    = "https://www.googleapis.com/auth/youtube.upload openid email profile"


@router.get("/google/login")
async def google_login():
    params = {
        "client_id":     settings.GOOGLE_CLIENT_ID,
        "redirect_uri":  settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope":         GOOGLE_SCOPES,
        "access_type":   "offline",
        "prompt":        "consent",
    }
    return RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}")


@router.get("/google/callback")
async def google_callback(
    session: AsyncSession = Depends(get_session),
    code: str = None,
    error: str = None,
):
    if error or not code:
        return error_page("Google login was cancelled or denied.", error or "No code received")

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            token_resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code":          code,
                    "client_id":     settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri":  settings.GOOGLE_REDIRECT_URI,
                    "grant_type":    "authorization_code",
                },
            )
            tok = token_resp.json()

            userinfo = (await client.get(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {tok['access_token']}"},
            )).json()

            channels = (await client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {tok['access_token']}"},
            )).json().get("items", [])

        user = await _get_or_create_user(session, email=userinfo.get("email", ""), full_name=userinfo.get("name", ""))
        expires_at = datetime.utcnow() + timedelta(seconds=tok.get("expires_in", 3600)) if "expires_in" in tok else None
        saved = 0

        for ch in channels:
            snippet = ch.get("snippet", {})
            await _upsert_account_and_token(
                session=session, owner_id=user.id,
                platform=Platform.YOUTUBE,
                platform_account_id=ch["id"],
                display_name=snippet.get("title", "My Channel"),
                profile_picture_url=snippet.get("thumbnails", {}).get("default", {}).get("url"),
                access_token=tok["access_token"],
                refresh_token=tok.get("refresh_token"),
                expires_at=expires_at, scope=GOOGLE_SCOPES,
                raw_metadata={"google_sub": userinfo.get("id")},
            )
            saved += 1

        if saved == 0:
            return error_page("No YouTube channels found on this Google account.")

        return success_page("youtube", f"Connected {saved} YouTube channel(s) for {userinfo.get('email', '')}")

    except Exception as e:
        logger.exception("Google OAuth error")
        return error_page("An unexpected error occurred.", str(e))


# ── TIKTOK ────────────────────────────────────────────────────────────────────

TIKTOK_AUTH_URL  = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_SCOPES    = "user.info.basic,video.upload,video.publish"


@router.get("/tiktok/login")
async def tiktok_login():
    params = {
        "client_key":    settings.TIKTOK_CLIENT_KEY,
        "redirect_uri":  settings.TIKTOK_REDIRECT_URI,
        "response_type": "code",
        "scope":         TIKTOK_SCOPES,
    }
    return RedirectResponse(f"{TIKTOK_AUTH_URL}?{urlencode(params)}")


@router.get("/tiktok/callback")
async def tiktok_callback(
    session: AsyncSession = Depends(get_session),
    code: str = None,
    error: str = None,
):
    if error or not code:
        return error_page("TikTok login was cancelled or denied.", error or "No code received")

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            token_resp = await client.post(
                TIKTOK_TOKEN_URL,
                data={
                    "client_key":    settings.TIKTOK_CLIENT_KEY,
                    "client_secret": settings.TIKTOK_CLIENT_SECRET,
                    "code":          code,
                    "grant_type":    "authorization_code",
                    "redirect_uri":  settings.TIKTOK_REDIRECT_URI,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            tok = token_resp.json().get("data", {})

            userinfo = (await client.get(
                "https://open.tiktokapis.com/v2/user/info/",
                params={"fields": "open_id,display_name,avatar_url"},
                headers={"Authorization": f"Bearer {tok['access_token']}"},
            )).json().get("data", {}).get("user", {})

        open_id = userinfo.get("open_id", tok.get("open_id", "unknown"))
        user    = await _get_or_create_user(session, email=f"tiktok_{open_id}@omnipublish.local", full_name=userinfo.get("display_name", ""))
        expires_at = datetime.utcnow() + timedelta(seconds=tok.get("expires_in", 86400)) if "expires_in" in tok else None

        await _upsert_account_and_token(
            session=session, owner_id=user.id,
            platform=Platform.TIKTOK,
            platform_account_id=open_id,
            display_name=userinfo.get("display_name", open_id),
            profile_picture_url=userinfo.get("avatar_url"),
            access_token=tok["access_token"],
            refresh_token=tok.get("refresh_token"),
            expires_at=expires_at, scope=TIKTOK_SCOPES,
            raw_metadata={"open_id": open_id},
        )

        return success_page("tiktok", f"Connected TikTok account: @{userinfo.get('display_name', open_id)}")

    except Exception as e:
        logger.exception("TikTok OAuth error")
        return error_page("An unexpected error occurred.", str(e))