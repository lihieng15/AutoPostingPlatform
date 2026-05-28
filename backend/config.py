"""
config.py — Settings for OmniPublish Studio.
Database is always SQLite, stored as a .db file next to this script.
"""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Always save the DB file inside the backend folder
DB_PATH = Path(__file__).parent / "omnipublish.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── App ──────────────────────────────────────────────────
    APP_ENV:   str = "development"
    SECRET_KEY: str = "local-dev-secret-change-me"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080  # 7 days

    # ── Database — always SQLite locally ─────────────────────
    # Absolute path so it always lands in backend/ no matter
    # which directory you run uvicorn from.
    DATABASE_URL: str = f"sqlite+aiosqlite:///{DB_PATH}"

    # ── Social APIs ───────────────────────────────────────────
    META_APP_ID:      str = ""
    META_APP_SECRET:  str = ""
    META_REDIRECT_URI: str = "http://localhost:8000/auth/meta/callback"

    GOOGLE_CLIENT_ID:     str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI:  str = "http://localhost:8000/auth/google/callback"

    TIKTOK_CLIENT_KEY:    str = ""
    TIKTOK_CLIENT_SECRET: str = ""
    TIKTOK_REDIRECT_URI:  str = "http://localhost:8000/auth/tiktok/callback"

    # ── Anthropic ─────────────────────────────────────────────
    ANTHROPIC_API_KEY: str = ""

    # ── URLs ──────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"

    # ── Upload limits ─────────────────────────────────────────
    MAX_UPLOAD_BYTES: int = 2 * 1024 * 1024 * 1024  # 2 GB
    CHUNK_SIZE:       int = 1 * 1024 * 1024           # 1 MB

    # ── Token refresh ─────────────────────────────────────────
    TOKEN_REFRESH_DAYS_BEFORE_EXPIRY: int = 5

    @property
    def resolved_db_url(self) -> str:
        return self.DATABASE_URL

    @property
    def is_sqlite(self) -> bool:
        return True

    @property
    def is_postgres(self) -> bool:
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()