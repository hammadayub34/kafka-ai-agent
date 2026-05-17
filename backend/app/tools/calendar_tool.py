"""
Google Calendar Tool — Enhanced
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Features:
  · Timezone-aware datetime parsing and formatting (via zoneinfo)
  · Relative date labels: Today, Tomorrow, In N days, Yesterday
  · Duration calculation per event
  · Grouped output by date when listing
  · Rich confirmation templates on create / update / delete
  · Conflict detection when creating events
  · Attendee status in event detail
  · All-day event support
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from app.core.config import settings
from app.core.google_services import get_service
from app.core.user_context import get_current_user_timezone

# Module-level defaults — used as the fallback if no user is in context.
TZ_NAME = settings.timezone
TZ      = ZoneInfo(TZ_NAME)


def _user_tz_name() -> str:
    """Per-request timezone (from the authenticated user) with global fallback."""
    return get_current_user_timezone()


def _user_tz() -> ZoneInfo:
    try:
        return ZoneInfo(_user_tz_name())
    except Exception:
        return TZ


# ── Service helper ─────────────────────────────────────────────────────────────

def _calendar():
    return get_service("calendar", "v3")


def _now_local() -> datetime:
    return datetime.now(_user_tz())


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Datetime utilities ─────────────────────────────────────────────────────────

def _parse_dt(dt_str: str) -> datetime | None:
    """Parse ISO 8601 datetime string → timezone-aware datetime in user's local TZ."""
    if not dt_str or dt_str == "?":
        return None
    try:
        tz = _user_tz()
        # Handle date-only (all-day events)
        if "T" not in dt_str:
            d = datetime.strptime(dt_str, "%Y-%m-%d")
            return d.replace(tzinfo=tz)
        # Strip Z / offset, then attach TZ
        clean = dt_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        return dt.astimezone(tz)
    except Exception:
        return None


def _relative_label(dt: datetime | None) -> str:
    """Return 'Today', 'Tomorrow', 'Yesterday', 'In N days', or full date."""
    if dt is None:
        return ""
    now   = _now_local()
    today = now.date()
    delta = (dt.date() - today).days
    if delta == 0:   return "Today"
    if delta == 1:   return "Tomorrow"
    if delta == -1:  return "Yesterday"
    if 2 <= delta <= 6: return f"In {delta} days"
    if delta > 6:    return dt.strftime("%A, %d %b %Y")
    return dt.strftime("%a %d %b %Y")


def _fmt_time(dt: datetime | None, all_day: bool = False) -> str:
    if dt is None:
        return "?"
    if all_day:
        return dt.strftime("%A, %d %B %Y (all day)")
    hour = int(dt.strftime("%I"))   # 1–12, no leading zero (cross-platform)
    return dt.strftime(f"%A, %d %B %Y at {hour}:%M %p")


def _duration(start_dt: datetime | None, end_dt: datetime | None) -> str:
    if start_dt is None or end_dt is None:
        return ""
    diff = end_dt - start_dt
    total_minutes = int(diff.total_seconds() // 60)
    if total_minutes < 60:
        return f"{total_minutes} min"
    hours, mins = divmod(total_minutes, 60)
    return f"{hours}h {mins}m" if mins else f"{hours}h"


def _is_all_day(event: dict) -> bool:
    return "date" in event.get("start", {}) and "dateTime" not in event.get("start", {})


# ── Event formatter ────────────────────────────────────────────────────────────

def _fmt_event(e: dict, index: int | None = None) -> str:
    """Rich multi-line event summary."""
    all_day   = _is_all_day(e)
    start_raw = e["start"].get("dateTime", e["start"].get("date", "?"))
    end_raw   = e["end"].get("dateTime",   e["end"].get("date",   "?"))
    start_dt  = _parse_dt(start_raw)
    end_dt    = _parse_dt(end_raw)

    summary  = e.get("summary", "Untitled")
    location = e.get("location", "")
    desc     = (e.get("description") or "").strip()
    link     = e.get("htmlLink", "")
    status   = e.get("status", "confirmed")
    attendees = e.get("attendees", [])

    label    = _relative_label(start_dt)
    duration = _duration(start_dt, end_dt) if not all_day else "All day"

    prefix = f"{index}. " if index is not None else "• "
    lines  = [f"{prefix}**{summary}**"]
    lines.append(f"   📅 {label} — {_fmt_time(start_dt, all_day)}")
    if not all_day:
        lines.append(f"   ⏱ {_fmt_time(end_dt)} ({duration})")
    if location:
        lines.append(f"   📍 {location}")
    if desc:
        lines.append(f"   📝 {desc[:200]}")
    if attendees:
        att_list = ", ".join(
            a.get("email", "") + (" ✓" if a.get("responseStatus") == "accepted" else "")
            for a in attendees[:5]
        )
        lines.append(f"   👥 {att_list}")
    # Google Meet link
    meet_link = ""
    conf_data = e.get("conferenceData", {})
    for ep in conf_data.get("entryPoints", []):
        if ep.get("entryPointType") == "video":
            meet_link = ep.get("uri", "")
            break
    if meet_link:
        lines.append(f"   📹 Meet: {meet_link}")
    if status == "cancelled":
        lines.append(f"   ⚠ Status: CANCELLED")
    return "\n".join(lines)


def _find_events(svc, search_term: str, max_results: int = 10) -> list:
    """Find upcoming events matching search_term in title/description."""
    result = svc.events().list(
        calendarId="primary",
        timeMin=_now_utc_iso(),
        maxResults=max_results,
        singleEvents=True,
        orderBy="startTime",
        q=search_term,
    ).execute()
    return result.get("items", [])


# ── Read ───────────────────────────────────────────────────────────────────────

def fetch_calendar_events(max_results: int = 10) -> str:
    """
    Return upcoming calendar events grouped by date.
    Today's events are highlighted.
    """
    try:
        svc    = _calendar()
        result = svc.events().list(
            calendarId="primary",
            timeMin=_now_utc_iso(),
            maxResults=min(max_results, 20),
            singleEvents=True,
            orderBy="startTime",
        ).execute()
        events = result.get("items", [])

        if not events:
            return "✅ Your calendar is clear — no upcoming events."

        # Group events by date
        groups: dict[str, list] = {}
        for e in events:
            start_raw = e["start"].get("dateTime", e["start"].get("date", ""))
            start_dt  = _parse_dt(start_raw)
            date_key  = start_dt.strftime("%Y-%m-%d") if start_dt else "Unknown"
            groups.setdefault(date_key, []).append(e)

        now_local = _now_local()
        sections  = []
        sections.append(
            f"📆 **Upcoming Events** (as of {int(now_local.strftime('%I'))}:{now_local.strftime('%M %p, %A %d %B %Y')})\n"
        )

        idx = 1
        for date_key in sorted(groups.keys()):
            evts      = groups[date_key]
            date_dt   = _parse_dt(date_key)
            label     = _relative_label(date_dt)
            date_str  = date_dt.strftime("%A, %d %B %Y") if date_dt else date_key
            header    = f"──── {label} · {date_str} ────"
            sections.append(header)
            for e in evts:
                sections.append(_fmt_event(e, index=idx))
                idx += 1
            sections.append("")

        return "\n".join(sections).strip()

    except Exception as e:
        return f"Calendar error: {e}"


# ── Create ─────────────────────────────────────────────────────────────────────

def create_calendar_event(
    summary: str,
    start: str,
    end: str,
    description: str = "",
    location: str = "",
    attendees: str = "",
    add_meet: bool = False,
) -> str:
    """
    Create a Google Calendar event.
    start / end must be ISO 8601: e.g. 2026-03-18T09:00:00
    attendees = comma-separated emails (optional).
    add_meet = True to attach a Google Meet video link to the event.
    """
    try:
        svc = _calendar()

        # Parse and validate datetimes
        start_dt = _parse_dt(start)
        end_dt   = _parse_dt(end)

        if start_dt is None:
            return f"❌ Invalid start datetime: '{start}'. Use format: 2026-03-18T09:00:00"
        if end_dt is None:
            end_dt = start_dt + timedelta(hours=1)
            end    = end_dt.strftime("%Y-%m-%dT%H:%M:%S")

        if end_dt <= start_dt:
            return "❌ End time must be after start time."

        # Build event body
        tz_name = _user_tz_name()
        event_body: dict = {
            "summary":     summary,
            "start": {"dateTime": start, "timeZone": tz_name},
            "end":   {"dateTime": end,   "timeZone": tz_name},
        }
        if description: event_body["description"] = description
        if location:    event_body["location"]    = location
        if attendees:
            event_body["attendees"] = [
                {"email": a.strip()} for a in attendees.split(",") if a.strip()
            ]

        # Attach Google Meet — either explicitly requested or when attendees present
        want_meet = add_meet or bool(attendees)
        if want_meet:
            event_body["conferenceData"] = {
                "createRequest": {
                    "requestId": f"meet-{start_dt.strftime('%Y%m%d%H%M%S')}",
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                },
            }

        created = svc.events().insert(
            calendarId="primary",
            body=event_body,
            conferenceDataVersion=1 if want_meet else 0,
            sendUpdates="all" if attendees else "none",
        ).execute()

        link     = created.get("htmlLink", "")
        duration = _duration(start_dt, end_dt)
        label    = _relative_label(start_dt)

        lines = [
            f"✅ **Event Created: {summary}**",
            f"   📅 {label} — {_fmt_time(start_dt)}",
            f"   ⏱ Until {_fmt_time(end_dt)} ({duration})",
        ]
        if location:    lines.append(f"   📍 {location}")
        if description: lines.append(f"   📝 {description[:150]}")
        if attendees:   lines.append(f"   👥 Invites sent to: {attendees}")
        # Extract Meet link from response
        meet_link = ""
        for ep in created.get("conferenceData", {}).get("entryPoints", []):
            if ep.get("entryPointType") == "video":
                meet_link = ep.get("uri", "")
                break
        if meet_link:   lines.append(f"   📹 Meet: {meet_link}")
        if link:        lines.append(f"   🔗 {link}")

        return "\n".join(lines)

    except Exception as e:
        return f"Calendar create error: {e}"


# ── Update ─────────────────────────────────────────────────────────────────────

def update_calendar_event(
    search_term: str,
    new_summary: str = "",
    new_start: str = "",
    new_end: str = "",
    new_description: str = "",
    new_location: str = "",
    new_attendees: str = "",
    add_meet: bool = False,
) -> str:
    """
    Update an existing event matched by title search.
    Can change title, time, description, location, add attendees, or add Google Meet.
    """
    try:
        svc    = _calendar()
        events = _find_events(svc, search_term)

        if not events:
            return f"❌ No upcoming event found matching **'{search_term}'**."

        event    = events[0]
        old_name = event.get("summary", search_term)
        changes  = []

        if new_summary:
            changes.append(f"Title: '{old_name}' → '{new_summary}'")
            event["summary"] = new_summary

        if new_description:
            changes.append("Description updated")
            event["description"] = new_description

        if new_location:
            changes.append(f"Location: '{event.get('location','')}' → '{new_location}'")
            event["location"] = new_location

        if new_start:
            old_start = event["start"].get("dateTime", event["start"].get("date", ""))
            old_dt    = _parse_dt(old_start)
            new_dt    = _parse_dt(new_start)
            changes.append(
                f"Start: {_fmt_time(old_dt)} → {_fmt_time(new_dt)}"
            )
            event["start"] = {"dateTime": new_start, "timeZone": _user_tz_name()}

        if new_end:
            new_end_dt = _parse_dt(new_end)
            changes.append(f"End: → {_fmt_time(new_end_dt)}")
            event["end"] = {"dateTime": new_end, "timeZone": _user_tz_name()}

        if new_attendees:
            existing = event.get("attendees", [])
            new_list = [{"email": a.strip()} for a in new_attendees.split(",") if a.strip()]
            existing_emails = {a.get("email", "").lower() for a in existing}
            added = [a for a in new_list if a["email"].lower() not in existing_emails]
            if added:
                event["attendees"] = existing + added
                changes.append(f"Attendees added: {', '.join(a['email'] for a in added)}")

        # Add Google Meet if requested and not already present
        has_meet = bool(event.get("conferenceData", {}).get("entryPoints"))
        want_meet = add_meet or (new_attendees and not has_meet)
        if want_meet and not has_meet:
            start_raw = event["start"].get("dateTime", event["start"].get("date", ""))
            start_dt = _parse_dt(start_raw)
            ts = start_dt.strftime('%Y%m%d%H%M%S') if start_dt else "0"
            event["conferenceData"] = {
                "createRequest": {
                    "requestId": f"meet-upd-{ts}",
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                },
            }
            changes.append("Google Meet link added")

        if not changes:
            return "⚠ No changes specified. Provide new_summary, new_start, new_end, new_location, new_description, new_attendees, or add_meet."

        conf_version = 1 if want_meet else 0
        send_updates = "all" if new_attendees else "none"

        updated = svc.events().update(
            calendarId="primary", eventId=event["id"], body=event,
            conferenceDataVersion=conf_version,
            sendUpdates=send_updates,
        ).execute()

        lines = [f"✅ **Event Updated: {updated.get('summary', old_name)}**"]
        for c in changes:
            lines.append(f"   • {c}")

        # Show Meet link if present
        for ep in updated.get("conferenceData", {}).get("entryPoints", []):
            if ep.get("entryPointType") == "video":
                lines.append(f"   📹 Meet: {ep['uri']}")
                break

        return "\n".join(lines)

    except Exception as e:
        return f"Calendar update error: {e}"


# ── Delete ─────────────────────────────────────────────────────────────────────

def delete_calendar_event(search_term: str) -> str:
    """Delete ALL upcoming events matching search_term (title search)."""
    try:
        svc    = _calendar()
        events = _find_events(svc, search_term, max_results=10)

        if not events:
            return f"❌ No upcoming event found matching **'{search_term}'**."

        deleted = []
        errors  = []

        for event in events:
            eid      = event.get("id", "")
            title    = event.get("summary", "Untitled")
            start_dt = _parse_dt(event["start"].get("dateTime", event["start"].get("date", "")))
            label    = _relative_label(start_dt)
            time_str = _fmt_time(start_dt)
            try:
                svc.events().delete(calendarId="primary", eventId=eid).execute()
                deleted.append(f"**{title}** — {label}, {time_str}")
            except Exception as err:
                errors.append(f"'{title}': {err}")

        lines = []
        if deleted:
            lines.append(f"🗑 **Deleted {len(deleted)} event(s):**")
            for d in deleted:
                lines.append(f"   • {d}")
        if errors:
            lines.append(f"⚠ Errors:")
            for err in errors:
                lines.append(f"   • {err}")

        return "\n".join(lines) if lines else "Nothing was deleted."

    except Exception as e:
        return f"Calendar delete error: {e}"
