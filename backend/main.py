"""
main.py — OmniPublish Studio FastAPI application entry point.

Start with:
  uvicorn main:app --host 0.0.0.0 --port 8000 --reload
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import select

from config import settings
from database import AsyncSessionLocal, init_db
from routers import accounts, ai, auth, publish, manual_token
from services.token_refresh import start_scheduler, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


# ── Default admin user ────────────────────────────────────────────────────────

async def create_default_admin() -> None:
    """
    Create default admin on first startup.
    Login:  admin@local.com / 123
    Skips silently if already exists.
    """
    from models import User
    from core.security import hash_password, verify_password

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(User).where(User.email == "admin@local.com")
        )
        existing = result.scalars().first()

        if existing:
            # Make sure the stored hash uses our new pbkdf2 scheme
            # If it starts with "pbkdf2" it's already correct
            if existing.hashed_password.startswith("pbkdf2"):
                logger.info("Default admin already exists.")
            else:
                # Old bcrypt hash — update to pbkdf2
                existing.hashed_password = hash_password("123")
                session.add(existing)
                await session.commit()
                logger.info("Updated admin password hash to pbkdf2.")
            return

        admin = User(
            email="admin@local.com",
            full_name="Admin",
            hashed_password=hash_password("123"),
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        logger.info("✅ Default admin created — email: admin@local.com  password: 123")


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("OmniPublish Studio starting up…")
    await init_db()
    await create_default_admin()
    start_scheduler()
    yield
    stop_scheduler()
    logger.info("OmniPublish Studio shut down.")


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="OmniPublish Studio API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(accounts.router)
app.include_router(publish.router)
app.include_router(manual_token.router)
app.include_router(ai.router)


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok", "env": settings.APP_ENV}