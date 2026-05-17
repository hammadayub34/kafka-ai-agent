"""
JWT-based user authentication.

get_current_user: FastAPI dependency that extracts and validates the JWT from
                  the Authorization header, then loads the user from MongoDB.
"""
from bson import ObjectId
from fastapi import Header, HTTPException

from app.core.database import get_db
from app.core.security import decode_token
from app.core.token_blacklist import is_revoked


async def get_current_user(authorization: str = Header(default="")) -> dict:
    """
    FastAPI dependency — returns the authenticated user dict from MongoDB.
    Raises 401 if the token is missing, invalid, expired, revoked, or the user is gone.
    """
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing or invalid Authorization header.")

    token = authorization[7:]  # strip "Bearer "
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(401, "Invalid or expired access token.")

    if await is_revoked(payload):
        raise HTTPException(401, "Token has been revoked.")

    db = get_db()
    user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
    if not user:
        raise HTTPException(401, "User not found.")

    # Session-level invalidation: when a password is changed/reset, the user's
    # `tokens_invalid_before` is bumped to "now". Any token issued before that
    # moment must be rejected so old sessions can't keep using the old creds.
    invalid_before = user.get("tokens_invalid_before")
    iat = payload.get("iat")
    if invalid_before and isinstance(iat, (int, float)) and iat < invalid_before:
        raise HTTPException(401, "Token invalidated by password change. Please log in again.")

    return user
