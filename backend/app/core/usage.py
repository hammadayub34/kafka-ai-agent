"""
Usage tracking & plan enforcement.

Free plan limits:
  - 25 messages/day
  - 50 tool calls/day
  - No scheduled actions

Pro plan: unlimited.

Concurrency: increments use find_one_and_update with the limit predicate
embedded in the filter so MongoDB enforces the limit atomically — even when
multiple requests for the same user land at the same instant.
"""
from datetime import datetime, timezone

from fastapi import HTTPException
from pymongo import ReturnDocument

from app.core.database import get_db, get_sync_db


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _limit_reached(resource: str, limit: int, used: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail={
            "type": "limit_reached",
            "resource": resource,
            "limit": limit,
            "used": used,
            "message": (
                f"Daily {resource} limit reached ({limit}). "
                "Upgrade to Pro for unlimited access."
            ),
        },
    )


# ── Async (for FastAPI endpoints) ────────────────────────────────────────────

async def check_and_increment_message(user: dict) -> None:
    """
    Atomically check and increment the daily message counter.

    Replaces the old check_message_limit() + increment_message_count() pair,
    which had a TOCTOU race when concurrent requests arrived for the same user.
    Raises HTTPException(429) on limit.
    """
    if user.get("plan", "free") == "pro":
        return

    from app.core.config import settings
    limit = settings.free_daily_messages

    db = get_db()
    uid = user["_id"]
    today = _today()

    # Only increments when message_count < limit, in a single round trip.
    result = await db.usage_tracking.find_one_and_update(
        {"user_id": uid, "date": today, "message_count": {"$lt": limit}},
        {"$inc": {"message_count": 1}, "$setOnInsert": {"tool_call_count": 0}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        # The filter didn't match — either at-or-above limit. Fetch to report used.
        doc = await db.usage_tracking.find_one({"user_id": uid, "date": today})
        used = doc.get("message_count", limit) if doc else limit
        raise _limit_reached("messages", limit, used)


# Kept as thin shims so callers can be migrated piecemeal.
async def check_message_limit(user: dict) -> None:
    """Legacy — see check_and_increment_message for the atomic version."""
    if user.get("plan", "free") == "pro":
        return
    from app.core.config import settings
    limit = settings.free_daily_messages
    doc = await get_db().usage_tracking.find_one(
        {"user_id": user["_id"], "date": _today()}
    )
    count = doc.get("message_count", 0) if doc else 0
    if count >= limit:
        raise _limit_reached("messages", limit, count)


async def increment_message_count(user: dict) -> None:
    """Legacy — see check_and_increment_message for the atomic version."""
    if user.get("plan", "free") == "pro":
        return
    await get_db().usage_tracking.update_one(
        {"user_id": user["_id"], "date": _today()},
        {"$inc": {"message_count": 1}},
        upsert=True,
    )


# ── Sync (for agent thread / tool execution) ────────────────────────────────

def check_and_increment_tool_sync(user: dict) -> str | None:
    """
    Atomically check and increment the daily tool counter.

    Returns an error message if the limit is reached (no increment happened);
    None on success.
    """
    if user.get("plan", "free") == "pro":
        return None

    from app.core.config import settings
    limit = settings.free_daily_tool_calls

    db = get_sync_db()
    uid = user["_id"]
    today = _today()

    result = db.usage_tracking.find_one_and_update(
        {"user_id": uid, "date": today, "tool_call_count": {"$lt": limit}},
        {"$inc": {"tool_call_count": 1}, "$setOnInsert": {"message_count": 0}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    if result is None:
        return (
            f"Daily tool call limit reached ({limit} calls). "
            "Upgrade to Pro for unlimited access."
        )
    return None


def check_tool_limit_sync(user: dict) -> str | None:
    """Legacy — see check_and_increment_tool_sync for the atomic version."""
    if user.get("plan", "free") == "pro":
        return None
    from app.core.config import settings
    limit = settings.free_daily_tool_calls
    doc = get_sync_db().usage_tracking.find_one(
        {"user_id": user["_id"], "date": _today()}
    )
    count = doc.get("tool_call_count", 0) if doc else 0
    if count >= limit:
        return (
            f"Daily tool call limit reached ({limit} calls). "
            "Upgrade to Pro for unlimited access."
        )
    return None


def increment_tool_count_sync(user: dict) -> None:
    """Legacy — see check_and_increment_tool_sync for the atomic version."""
    if user.get("plan", "free") == "pro":
        return
    get_sync_db().usage_tracking.update_one(
        {"user_id": user["_id"], "date": _today()},
        {"$inc": {"tool_call_count": 1}},
        upsert=True,
    )


async def get_usage_stats(user: dict) -> dict:
    """Get current usage stats for the user."""
    from app.core.config import settings

    db = get_db()
    uid = user["_id"]
    today = _today()

    doc = await db.usage_tracking.find_one({"user_id": uid, "date": today})
    messages_used = doc.get("message_count", 0) if doc else 0
    tools_used = doc.get("tool_call_count", 0) if doc else 0

    plan = user.get("plan", "free")
    return {
        "plan": plan,
        "messages_used": messages_used,
        "messages_limit": settings.free_daily_messages if plan == "free" else None,
        "tools_used": tools_used,
        "tools_limit": settings.free_daily_tool_calls if plan == "free" else None,
    }
