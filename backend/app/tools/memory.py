"""
Memory Tool — Multi-User
━━━━━━━━━━━━━━━━━━━━━━━━
Dual-layer per-user memory:
  · ChromaDB semantic store (long-term) — collections namespaced by user_id
  · MongoDB memory_exchanges (short-term) — replaces JSON ring buffer

All public functions require user_id as first argument.
"""
import json
import logging
from datetime import datetime, timezone
from typing import Any

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.core.config import settings as _cfg
from app.core.constants import MEMORY_CAP_PER_USER, MEMORY_MIN_ASSISTANT_LEN
from app.core.database import get_sync_db

_log = logging.getLogger("kafka_agent.memory")

CHROMA_DIR = _cfg.memory_db_path
CHROMA_DIR.mkdir(parents=True, exist_ok=True)

_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
_ef = DefaultEmbeddingFunction()

# Cache collections per user to avoid repeated get_or_create calls
_col_cache: dict[str, Any] = {}


def _get_col(user_id: str, prefix: str = "conversations"):
    key = f"{prefix}_{user_id}"
    if key not in _col_cache:
        _col_cache[key] = _client.get_or_create_collection(
            name=key, embedding_function=_ef,
        )
    return _col_cache[key]


# ── Time helpers ─────────────────────────────────────────────────────────────

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _relative_age(ts_str: str) -> str:
    try:
        ts_clean = ts_str.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(ts_clean)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = datetime.fromisoformat(ts_str[:19]).replace(tzinfo=timezone.utc)

        now = datetime.now(timezone.utc)
        secs = int((now - dt).total_seconds())

        if secs < 60:         return "Just now"
        if secs < 3600:       return f"{secs // 60} min ago"
        if secs < 86400:      return f"{secs // 3600}h ago"
        if secs < 172800:     return "Yesterday"
        if secs < 7 * 86400:  return f"{secs // 86400} days ago"
        if secs < 30 * 86400: return f"{secs // (7 * 86400)} weeks ago"
        return dt.strftime("%d %b %Y")
    except Exception:
        return ts_str[:10] if len(ts_str) >= 10 else ts_str


def _fmt_date(ts_str: str) -> str:
    try:
        ts_clean = ts_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ts_clean[:19]).replace(tzinfo=timezone.utc)
        hour = int(dt.strftime("%I"))
        return dt.strftime(f"%a, %d %b %Y at {hour}:%M %p")
    except Exception:
        return ts_str[:16]


# ── Category helpers ─────────────────────────────────────────────────────────

_CATEGORY_ICONS = {
    "conversation": "💬", "fact": "📌", "preference": "⚙",
    "task": "✅", "other": "🗒",
}
_VALID_CATEGORIES = set(_CATEGORY_ICONS.keys())


def _icon(category: str) -> str:
    return _CATEGORY_ICONS.get(category, "🗒")


# ── Write ────────────────────────────────────────────────────────────────────

def add_exchange(user_id: str, user_msg: str, assistant_msg: str) -> None:
    """Store a conversation turn in ChromaDB + MongoDB."""
    if not assistant_msg or len(assistant_msg.strip()) < MEMORY_MIN_ASSISTANT_LEN:
        return

    ts = _now_iso()
    content = f"User: {user_msg}\nAssistant: {assistant_msg}"

    # ChromaDB — semantic long-term store (per-user collection)
    col = _get_col(user_id, "conversations")
    try:
        col.add(
            documents=[content],
            ids=[ts],
            metadatas=[{
                "timestamp": ts, "category": "conversation",
                "user": user_msg[:500], "assistant": assistant_msg[:500],
            }],
        )
    except Exception as e:
        # Don't fail the request — semantic recall is best-effort — but
        # surface the cause so misconfigured Chroma installs are visible.
        _log.warning("ChromaDB add() failed for user %s: %s", user_id, e)

    # MongoDB — replaces JSON ring buffer
    db = get_sync_db()
    from bson import ObjectId
    db.memory_exchanges.insert_one({
        "user_id": ObjectId(user_id) if len(user_id) == 24 else user_id,
        "user_msg": user_msg,
        "assistant_msg": assistant_msg,
        "timestamp": datetime.now(timezone.utc),
    })

    # Prune ChromaDB if too large
    _prune_old_conversations(user_id)


def save_memory(user_id: str, content: str, category: str = "fact", label: str = "") -> str:
    """Explicitly save a named fact/preference/task to long-term memory."""
    if not content or len(content.strip()) < 3:
        return "Memory content is too short to save."

    category = category if category in _VALID_CATEGORIES else "fact"
    ts = _now_iso()
    doc_id = f"fact_{ts}"
    label = label.strip() or content[:60]

    facts_col = _get_col(user_id, "facts")
    try:
        facts_col.add(
            documents=[content],
            ids=[doc_id],
            metadatas=[{"timestamp": ts, "category": category, "label": label}],
        )
    except Exception as e:
        return f"Failed to save memory: {e}"

    icon = _icon(category)
    return (
        f"**Memory Saved** {icon}\n"
        f"   Category: {category}\n"
        f"   Label:    {label}\n"
        f"   Content:  {content[:200]}{'...' if len(content) > 200 else ''}\n"
        f"   Stored:   Just now"
    )


# ── Read ─────────────────────────────────────────────────────────────────────

def get_recent_context(user_id: str, n: int = 4) -> list[dict]:
    """Return last n exchanges as LLM message dicts from MongoDB."""
    db = get_sync_db()
    from bson import ObjectId
    uid = ObjectId(user_id) if len(user_id) == 24 else user_id
    cursor = db.memory_exchanges.find(
        {"user_id": uid},
        sort=[("timestamp", -1)],
        limit=n,
    )
    exchanges = list(cursor)
    exchanges.reverse()  # oldest first

    messages = []
    for ex in exchanges:
        if ex.get("assistant_msg", "").strip():
            messages.append({"role": "user",      "content": ex["user_msg"]})
            messages.append({"role": "assistant",  "content": ex["assistant_msg"]})
    return messages


def search_memory(user_id: str, query: str, n: int = 3) -> str:
    """Semantic search over user's past conversations."""
    col = _get_col(user_id, "conversations")
    try:
        total = col.count()
        if total == 0:
            return ""
        results = col.query(
            query_texts=[query],
            n_results=min(n, total),
            include=["documents", "metadatas", "distances"],
        )
        docs = results.get("documents", [[]])[0]
        distances = results.get("distances", [[]])[0]

        if not docs:
            return ""

        filtered = [
            (doc, dist) for doc, dist in zip(docs, distances) if dist < 1.2
        ]
        if not filtered:
            return ""

        return "\n---\n".join(doc for doc, _ in filtered)
    except Exception as e:
        _log.warning("ChromaDB search_memory() failed for user %s: %s", user_id, e)
        return ""


def recall_memory(user_id: str, query: str, n: int = 5) -> str:
    """Rich memory recall — searches conversations + saved facts."""
    results = []

    col = _get_col(user_id, "conversations")
    try:
        total = col.count()
        if total > 0:
            res = col.query(
                query_texts=[query], n_results=min(n, total),
                include=["documents", "metadatas", "distances"],
            )
            for doc, meta, dist in zip(
                res.get("documents", [[]])[0],
                res.get("metadatas", [[]])[0],
                res.get("distances", [[]])[0],
            ):
                if dist < 1.3:
                    results.append({
                        "doc": doc, "meta": meta, "dist": dist,
                        "source": "conversation",
                        "category": meta.get("category", "conversation"),
                        "timestamp": meta.get("timestamp", ""),
                    })
    except Exception:
        pass

    facts_col = _get_col(user_id, "facts")
    try:
        total_facts = facts_col.count()
        if total_facts > 0:
            res = facts_col.query(
                query_texts=[query], n_results=min(n, total_facts),
                include=["documents", "metadatas", "distances"],
            )
            for doc, meta, dist in zip(
                res.get("documents", [[]])[0],
                res.get("metadatas", [[]])[0],
                res.get("distances", [[]])[0],
            ):
                if dist < 1.3:
                    results.append({
                        "doc": doc, "meta": meta, "dist": dist,
                        "source": "saved",
                        "category": meta.get("category", "fact"),
                        "timestamp": meta.get("timestamp", ""),
                    })
    except Exception:
        pass

    if not results:
        return f"No relevant memories found for **'{query}'**."

    results.sort(key=lambda r: r["dist"])
    results = results[:n]

    lines = [f"**Memory Recall** - '{query}' ({len(results)} result(s))\n"]
    for i, r in enumerate(results, 1):
        cat = r["category"]
        icon = _icon(cat)
        age = _relative_age(r["timestamp"]) if r["timestamp"] else "Unknown"
        relevance = max(0, round((1 - r["dist"] / 2) * 100))
        doc = r["doc"]
        if r["source"] == "conversation" and len(doc) > 300:
            doc = doc[:300].rsplit("\n", 1)[0] + "..."
        lines.append(
            f"{i}. {icon} **[{cat}]**  -  {age}  -  relevance: {relevance}%\n"
            f"   {doc.strip()}"
        )
        lines.append("")

    return "\n".join(lines).strip()


def list_saved_memories(user_id: str, category_filter: str = "") -> str:
    """List all explicitly saved memories (facts, preferences, tasks)."""
    facts_col = _get_col(user_id, "facts")
    try:
        total = facts_col.count()
        if total == 0:
            return "No saved memories found. Use save_memory() to store facts, preferences, or tasks."

        result = facts_col.get(
            limit=100, include=["documents", "metadatas"],
            where={"category": {"$eq": category_filter}} if category_filter else None,
        )
        docs = result.get("documents", [])
        metadatas = result.get("metadatas", [])
        if not docs:
            return f"No saved memories in category **'{category_filter}'**."

        groups: dict[str, list] = {}
        for doc, meta in zip(docs, metadatas):
            cat = meta.get("category", "other")
            groups.setdefault(cat, []).append((doc, meta))

        lines = [f"**Saved Memories** ({len(docs)} total)\n"]
        for cat in sorted(groups.keys()):
            icon = _icon(cat)
            items = groups[cat]
            lines.append(f"-- {icon} {cat.title()} ({len(items)}) --")
            for doc, meta in sorted(items, key=lambda x: x[1].get("timestamp", ""), reverse=True):
                age = _relative_age(meta.get("timestamp", ""))
                label = meta.get("label", doc[:50])
                lines.append(f"   - **{label}** - {age}")
                if len(doc) > len(label) + 5:
                    lines.append(f"     {doc[:160].strip()}{'...' if len(doc) > 160 else ''}")
            lines.append("")
        return "\n".join(lines).strip()
    except Exception as e:
        return f"Memory list error: {e}"


def memory_stats(user_id: str) -> str:
    """Return a summary of what's stored in memory."""
    col = _get_col(user_id, "conversations")
    facts_col = _get_col(user_id, "facts")
    try:
        conv_total = col.count()
        facts_total = facts_col.count()

        db = get_sync_db()
        from bson import ObjectId
        uid = ObjectId(user_id) if len(user_id) == 24 else user_id
        recent_count = db.memory_exchanges.count_documents({"user_id": uid})

        lines = ["**Memory Overview**\n"]
        lines.append(f"Conversations indexed: {conv_total}")
        lines.append(f"Recent exchanges (MongoDB): {recent_count}")
        lines.append(f"Saved memories: {facts_total}")

        if conv_total == 0 and facts_total == 0:
            lines.append("\nMemory is empty. Start chatting to build up context!")
        else:
            lines.append("\nMemory is active and indexing your conversations.")
        return "\n".join(lines)
    except Exception as e:
        return f"Memory stats error: {e}"


# ── Maintenance ──────────────────────────────────────────────────────────────

def delete_memory(user_id: str, label_or_query: str) -> str:
    """Delete a specific saved memory by matching label or content."""
    facts_col = _get_col(user_id, "facts")
    try:
        total = facts_col.count()
        if total == 0:
            return "No saved memories to delete."

        result = facts_col.get(limit=100, include=["documents", "metadatas"])
        docs = result.get("documents", [])
        metas = result.get("metadatas", [])
        ids = result.get("ids", [])

        q = label_or_query.lower().strip()
        best_id = best_label = best_content = None

        for doc_id, doc, meta in zip(ids, docs, metas):
            label = meta.get("label", "").lower()
            if q in label or label in q or q in doc.lower():
                best_id = doc_id
                best_label = meta.get("label", doc[:60])
                best_content = doc
                break

        if not best_id:
            try:
                res = facts_col.query(
                    query_texts=[label_or_query], n_results=1,
                    include=["documents", "metadatas", "distances"],
                )
                if res["ids"][0] and res["distances"][0][0] < 1.0:
                    best_id = res["ids"][0][0]
                    best_label = res["metadatas"][0][0].get("label", res["documents"][0][0][:60])
                    best_content = res["documents"][0][0]
            except Exception:
                pass

        if not best_id:
            return f"No memory found matching **'{label_or_query}'**."

        facts_col.delete(ids=[best_id])
        return (
            f"**Memory Deleted**\n"
            f"   Label:   {best_label}\n"
            f"   Content: {(best_content or '')[:160]}"
        )
    except Exception as e:
        return f"Memory delete error: {e}"


def _prune_old_conversations(user_id: str) -> None:
    col = _get_col(user_id, "conversations")
    try:
        total = col.count()
        if total <= MEMORY_CAP_PER_USER:
            return
        excess = total - MEMORY_CAP_PER_USER
        result = col.get(limit=excess, include=["metadatas"])
        ids_to_delete = result.get("ids", [])
        if ids_to_delete:
            col.delete(ids=ids_to_delete)
    except Exception as e:
        _log.warning("ChromaDB prune failed for user %s: %s", user_id, e)


def clear_memory(user_id: str) -> None:
    """Wipe all memory for a specific user."""
    conv_key = f"conversations_{user_id}"
    facts_key = f"facts_{user_id}"

    for key in [conv_key, facts_key]:
        try:
            _client.delete_collection(key)
        except Exception:
            pass
        _col_cache.pop(key, None)

    # Clear MongoDB memory data + conversations
    db = get_sync_db()
    from bson import ObjectId
    uid = ObjectId(user_id) if len(user_id) == 24 else user_id
    # conversations & memory_exchanges store user_id as ObjectId
    # saved_memories & others store as str — delete both forms to be safe
    db.memory_exchanges.delete_many({"user_id": uid})
    db.conversations.delete_many({"user_id": uid})
    db.saved_memories.delete_many({"user_id": {"$in": [uid, str(user_id)]}})
