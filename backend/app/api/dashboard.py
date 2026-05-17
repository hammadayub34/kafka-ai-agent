"""
Dashboard endpoint — returns structured JSON for the personal dashboard.
Fetches emails, calendar events, and tasks in one call.
Plan-aware: Google data only for pro users with Google connected.
"""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends

from app.core.config import settings
from app.core.google_services import get_service
from app.core.auth import get_current_user
from app.core.user_context import set_current_user, clear_current_user
from app.tools.news_tool import fetch_news_json

router = APIRouter(tags=["dashboard"])

TZ_NAME = settings.timezone
TZ = ZoneInfo(TZ_NAME)


def _now_local() -> datetime:
    return datetime.now(TZ)


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _relative_age(date_str: str) -> str:
    """Relative time label for email dates."""
    if not date_str:
        return ""
    from email.utils import parsedate_to_datetime
    try:
        dt = parsedate_to_datetime(date_str).astimezone(timezone.utc)
    except Exception:
        return date_str
    now = datetime.now(timezone.utc)
    secs = int((now - dt).total_seconds())
    if secs < 60:        return "Just now"
    if secs < 3600:      return f"{secs // 60}m ago"
    if secs < 86400:     return f"{secs // 3600}h ago"
    if secs < 172800:    return "Yesterday"
    if secs < 7 * 86400: return f"{secs // 86400}d ago"
    return dt.strftime("%d %b")


def _clean_sender(from_header: str) -> tuple[str, str]:
    import re
    m = re.match(r'^"?([^"<]+)"?\s*<([^>]+)>', from_header.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return from_header.strip(), from_header.strip()


def _fetch_emails_json(max_results: int = 6) -> list[dict]:
    """Return recent emails as structured dicts."""
    try:
        svc = get_service("gmail", "v1")
        result = svc.users().messages().list(
            userId="me", q="is:inbox", maxResults=max_results,
        ).execute()
        msgs = result.get("messages", [])
        out = []
        for m in msgs:
            full = svc.users().messages().get(
                userId="me", id=m["id"], format="metadata",
                metadataHeaders=["Subject", "From", "Date"],
            ).execute()
            headers = {h["name"]: h["value"] for h in full["payload"]["headers"]}
            label_ids = full.get("labelIds", [])
            name, email = _clean_sender(headers.get("From", ""))
            out.append({
                "id": m["id"],
                "from_name": name,
                "from_email": email,
                "subject": headers.get("Subject", "(No subject)"),
                "snippet": full.get("snippet", "")[:120],
                "age": _relative_age(headers.get("Date", "")),
                "unread": "UNREAD" in label_ids,
                "starred": "STARRED" in label_ids,
            })
        return out
    except Exception as e:
        return [{"error": str(e)}]


def _fetch_events_json(max_results: int = 8) -> list[dict]:
    """Return upcoming calendar events as structured dicts."""
    try:
        svc = get_service("calendar", "v3")
        result = svc.events().list(
            calendarId="primary",
            timeMin=_now_utc_iso(),
            maxResults=max_results,
            singleEvents=True,
            orderBy="startTime",
        ).execute()
        events = result.get("items", [])
        now = _now_local()
        out = []
        for e in events:
            all_day = "date" in e.get("start", {}) and "dateTime" not in e.get("start", {})
            start_raw = e["start"].get("dateTime", e["start"].get("date", ""))
            end_raw = e["end"].get("dateTime", e["end"].get("date", ""))

            # Parse start
            start_dt = None
            try:
                if "T" in start_raw:
                    start_dt = datetime.fromisoformat(start_raw.replace("Z", "+00:00")).astimezone(TZ)
                else:
                    start_dt = datetime.strptime(start_raw, "%Y-%m-%d").replace(tzinfo=TZ)
            except Exception:
                pass

            # Relative label
            label = ""
            if start_dt:
                delta = (start_dt.date() - now.date()).days
                if delta == 0:   label = "Today"
                elif delta == 1: label = "Tomorrow"
                elif 2 <= delta <= 6: label = f"In {delta} days"
                else: label = start_dt.strftime("%a, %d %b")

            # Meet link
            meet_link = ""
            for ep in e.get("conferenceData", {}).get("entryPoints", []):
                if ep.get("entryPointType") == "video":
                    meet_link = ep.get("uri", "")
                    break

            out.append({
                "id": e.get("id", ""),
                "summary": e.get("summary", "Untitled"),
                "start": start_raw,
                "end": end_raw,
                "all_day": all_day,
                "label": label,
                "time": start_dt.strftime("%I:%M %p").lstrip("0") if start_dt and not all_day else "All day",
                "location": e.get("location", ""),
                "meet_link": meet_link,
                "attendees": len(e.get("attendees", [])),
            })
        return out
    except Exception as e:
        return [{"error": str(e)}]


def _fetch_tasks_json(max_results: int = 10) -> list[dict]:
    """Return tasks as structured dicts."""
    try:
        svc = get_service("tasks", "v1")
        result = svc.tasks().list(
            tasklist="@default", maxResults=max_results,
            showCompleted=False,
        ).execute()
        tasks = result.get("items", [])
        now = _now_local()
        out = []
        for t in tasks:
            due = t.get("due", "")
            due_dt = None
            if due:
                try:
                    due_dt = datetime.fromisoformat(due.replace("Z", "+00:00")).astimezone(TZ)
                except Exception:
                    pass

            due_label = ""
            overdue = False
            if due_dt:
                delta = (due_dt.date() - now.date()).days
                if delta < 0:
                    due_label = f"Overdue ({abs(delta)}d)"
                    overdue = True
                elif delta == 0: due_label = "Today"
                elif delta == 1: due_label = "Tomorrow"
                elif delta <= 6: due_label = f"In {delta} days"
                else: due_label = due_dt.strftime("%d %b")

            out.append({
                "id": t.get("id", ""),
                "title": t.get("title", "Untitled"),
                "notes": (t.get("notes") or "")[:100],
                "due": due[:10] if due else "",
                "due_label": due_label,
                "overdue": overdue,
                "status": t.get("status", "needsAction"),
            })
        return out
    except Exception as e:
        return [{"error": str(e)}]


@router.get("/dashboard")
async def get_dashboard(user: dict = Depends(get_current_user)):
    """
    Aggregated dashboard data: emails, calendar events, tasks, and metadata.
    Google data only available for pro users with Google connected.
    """
    now = _now_local()
    plan = user.get("plan", "free")
    google_ok = user.get("google_connected", False)

    # Google cards: only for pro users who have connected Google
    if plan == "pro" and google_ok:
        # Set thread-local user context so get_service() can load per-user creds
        set_current_user(user)
        try:
            emails = _fetch_emails_json()
            events = _fetch_events_json()
            tasks = _fetch_tasks_json()
        finally:
            clear_current_user()
    elif plan == "free":
        emails = [{"error": "upgrade_required"}]
        events = [{"error": "upgrade_required"}]
        tasks = [{"error": "upgrade_required"}]
    else:
        # Pro but Google not connected
        emails = [{"error": "google_not_connected"}]
        events = [{"error": "google_not_connected"}]
        tasks = [{"error": "google_not_connected"}]

    return {
        "timestamp": now.isoformat(),
        "date": now.strftime("%A, %d %B %Y"),
        "time": now.strftime("%I:%M %p").lstrip("0"),
        "timezone": TZ_NAME,
        "plan": plan,
        "google_connected": google_ok,
        "emails": emails,
        "events": events,
        "tasks": tasks,
        "news": fetch_news_json(max_results=6),
    }
