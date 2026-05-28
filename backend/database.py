"""
database.py — SQLite async engine for OmniPublish Studio.
Database file: backend/omnipublish.db
"""

import logging
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

from config import settings, DB_PATH

logger = logging.getLogger(__name__)

# ── Engine ────────────────────────────────────────────────────────────────────
# NullPool is required for SQLite with async — it cannot share connections
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=(settings.APP_ENV == "development"),
    future=True,
    poolclass=NullPool,
    connect_args={"check_same_thread": False},
)

# ── Session factory ───────────────────────────────────────────────────────────
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# ── Init ──────────────────────────────────────────────────────────────────────
async def init_db() -> None:
    """Create all tables. Safe to run every startup — skips existing tables."""
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    logger.info("Database ready → %s", DB_PATH)


# ── Dependency ────────────────────────────────────────────────────────────────
async def get_session() -> AsyncSession:  # type: ignore[misc]
    async with AsyncSessionLocal() as session:
        yield session