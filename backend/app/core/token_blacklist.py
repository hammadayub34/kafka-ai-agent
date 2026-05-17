"""
JWT revocation via MongoDB.

Each issued token has a unique `jti`. Logging out (or rotating a refresh
token) inserts the jti into `revoked_tokens` with an `expires_at` matching
the token's own expiry. A TTL index prunes entries automatically.

Both sync and async helpers are provided since auth middleware runs in the
async event loop while some checks happen in tools.
"""
from datetime import datetime, timezone

from app.core.database import get_db, get_sync_db


async def revoke_token(payload: dict) -> None:
    """Mark a token's jti as revoked. No-op if the token has no jti."""
    jti = payload.get("jti")
    if not jti:
        return
    exp = payload.get("exp")
    expires_at = (
        datetime.fromtimestamp(exp, tz=timezone.utc)
        if isinstance(exp, (int, float))
        else datetime.now(timezone.utc)
    )
    await get_db().revoked_tokens.update_one(
        {"jti": jti},
        {"$set": {"jti": jti, "expires_at": expires_at}},
        upsert=True,
    )


async def is_revoked(payload: dict) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    doc = await get_db().revoked_tokens.find_one({"jti": jti})
    return doc is not None


def is_revoked_sync(payload: dict) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    doc = get_sync_db().revoked_tokens.find_one({"jti": jti})
    return doc is not None
