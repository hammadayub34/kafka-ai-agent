"""
Password hashing (bcrypt) and JWT token management.

Tokens carry a unique `jti` claim so they can be individually revoked
via the revoked_tokens collection (TTL-indexed for auto-cleanup).
"""
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

_pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ── Password hashing ────────────────────────────────────────────────────────

def hash_password(plain: str) -> str:
    return _pwd_ctx.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd_ctx.verify(plain, hashed)


# ── JWT tokens ──────────────────────────────────────────────────────────────

def _new_jti() -> str:
    return secrets.token_urlsafe(16)


def create_access_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.jwt_access_expire_minutes)
    return jwt.encode(
        {
            "sub":  user_id,
            "iat":  int(now.timestamp()),
            "exp":  expire,
            "type": "access",
            "jti":  _new_jti(),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def create_refresh_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.jwt_refresh_expire_days)
    return jwt.encode(
        {
            "sub":  user_id,
            "iat":  int(now.timestamp()),
            "exp":  expire,
            "type": "refresh",
            "jti":  _new_jti(),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def decode_token(token: str) -> dict | None:
    """
    Decode and validate a JWT token.
    Returns the payload dict (with 'sub', 'exp', 'type', 'jti') or None if invalid.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
        if not payload.get("sub"):
            return None
        return payload
    except JWTError:
        return None
