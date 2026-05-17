"""
Meeting Prep Tool
━━━━━━━━━━━━━━━━━
Gathers context for an upcoming calendar meeting: event details, attendee
contact info, and recent related emails — formatted as a rich prep brief.

Uses Google Calendar, Gmail, and Contacts APIs via existing project tools.
"""
from datetime import datetime, timezone

from app.core.google_services import get_service
from app.tools.gmail_tool import search_emails
from app.tools.people_tool import search_contacts
from app.tools.calendar_tool import TZ, TZ_NAME, _parse_dt, _fmt_time


def _calendar():
    return get_service("calendar", "v3")


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _find_next_event(search_term: str = "") -> dict | None:
    """
    Find the next upcoming calendar event.
    If search_term is provided, filter by title/description match.
    Returns the raw event dict or None.
    """
    try:
        svc = _calendar()
        params = {
            "calendarId": "primary",
            "timeMin": _now_utc_iso(),
            "maxResults": 10 if search_term else 1,
            "singleEvents": True,
            "orderBy": "startTime",
        }
        if search_term:
            params["q"] = search_term

        result = svc.events().list(**params).execute()
        items = result.get("items", [])
        return items[0] if items else None
    except Exception:
        return None


def _extract_attendees(event: dict) -> list[dict]:
    """Extract attendee info from a calendar event."""
    attendees = []
    for att in event.get("attendees", []):
        attendees.append({
            "email": att.get("email", ""),
            "name": att.get("displayName", ""),
            "status": att.get("responseStatus", "needsAction"),
            "organizer": att.get("organizer", False),
            "self": att.get("self", False),
        })
    return attendees


def _rsvp_icon(status: str) -> str:
    """Map RSVP status to a visual indicator."""
    return {
        "accepted": "✓ Accepted",
        "declined": "✗ Declined",
        "tentative": "? Tentative",
        "needsAction": "… Pending",
    }.get(status, status)


def _enrich_attendee(att: dict) -> dict:
    """
    Try to look up an attendee in Google Contacts to get their name,
    organization, and phone number.
    """
    email = att.get("email", "")
    if not email:
        return att

    enriched = dict(att)
    try:
        result = search_contacts(email, max_results=1)
        # If no match found, the result contains "No contacts found"
        if "No contacts found" in result:
            return enriched

        # Parse out useful details from the formatted contact string
        for line in result.split("\n"):
            stripped = line.strip()
            if stripped.startswith("**") and "**" in stripped[2:]:
                # Extract display name: **Name**
                name = stripped.split("**")[1]
                if name and name != "(no name)":
                    enriched["contact_name"] = name
            elif "🏢" in stripped:
                enriched["organization"] = stripped.replace("🏢", "").strip()
            elif "📞" in stripped:
                enriched["phone"] = stripped.replace("📞", "").strip()

    except Exception:
        pass  # Contact lookup is best-effort

    return enriched


def _search_related_emails(summary: str, attendees: list[dict], max_results: int = 5) -> str:
    """
    Search Gmail for recent messages related to the meeting by title or attendees.
    Returns the raw search result string, or an empty string if nothing found.
    """
    queries_tried: list[str] = []

    # First try: search by meeting title
    if summary:
        title_result = search_emails(summary, max_results=max_results)
        if title_result and "No emails found" not in title_result:
            return title_result
        queries_tried.append(summary)

    # Second try: search by attendee emails (skip self)
    for att in attendees[:3]:
        email = att.get("email", "")
        if att.get("self") or not email:
            continue
        att_result = search_emails(f"from:{email}", max_results=2)
        if att_result and "No emails found" not in att_result:
            return att_result
        queries_tried.append(email)

    return ""


def meeting_prep(search_term: str = "") -> str:
    """
    Build a rich preparation brief for the next upcoming meeting.

    If search_term is provided, finds the next matching event.
    Otherwise, finds the very next event on the calendar.

    Returns a formatted string with:
      - Meeting title, time, and location
      - Attendees with contact details and RSVP status
      - Related recent emails
      - Agenda (from event description)
    """
    try:
        # Find the target event
        event = _find_next_event(search_term)

        if event is None:
            if search_term:
                return f"❌ No upcoming meeting found matching **'{search_term}'**."
            return "✅ No upcoming meetings on your calendar."

        # Extract core event details
        summary = event.get("summary", "Untitled Meeting")
        location = event.get("location", "")
        description = (event.get("description") or "").strip()
        html_link = event.get("htmlLink", "")
        organizer = event.get("organizer", {})
        organizer_email = organizer.get("email", "")

        # Parse start / end times
        start_raw = event["start"].get("dateTime", event["start"].get("date", ""))
        end_raw = event["end"].get("dateTime", event["end"].get("date", ""))
        all_day = "dateTime" not in event.get("start", {})
        start_dt = _parse_dt(start_raw)
        end_dt = _parse_dt(end_raw)

        # Calculate duration
        duration_str = ""
        if start_dt and end_dt and not all_day:
            diff = end_dt - start_dt
            total_min = int(diff.total_seconds() // 60)
            if total_min < 60:
                duration_str = f"{total_min} min"
            else:
                hours, mins = divmod(total_min, 60)
                duration_str = f"{hours}h {mins}m" if mins else f"{hours}h"

        # --- Build the prep brief ---
        lines: list[str] = [
            f"📋 **Meeting Prep: {summary}**\n",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n",
        ]

        # Time section
        lines.append("🕐 **When**")
        lines.append(f"   {_fmt_time(start_dt, all_day)}")
        if not all_day and end_dt:
            lines.append(f"   to {_fmt_time(end_dt)}" + (f" ({duration_str})" if duration_str else ""))
        lines.append("")

        # Location
        if location:
            lines.append("📍 **Where**")
            lines.append(f"   {location}")
            lines.append("")

        # Organizer
        if organizer_email:
            lines.append("🎯 **Organizer**")
            lines.append(f"   {organizer.get('displayName', organizer_email)} ({organizer_email})")
            lines.append("")

        # Attendees section
        raw_attendees = _extract_attendees(event)
        if raw_attendees:
            # Filter out self for the count
            others = [a for a in raw_attendees if not a.get("self")]
            lines.append(f"👥 **Attendees ({len(others)} invited)**\n")

            for att in raw_attendees:
                enriched = _enrich_attendee(att)
                display = enriched.get("contact_name", enriched.get("name", "")) or enriched["email"]
                rsvp = _rsvp_icon(enriched.get("status", "needsAction"))
                self_tag = " (you)" if enriched.get("self") else ""
                org_tag = " [organizer]" if enriched.get("organizer") else ""

                lines.append(f"   • **{display}**{self_tag}{org_tag}")
                lines.append(f"     📧 {enriched['email']}  —  {rsvp}")
                if enriched.get("organization"):
                    lines.append(f"     🏢 {enriched['organization']}")
                if enriched.get("phone"):
                    lines.append(f"     📞 {enriched['phone']}")

            lines.append("")

        # Agenda / description
        if description:
            lines.append("📝 **Agenda / Notes**\n")
            # Limit description length for readability
            desc_display = description[:1000]
            if len(description) > 1000:
                desc_display += "..."
            lines.append(f"   {desc_display}")
            lines.append("")

        # Related emails
        related = _search_related_emails(summary, raw_attendees)
        if related:
            lines.append("📬 **Related Emails**\n")
            lines.append(related)
            lines.append("")

        # Calendar link
        if html_link:
            lines.append(f"🔗 {html_link}")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Meeting prep error: {e}"
