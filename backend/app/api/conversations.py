"""
Conversations API — per-user CRUD backed by MongoDB.
"""
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.auth import get_current_user
from app.core.database import get_db

router = APIRouter(prefix="/conversations", tags=["conversations"])


# ── Helpers ──────────────────────────────────────────────────────────────────

def _oid(val: str) -> ObjectId:
    try:
        return ObjectId(val)
    except Exception:
        raise HTTPException(400, "Invalid ID format.")


def _serialize_conv(doc: dict, include_msgs: bool = False) -> dict:
    """Convert MongoDB doc → JSON-safe dict."""
    out = {
        "id": str(doc["_id"]),
        "title": doc.get("title", "New conversation"),
        "pinned": doc.get("pinned", False),
        "createdAt": doc.get("created_at", datetime.now(timezone.utc)).isoformat(),
        "updatedAt": doc.get("updated_at", datetime.now(timezone.utc)).isoformat(),
    }
    if include_msgs:
        out["msgs"] = doc.get("messages", [])
    return out


# ── Models ───────────────────────────────────────────────────────────────────

class CreateConversation(BaseModel):
    title: str = "New conversation"


class UpdateConversation(BaseModel):
    title: str | None = None
    pinned: bool | None = None


class AppendMessages(BaseModel):
    # Cap the per-request payload so a malicious or buggy client can't push
    # arbitrary amounts of data into a user's conversation in one call.
    messages: list[dict] = Field(..., min_length=1, max_length=500)


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("")
async def list_conversations(user: dict = Depends(get_current_user)):
    """List user's conversations (without messages), newest first."""
    db = get_db()
    uid = user["_id"]
    cursor = db.conversations.find(
        {"user_id": uid},
        {"messages": 0},  # exclude messages for list view
    ).sort("updated_at", -1)
    docs = await cursor.to_list(length=200)
    return [_serialize_conv(d) for d in docs]


@router.get("/{conv_id}")
async def get_conversation(conv_id: str, user: dict = Depends(get_current_user)):
    """Get a single conversation with all messages."""
    db = get_db()
    doc = await db.conversations.find_one({
        "_id": _oid(conv_id),
        "user_id": user["_id"],
    })
    if not doc:
        raise HTTPException(404, "Conversation not found.")
    return _serialize_conv(doc, include_msgs=True)


@router.post("", status_code=201)
async def create_conversation(
    body: CreateConversation,
    user: dict = Depends(get_current_user),
):
    """Create a new empty conversation."""
    db = get_db()
    now = datetime.now(timezone.utc)
    doc = {
        "user_id": user["_id"],
        "title": body.title,
        "messages": [],
        "pinned": False,
        "created_at": now,
        "updated_at": now,
    }
    result = await db.conversations.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _serialize_conv(doc)


@router.patch("/{conv_id}")
async def update_conversation(
    conv_id: str,
    body: UpdateConversation,
    user: dict = Depends(get_current_user),
):
    """Update title and/or pinned status."""
    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if body.title is not None:
        updates["title"] = body.title
    if body.pinned is not None:
        updates["pinned"] = body.pinned

    db = get_db()
    result = await db.conversations.update_one(
        {"_id": _oid(conv_id), "user_id": user["_id"]},
        {"$set": updates},
    )
    if result.matched_count == 0:
        raise HTTPException(404, "Conversation not found.")
    return {"ok": True}


@router.delete("/{conv_id}")
async def delete_conversation(conv_id: str, user: dict = Depends(get_current_user)):
    """Delete a conversation."""
    db = get_db()
    result = await db.conversations.delete_one({
        "_id": _oid(conv_id),
        "user_id": user["_id"],
    })
    if result.deleted_count == 0:
        raise HTTPException(404, "Conversation not found.")
    return {"ok": True}


@router.post("/{conv_id}/messages")
async def append_messages(
    conv_id: str,
    body: AppendMessages,
    user: dict = Depends(get_current_user),
):
    """Append messages to a conversation (used after streaming completes)."""
    db = get_db()
    now = datetime.now(timezone.utc)
    result = await db.conversations.update_one(
        {"_id": _oid(conv_id), "user_id": user["_id"]},
        {
            "$push": {"messages": {"$each": body.messages}},
            "$set": {"updated_at": now},
        },
    )
    if result.matched_count == 0:
        raise HTTPException(404, "Conversation not found.")
    return {"ok": True}


@router.put("/{conv_id}/messages")
async def replace_messages(
    conv_id: str,
    body: AppendMessages,
    user: dict = Depends(get_current_user),
):
    """Replace all messages in a conversation (full sync after streaming)."""
    db = get_db()
    now = datetime.now(timezone.utc)

    # Also update title from first user message if title is still default
    doc = await db.conversations.find_one(
        {"_id": _oid(conv_id), "user_id": user["_id"]},
        {"title": 1},
    )
    if not doc:
        raise HTTPException(404, "Conversation not found.")

    updates: dict = {"messages": body.messages, "updated_at": now}

    # Auto-title from first user message if still default
    if doc.get("title") in ("New conversation", ""):
        for m in body.messages:
            if m.get("role") == "user" and m.get("content"):
                content = m["content"]
                updates["title"] = content[:56] + ("…" if len(content) > 56 else "")
                break

    await db.conversations.update_one(
        {"_id": _oid(conv_id), "user_id": user["_id"]},
        {"$set": updates},
    )
    return {"ok": True}
