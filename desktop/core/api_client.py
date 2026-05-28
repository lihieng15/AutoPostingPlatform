"""
core/api_client.py — Thin async client wrapping the FastAPI backend.
Used by the PySide6 UI via QThread workers.
"""

from __future__ import annotations

import httpx
from core.config_store import get

_TOKEN: str = ""   # set after login


def _base() -> str:
    port = get("BACKEND_PORT") or "8000"
    return f"http://127.0.0.1:{port}"


def set_token(token: str) -> None:
    global _TOKEN
    _TOKEN = token


def _headers() -> dict:
    return {"Authorization": f"Bearer {_TOKEN}"} if _TOKEN else {}


# ── Auth ──────────────────────────────────────────────────────────────────────

def login(email: str, password: str) -> dict:
    with httpx.Client() as c:
        r = c.post(
            f"{_base()}/auth/login",
            data={"username": email, "password": password},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10,
        )
        r.raise_for_status()
        return r.json()


def register(email: str, password: str, full_name: str = "") -> dict:
    with httpx.Client() as c:
        r = c.post(
            f"{_base()}/auth/register",
            json={"email": email, "password": password, "full_name": full_name},
            timeout=10,
        )
        r.raise_for_status()
        return r.json()


# ── Accounts ──────────────────────────────────────────────────────────────────

def list_accounts(platform: str | None = None) -> list[dict]:
    params = {"platform": platform} if platform else {}
    with httpx.Client() as c:
        r = c.get(f"{_base()}/accounts/", params=params, headers=_headers(), timeout=10)
        r.raise_for_status()
        return r.json()


# ── Publish ───────────────────────────────────────────────────────────────────

def publish_upload(
    file_path: str | None,
    caption: str,
    media_type: str,
    account_ids: list[int],
    scheduled_at: str | None = None,
    progress_fn=None,
) -> dict:
    files = {}
    data  = {
        "caption":    caption,
        "media_type": media_type,
        "account_ids": ",".join(str(i) for i in account_ids),
    }
    if scheduled_at:
        data["scheduled_at"] = scheduled_at

    def _send(client: httpx.Client):
        if file_path:
            with open(file_path, "rb") as f:
                return client.post(
                    f"{_base()}/publish/upload",
                    data=data,
                    files={"file": (file_path.split("/")[-1], f)},
                    headers=_headers(),
                    timeout=None,
                )
        else:
            return client.post(
                f"{_base()}/publish/upload",
                data=data,
                headers=_headers(),
                timeout=30,
            )

    with httpx.Client() as c:
        r = _send(c)
        r.raise_for_status()
        return r.json()


# ── AI caption ────────────────────────────────────────────────────────────────

def optimize_caption(caption: str, platforms: list[str]) -> dict:
    with httpx.Client() as c:
        r = c.post(
            f"{_base()}/ai/optimize-caption",
            json={"caption": caption, "platforms": platforms},
            headers=_headers(),
            timeout=30,
        )
        r.raise_for_status()
        return r.json()


def connect_with_token(platform: str, access_token: str) -> dict:
    """Connect a social account by pasting a token directly — no OAuth needed."""
    with httpx.Client() as c:
        r = c.post(
            f"{_base()}/accounts/connect-token",
            json={"platform": platform, "access_token": access_token},
            headers=_headers(),
            timeout=15,
        )
        r.raise_for_status()
        return r.json()


# ── SSE event stream (generator) ─────────────────────────────────────────────

def iter_publish_events(post_id: int):
    """Generator that yields log strings from the SSE stream."""
    url = f"{_base()}/publish/events/{post_id}"
    with httpx.Client(timeout=None) as c:
        with c.stream("GET", url, headers=_headers()) as resp:
            for line in resp.iter_lines():
                if line.startswith("data:"):
                    yield line[5:].strip()