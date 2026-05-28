"""
core/security.py — Password hashing using Python's built-in hashlib (pbkdf2).
No bcrypt, no passlib version conflicts. Works on any Python 3.11+.

Also handles JWT creation/verification and token encryption.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional

from jose import JWTError, jwt

from config import settings

# ── Password hashing (pbkdf2_hmac — built into Python stdlib) ─────────────────

HASH_ITERATIONS = 260000
HASH_ALGORITHM  = "sha256"
SEPARATOR       = "$"


def hash_password(plain: str) -> str:
    """
    Hash a password with pbkdf2_hmac + random salt.
    Returns a string: pbkdf2$salt_hex$hash_hex
    """
    salt = os.urandom(32)
    dk   = hashlib.pbkdf2_hmac(
        HASH_ALGORITHM,
        plain.encode("utf-8"),
        salt,
        HASH_ITERATIONS,
    )
    return f"pbkdf2{SEPARATOR}{salt.hex()}{SEPARATOR}{dk.hex()}"


def verify_password(plain: str, hashed: str) -> bool:
    """
    Verify a plain password against a stored pbkdf2 hash.
    Constant-time comparison to prevent timing attacks.
    """
    try:
        parts = hashed.split(SEPARATOR)
        if len(parts) != 3 or parts[0] != "pbkdf2":
            return False

        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])

        actual = hashlib.pbkdf2_hmac(
            HASH_ALGORITHM,
            plain.encode("utf-8"),
            salt,
            HASH_ITERATIONS,
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# ── JWT ───────────────────────────────────────────────────────────────────────

ALGORITHM = "HS256"


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None


# ── Lightweight token encryption for OAuth tokens stored in DB ────────────────

def _derive_key() -> bytes:
    return hashlib.sha256(settings.SECRET_KEY.encode()).digest()


def encrypt_token(plaintext: str) -> str:
    """XOR-encrypt a string and return base64-encoded ciphertext."""
    key  = _derive_key()
    data = plaintext.encode("utf-8")
    enc  = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    return base64.urlsafe_b64encode(enc).decode()


def decrypt_token(ciphertext: str) -> str:
    """Decrypt a base64 XOR-encrypted token."""
    key  = _derive_key()
    data = base64.urlsafe_b64decode(ciphertext.encode())
    dec  = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    return dec.decode("utf-8")