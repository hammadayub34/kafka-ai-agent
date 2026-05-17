"""
MongoDB connection layer — async (Motor) + sync (PyMongo).

Async client: used by FastAPI endpoints (auth, conversations, settings).
Sync client:  used by agent thread, tools, scheduler (all synchronous).
"""
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient
from pymongo.database import Database

from app.core.config import settings

# ── Async (Motor) — for FastAPI endpoints ─────────────────────────────────────
_async_client: AsyncIOMotorClient | None = None


def get_async_client() -> AsyncIOMotorClient:
    global _async_client
    if _async_client is None:
        _async_client = AsyncIOMotorClient(settings.mongodb_uri)
    return _async_client


def get_db():
    """Async database instance — use in FastAPI endpoints."""
    return get_async_client()[settings.mongodb_db]


# ── Sync (PyMongo) — for agent thread, tools, scheduler ─────────────────────
_sync_client: MongoClient | None = None


def get_sync_client() -> MongoClient:
    global _sync_client
    if _sync_client is None:
        _sync_client = MongoClient(settings.mongodb_uri)
    return _sync_client


def get_sync_db() -> Database:
    """Sync database instance — use in tools, agent, scheduler."""
    return get_sync_client()[settings.mongodb_db]


# ── Index initialization (called once in lifespan) ───────────────────────────

async def init_indexes() -> None:
    """Create MongoDB indexes. Idempotent — safe to call on every startup."""
    db = get_db()

    # Users
    await db.users.create_index("email", unique=True)

    # Conversations
    await db.conversations.create_index([("user_id", 1), ("updated_at", -1)])
    await db.conversations.create_index([("user_id", 1), ("pinned", -1), ("updated_at", -1)])

    # Memory exchanges
    await db.memory_exchanges.create_index([("user_id", 1), ("timestamp", -1)])

    # Saved memories
    await db.saved_memories.create_index([("user_id", 1), ("timestamp", -1)])

    # Routines
    await db.routines.create_index([("user_id", 1), ("name", 1)], unique=True)

    # Scheduled jobs
    await db.scheduled_jobs.create_index("user_id")

    # Usage tracking
    await db.usage_tracking.create_index([("user_id", 1), ("date", 1)], unique=True)

    # Pending signups — unique email, auto-expire after 1 hour
    await db.pending_signups.create_index("email", unique=True)
    await db.pending_signups.create_index("created_at", expireAfterSeconds=3600)

    # Revoked JWT tokens — unique jti, auto-expire when the token would have
    await db.revoked_tokens.create_index("jti", unique=True)
    await db.revoked_tokens.create_index("expires_at", expireAfterSeconds=0)

    # Password resets — one active per email, TTL-pruned 15 min after creation
    await db.password_resets.create_index("email", unique=True)
    await db.password_resets.create_index("created_at", expireAfterSeconds=900)

    # Google OAuth state tokens — single-use CSRF tokens, TTL 10 min
    await db.oauth_states.create_index("state", unique=True)
    await db.oauth_states.create_index("created_at", expireAfterSeconds=600)


async def close_connections() -> None:
    """Close both clients. Called in lifespan shutdown."""
    global _async_client, _sync_client
    if _async_client:
        _async_client.close()
        _async_client = None
    if _sync_client:
        _sync_client.close()
        _sync_client = None
