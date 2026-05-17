"""
Custom Routines Tool — Per-user, MongoDB-backed
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
User-defined multi-step automation chains stored in MongoDB.

Each routine is a named sequence of tool calls (with preset args) that can
be executed in one command. Routines are scoped per-user.

Example routines:
  "morning"    → email_digest + read_calendar + list_tasks
  "end of day" → email_digest + list_tasks + read_calendar (tomorrow)
"""
import json

from app.core.database import get_sync_db
from app.core.user_context import get_current_user_sync


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_user_id() -> str:
    """Get user_id from thread-local context."""
    user = get_current_user_sync()
    if user and "_id" in user:
        return str(user["_id"])
    return ""


def _col():
    """Get the routines collection (sync PyMongo)."""
    return get_sync_db().routines


# ── Tool functions ───────────────────────────────────────────────────────────

def create_routine(name: str, steps_json: str) -> str:
    """
    Create or update a custom routine.

    Args:
        name: Routine name (e.g., "morning routine", "end of day")
        steps_json: JSON array of steps. Each step:
            {"tool": "tool_name", "args": {...}, "label": "optional description"}
    """
    user_id = _get_user_id()
    if not user_id:
        return "Routine error: not authenticated."

    name = name.strip().lower()
    if not name:
        return "Routine error: name cannot be empty."

    try:
        steps = json.loads(steps_json) if isinstance(steps_json, str) else steps_json
    except json.JSONDecodeError:
        return "Routine error: steps_json is not valid JSON. Use format: [{\"tool\": \"...\", \"args\": {...}}]"

    if not isinstance(steps, list) or len(steps) == 0:
        return "Routine error: steps must be a non-empty array."

    for i, step in enumerate(steps):
        if not isinstance(step, dict) or "tool" not in step:
            return f"Routine error: step {i+1} must have a 'tool' field."

    _col().update_one(
        {"user_id": user_id, "name": name},
        {"$set": {"user_id": user_id, "name": name, "steps": steps}},
        upsert=True,
    )

    step_list = "\n".join(
        f"  {i+1}. {s.get('label', s['tool'])}" for i, s in enumerate(steps)
    )
    return f"✅ Routine **'{name}'** saved with {len(steps)} steps:\n{step_list}"


def run_routine(name: str) -> str:
    """
    Execute a saved routine by name. Runs each step sequentially and
    collects results into a formatted summary.
    """
    user_id = _get_user_id()
    if not user_id:
        return "Routine error: not authenticated."

    name = name.strip().lower()
    routine = _col().find_one({"user_id": user_id, "name": name})

    if not routine:
        # Fuzzy match
        all_routines = list(_col().find({"user_id": user_id}, {"name": 1}))
        names = [r["name"] for r in all_routines]
        matches = [k for k in names if name in k or k in name]
        if len(matches) == 1:
            routine = _col().find_one({"user_id": user_id, "name": matches[0]})
        elif matches:
            return f"Multiple routines match: {', '.join(matches)}. Be more specific."
        else:
            available = ", ".join(names) if names else "none"
            return f"Routine **'{name}'** not found. Available: {available}"

    steps = routine["steps"]

    # Lazy import to avoid circular dependency
    from app.services.tool_registry import execute_tool

    sections: list[str] = [
        f"# ▶ Running routine: **{routine['name']}** ({len(steps)} steps)\n"
    ]

    for i, step in enumerate(steps, 1):
        tool_name = step["tool"]
        args = step.get("args", {})
        label = step.get("label", tool_name)

        sections.append(f"### Step {i}: {label}")
        try:
            result = execute_tool(tool_name, args, user_id=user_id)
            if len(result) > 1500:
                result = result[:1500] + "\n… (truncated)"
            sections.append(result)
        except Exception as e:
            sections.append(f"⚠ Error: {e}")
        sections.append("")

    sections.append("---\n✅ Routine complete.")
    return "\n".join(sections)


def list_routines() -> str:
    """List all saved routines for the current user."""
    user_id = _get_user_id()
    if not user_id:
        return "Routine error: not authenticated."

    routines = list(_col().find({"user_id": user_id}))
    if not routines:
        return "No routines saved yet. Create one with create_routine."

    lines = [f"📋 **Saved Routines** ({len(routines)})\n"]
    for routine in routines:
        steps = routine["steps"]
        step_list = ", ".join(s.get("label", s["tool"]) for s in steps)
        lines.append(f"**{routine['name']}** — {len(steps)} steps: {step_list}")
    return "\n".join(lines)


def delete_routine(name: str) -> str:
    """Delete a saved routine by name."""
    user_id = _get_user_id()
    if not user_id:
        return "Routine error: not authenticated."

    name = name.strip().lower()
    result = _col().delete_one({"user_id": user_id, "name": name})

    if result.deleted_count == 0:
        # Fuzzy match
        all_routines = list(_col().find({"user_id": user_id}, {"name": 1}))
        names = [r["name"] for r in all_routines]
        matches = [k for k in names if name in k or k in name]
        if len(matches) == 1:
            _col().delete_one({"user_id": user_id, "name": matches[0]})
            return f"🗑 Routine **'{matches[0]}'** deleted."
        available = ", ".join(names) if names else "none"
        return f"Routine **'{name}'** not found. Available: {available}"

    return f"🗑 Routine **'{name}'** deleted."
