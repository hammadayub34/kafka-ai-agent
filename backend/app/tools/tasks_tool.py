"""
Google Tasks Tool — Enhanced
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Features:
  · Timezone-aware due dates with relative labels (Due tomorrow, Overdue, etc.)
  · Separate pending / completed sections in list output
  · Overdue detection and highlighting
  · Update tasks (title, notes, due date)
  · Due date normalization (accepts YYYY-MM-DD, ISO 8601, RFC 3339)
  · Subtask display (indented under parent)
  · Rich formatted output matching calendar/email tool style
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from app.core.config import settings
from app.core.google_services import get_service

TZ_NAME = settings.timezone
TZ      = ZoneInfo(TZ_NAME)


# ── Service helper ─────────────────────────────────────────────────────────────

def _tasks():
    return get_service("tasks", "v1")


def _now_local() -> datetime:
    return datetime.now(TZ)


# ── Date utilities ─────────────────────────────────────────────────────────────

def _parse_due(due_str: str) -> datetime | None:
    """Parse a due date string → timezone-aware datetime in local TZ."""
    if not due_str:
        return None
    try:
        # Google Tasks due dates are RFC 3339: "2026-04-10T00:00:00.000Z"
        clean = due_str.replace("Z", "+00:00")
        if "T" in clean:
            dt = datetime.fromisoformat(clean)
            return dt.astimezone(TZ)
        # Date-only: YYYY-MM-DD
        d = datetime.strptime(clean[:10], "%Y-%m-%d")
        return d.replace(tzinfo=TZ)
    except Exception:
        return None


def _normalize_due(due_input: str) -> str:
    """
    Normalize a user-supplied due date to RFC 3339 for Google Tasks API.
    Accepts: YYYY-MM-DD, YYYY-MM-DDThh:mm:ss, ISO with Z, etc.
    Returns: YYYY-MM-DDT00:00:00.000Z
    """
    if not due_input:
        return ""
    # Strip any time component — Tasks API only uses date portion anyway
    date_part = due_input.strip()[:10]
    try:
        datetime.strptime(date_part, "%Y-%m-%d")
        return f"{date_part}T00:00:00.000Z"
    except ValueError:
        return due_input  # pass through and let API handle it


def _relative_due(dt: datetime | None) -> str:
    """Return 'Today', 'Tomorrow', 'Overdue (2 days)', 'In 3 days', etc."""
    if dt is None:
        return ""
    today = _now_local().date()
    delta = (dt.date() - today).days
    if delta < -1:   return f"Overdue ({abs(delta)} days)"
    if delta == -1:  return "Overdue (yesterday)"
    if delta == 0:   return "Today"
    if delta == 1:   return "Tomorrow"
    if delta <= 6:   return f"In {delta} days"
    return dt.strftime("%A, %d %B %Y")


def _fmt_date(dt: datetime | None) -> str:
    """Full formatted date for display."""
    if dt is None:
        return ""
    return dt.strftime("%A, %d %B %Y")


def _is_overdue(dt: datetime | None) -> bool:
    if dt is None:
        return False
    return dt.date() < _now_local().date()


# ── Task search ────────────────────────────────────────────────────────────────

def _find_task(svc, title_search: str, tasklist: str = "@default") -> dict | None:
    """Find the first task whose title contains the search string (case-insensitive)."""
    search_lower = title_search.lower()
    result = svc.tasks().list(tasklist=tasklist, maxResults=100, showCompleted=True).execute()
    for task in result.get("items", []):
        if search_lower in task.get("title", "").lower():
            return task
    return None


def _find_task_by_id(svc, task_id: str, tasklist: str = "@default") -> dict | None:
    """Find a task by its exact ID."""
    try:
        return svc.tasks().get(tasklist=tasklist, task=task_id).execute()
    except Exception:
        return None


# ── Format helpers ─────────────────────────────────────────────────────────────

def _fmt_task(task: dict, index: int) -> str:
    """Rich multi-line task summary matching calendar/email tool style."""
    title  = task.get("title", "Untitled")
    status = task.get("status", "needsAction")
    due    = task.get("due", "")
    notes  = (task.get("notes") or "").strip()
    parent = task.get("parent", "")
    updated = task.get("updated", "")

    is_done  = status == "completed"
    due_dt   = _parse_due(due)
    overdue  = _is_overdue(due_dt) and not is_done

    check  = "✅" if is_done else ("🔴" if overdue else "⬜")
    indent = "   " if parent else ""

    lines = [f"{indent}{index}. {check} **{title}**"]

    details = []
    if due_dt:
        rel   = _relative_due(due_dt)
        full  = _fmt_date(due_dt)
        emoji = "⚠" if overdue else "📅"
        details.append(f"{emoji} Due: {rel} — {full}")
    if notes:
        details.append(f"📝 {notes[:200]}")
    if is_done and updated:
        try:
            comp_dt = datetime.fromisoformat(updated.replace("Z", "+00:00")).astimezone(TZ)
            details.append(f"✓ Completed: {_fmt_date(comp_dt)}")
        except Exception:
            pass

    for d in details:
        lines.append(f"{indent}   {d}")

    return "\n".join(lines)


# ── List Tasks ─────────────────────────────────────────────────────────────────

def list_tasks(tasklist: str = "default", max_results: int = 20, show_completed: bool = True) -> str:
    """
    List tasks from a task list, separated into pending and completed sections.
    Overdue tasks are highlighted. Ordered by due date.
    tasklist: task list ID or "default" for the primary list.
    max_results: maximum number of tasks to return (default 20).
    show_completed: whether to include completed tasks (default True).
    """
    try:
        svc = _tasks()
        list_id = "@default" if tasklist in ("default", "@default", "") else tasklist

        result = svc.tasks().list(
            tasklist=list_id,
            maxResults=min(max_results, 100),
            showCompleted=show_completed,
            showHidden=show_completed,
        ).execute()
        tasks = result.get("items", [])

        if not tasks:
            return "✅ No tasks found. Your task list is empty."

        # Split into pending and completed
        pending   = [t for t in tasks if t.get("status") != "completed"]
        completed = [t for t in tasks if t.get("status") == "completed"]

        # Sort pending: overdue first, then by due date (no-date last)
        def _sort_key(t):
            due_dt = _parse_due(t.get("due", ""))
            if due_dt is None:
                return (1, datetime.max.replace(tzinfo=TZ))
            return (0, due_dt)

        pending.sort(key=_sort_key)

        now_local = _now_local()
        overdue_count = sum(1 for t in pending if _is_overdue(_parse_due(t.get("due", ""))))

        lines = [f"📋 **Tasks** (as of {now_local.strftime('%A, %d %B %Y %H:%M')})\n"]

        if overdue_count:
            lines.append(f"⚠ **{overdue_count} overdue task(s)**\n")

        # Pending section
        if pending:
            lines.append(f"──── Pending ({len(pending)}) ────")
            idx = 1
            for t in pending:
                lines.append(_fmt_task(t, idx))
                idx += 1
            lines.append("")

        # Completed section
        if completed and show_completed:
            lines.append(f"──── Completed ({len(completed)}) ────")
            for t in completed:
                lines.append(_fmt_task(t, idx))
                idx += 1
            lines.append("")

        if not pending and completed:
            lines.insert(1, "🎉 All tasks are done!\n")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Tasks error: {e}"


# ── Create Task ────────────────────────────────────────────────────────────────

def create_task(title: str, notes: str = "", due: str = "") -> str:
    """
    Create a new task in the default task list.
    title: task title (required).
    notes: optional description/notes.
    due: optional due date (accepts YYYY-MM-DD or ISO 8601).
    """
    try:
        svc = _tasks()

        body: dict = {"title": title, "status": "needsAction"}
        if notes:
            body["notes"] = notes

        normalized_due = _normalize_due(due)
        if normalized_due:
            body["due"] = normalized_due

        created = svc.tasks().insert(tasklist="@default", body=body).execute()

        due_dt = _parse_due(created.get("due", ""))
        lines = [f"✅ **Task Created: {created.get('title', title)}**"]
        if due_dt:
            rel  = _relative_due(due_dt)
            full = _fmt_date(due_dt)
            lines.append(f"   📅 Due: {rel} — {full}")
        if notes:
            lines.append(f"   📝 {notes[:200]}")

        return "\n".join(lines)

    except Exception as e:
        return f"Task create error: {e}"


# ── Update Task ────────────────────────────────────────────────────────────────

def update_task(
    title_search: str,
    new_title: str = "",
    new_notes: str = "",
    new_due: str = "",
) -> str:
    """
    Update an existing task matched by title search.
    title_search: partial or full title to find (case-insensitive).
    new_title: new title (optional).
    new_notes: new notes/description (optional).
    new_due: new due date in YYYY-MM-DD format (optional).
    """
    try:
        svc  = _tasks()
        task = _find_task(svc, title_search)

        if not task:
            return f"❌ No task found matching **'{title_search}'**."

        old_title = task.get("title", title_search)
        changes = []

        if new_title:
            changes.append(f"Title: '{old_title}' → '{new_title}'")
            task["title"] = new_title

        if new_notes:
            changes.append("Notes updated")
            task["notes"] = new_notes

        if new_due:
            old_due_dt = _parse_due(task.get("due", ""))
            new_due_norm = _normalize_due(new_due)
            new_due_dt = _parse_due(new_due_norm)
            old_label = _fmt_date(old_due_dt) if old_due_dt else "none"
            new_label = _fmt_date(new_due_dt) if new_due_dt else new_due
            changes.append(f"Due: {old_label} → {new_label}")
            task["due"] = new_due_norm

        if not changes:
            return "⚠ No changes specified. Provide new_title, new_notes, or new_due."

        svc.tasks().update(
            tasklist="@default", task=task["id"], body=task,
        ).execute()

        lines = [f"✅ **Task Updated: {task.get('title', old_title)}**"]
        for c in changes:
            lines.append(f"   • {c}")
        return "\n".join(lines)

    except Exception as e:
        return f"Task update error: {e}"


# ── Complete Task ──────────────────────────────────────────────────────────────

def complete_task(title_search: str) -> str:
    """
    Mark a task as completed by searching for it by title.
    title_search: partial or full title to match (case-insensitive).
    """
    try:
        svc  = _tasks()
        task = _find_task(svc, title_search)

        if not task:
            return f"❌ No task found matching **'{title_search}'**."

        title = task.get("title", title_search)

        if task.get("status") == "completed":
            return f"ℹ Task **'{title}'** is already completed."

        task["status"] = "completed"

        svc.tasks().update(
            tasklist="@default", task=task["id"], body=task,
        ).execute()

        due_dt = _parse_due(task.get("due", ""))
        lines = [f"✅ **Task Completed: {title}**"]
        if due_dt:
            was_overdue = _is_overdue(due_dt)
            if was_overdue:
                lines.append(f"   ⚠ Was overdue (due {_fmt_date(due_dt)})")
            else:
                lines.append(f"   📅 Was due: {_relative_due(due_dt)} — {_fmt_date(due_dt)}")
        lines.append(f"   ✓ Completed: {_now_local().strftime('%A, %d %B %Y at %H:%M')}")

        return "\n".join(lines)

    except Exception as e:
        return f"Task complete error: {e}"


# ── Delete Task ────────────────────────────────────────────────────────────────

def delete_task(title_search: str) -> str:
    """
    Delete a task by searching for it by title.
    title_search: partial or full title to match (case-insensitive).
    """
    try:
        svc  = _tasks()
        task = _find_task(svc, title_search)

        if not task:
            return f"❌ No task found matching **'{title_search}'**."

        title  = task.get("title", title_search)
        due_dt = _parse_due(task.get("due", ""))
        status = task.get("status", "needsAction")

        svc.tasks().delete(tasklist="@default", task=task["id"]).execute()

        lines = [f"🗑 **Task Deleted: {title}**"]
        if due_dt:
            lines.append(f"   📅 Was due: {_fmt_date(due_dt)}")
        lines.append(f"   Status was: {'completed' if status == 'completed' else 'pending'}")

        return "\n".join(lines)

    except Exception as e:
        return f"Task delete error: {e}"


# ── List Task Lists ────────────────────────────────────────────────────────────

def list_task_lists() -> str:
    """List all task lists the user has."""
    try:
        svc    = _tasks()
        result = svc.tasklists().list(maxResults=100).execute()
        lists  = result.get("items", [])

        if not lists:
            return "📋 No task lists found."

        lines = [f"📋 **Your Task Lists** ({len(lists)})\n"]
        for i, tl in enumerate(lists, 1):
            name  = tl.get("title", "Untitled")
            tl_id = tl.get("id", "")
            lines.append(f"{i}. **{name}**")
            lines.append(f"   ID: `{tl_id}`")

        return "\n".join(lines)

    except Exception as e:
        return f"Task lists error: {e}"
