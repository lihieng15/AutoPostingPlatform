"""
models.py — SQLModel table definitions + pure SQLAlchemy relationships.
Rule: relationship() fields have NO type annotation on the left side.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import relationship
from sqlmodel import Field, SQLModel


# ── Enums ─────────────────────────────────────────────────────────────────────

class Platform(str, enum.Enum):
    FACEBOOK = "facebook"
    YOUTUBE  = "youtube"
    TIKTOK   = "tiktok"


class PostStatus(str, enum.Enum):
    DRAFT     = "draft"
    QUEUED    = "queued"
    UPLOADING = "uploading"
    PUBLISHED = "published"
    FAILED    = "failed"


class MediaType(str, enum.Enum):
    VIDEO = "video"
    IMAGE = "image"
    TEXT  = "text"


# ── User ──────────────────────────────────────────────────────────────────────

class UserBase(SQLModel):
    email:     str           = Field(unique=True, index=True)
    full_name: Optional[str] = Field(default=None)
    is_active: bool          = Field(default=True)


class User(UserBase, table=True):
    __tablename__ = "users"

    id:              Optional[int] = Field(default=None, primary_key=True)
    hashed_password: str           = Field(default="")
    created_at:      datetime      = Field(default_factory=datetime.utcnow)


class UserCreate(UserBase):
    password: str


class UserRead(UserBase):
    id:         int
    created_at: datetime


# ── SocialAccount ─────────────────────────────────────────────────────────────

class SocialAccountBase(SQLModel):
    platform:            Platform
    platform_account_id: str
    display_name:        str
    profile_picture_url: Optional[str] = Field(default=None)
    is_active:           bool          = Field(default=True)


class SocialAccount(SocialAccountBase, table=True):
    __tablename__ = "social_accounts"

    id:         Optional[int] = Field(default=None, primary_key=True)
    owner_id:   int           = Field(foreign_key="users.id")
    created_at: datetime      = Field(default_factory=datetime.utcnow)


class SocialAccountRead(SocialAccountBase):
    id:         int
    owner_id:   int
    created_at: datetime


# ── OAuthToken ────────────────────────────────────────────────────────────────

class OAuthToken(SQLModel, table=True):
    __tablename__ = "oauth_tokens"

    id:            Optional[int]      = Field(default=None, primary_key=True)
    account_id:    int                = Field(foreign_key="social_accounts.id", unique=True)
    access_token:  str                = Field(default="")
    refresh_token: Optional[str]      = Field(default=None)
    token_type:    str                = Field(default="Bearer")
    scope:         Optional[str]      = Field(default=None)
    expires_at:    Optional[datetime] = Field(default=None)
    raw_metadata:  Optional[str]      = Field(default=None)
    updated_at:    datetime           = Field(default_factory=datetime.utcnow)


# ── Post ──────────────────────────────────────────────────────────────────────

class PostBase(SQLModel):
    caption:      Optional[str]      = Field(default=None)
    media_type:   MediaType          = Field(default=MediaType.VIDEO)
    scheduled_at: Optional[datetime] = Field(default=None)
    status:       PostStatus         = Field(default=PostStatus.DRAFT)


class Post(PostBase, table=True):
    __tablename__ = "posts"

    id:                Optional[int]      = Field(default=None, primary_key=True)
    owner_id:          int                = Field(foreign_key="users.id")
    tmp_file_path:     Optional[str]      = Field(default=None)
    original_filename: Optional[str]      = Field(default=None)
    file_size_bytes:   Optional[int]      = Field(default=None)
    created_at:        datetime           = Field(default_factory=datetime.utcnow)
    published_at:      Optional[datetime] = Field(default=None)
    error_message:     Optional[str]      = Field(default=None)


class PostCreate(PostBase):
    target_account_ids: List[int]


class PostRead(PostBase):
    id:                int
    owner_id:          int
    original_filename: Optional[str]      = None
    file_size_bytes:   Optional[int]      = None
    created_at:        datetime
    published_at:      Optional[datetime] = None
    error_message:     Optional[str]      = None


# ── PostTarget ────────────────────────────────────────────────────────────────

class PostTargetBase(SQLModel):
    status:           PostStatus    = Field(default=PostStatus.QUEUED)
    platform_post_id: Optional[str] = Field(default=None)
    error_message:    Optional[str] = Field(default=None)


class PostTarget(PostTargetBase, table=True):
    __tablename__ = "post_targets"

    id:         Optional[int] = Field(default=None, primary_key=True)
    post_id:    int           = Field(foreign_key="posts.id")
    account_id: int           = Field(foreign_key="social_accounts.id")


class PostTargetRead(PostTargetBase):
    id:         int
    post_id:    int
    account_id: int


# ── Relationships — defined AFTER all classes, no annotations ─────────────────
# This is the only pattern that works reliably with SQLModel + SQLAlchemy 2.x

User.social_accounts = relationship("SocialAccount", back_populates="owner",     lazy="select")
User.posts           = relationship("Post",           back_populates="owner",     lazy="select")

SocialAccount.owner        = relationship("User",        back_populates="social_accounts", lazy="select")
SocialAccount.token        = relationship("OAuthToken",  back_populates="account", uselist=False, lazy="select")
SocialAccount.post_targets = relationship("PostTarget",  back_populates="account", lazy="select")

OAuthToken.account = relationship("SocialAccount", back_populates="token", lazy="select")

Post.owner   = relationship("User",        back_populates="posts",   lazy="select")
Post.targets = relationship("PostTarget",  back_populates="post",    lazy="select")

PostTarget.post    = relationship("Post",          back_populates="targets",      lazy="select")
PostTarget.account = relationship("SocialAccount", back_populates="post_targets", lazy="select")