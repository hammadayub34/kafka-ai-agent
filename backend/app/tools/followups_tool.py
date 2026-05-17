"""
Smart Follow-ups Tool
━━━━━━━━━━━━━━━━━━━━━
Scans recent sent emails for commitment language (e.g., "I'll send that by Friday",
"I will follow up", "Let me get back to you") and suggests tasks or reminders.

Also scans recent received emails for action requests directed at the user.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.google_services import get_service

TZ_NAME = settings.timezone
TZ = ZoneInfo(TZ_NAME)


# ── Commitment patterns ──────────────────────────────────────────────────────

_COMMITMENT_PATTERNS = [
    # "I'll / I will" promises
    (re.compile(r"\bi['\u2019]ll\s+(.{10,80})", re.I), "You said you'll {0}"),
    (re.compile(r"\bi\s+will\s+(.{10,80})", re.I), "You said you will {0}"),
    # "Let me" commitments
    (re.compile(r"\blet\s+me\s+(.{10,80})", re.I), "You offered to {0}"),
    # "I can / I should"
    (re.compile(r"\bi\s+(?:can|should|need\s+to)\s+(.{10,80})", re.I), "You noted you need to {0}"),
    # "by [day/date]" deadlines
    (re.compile(
        r"\bby\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
        r"tomorrow|end\s+of\s+(?:day|week|month)|next\s+\w+|\d{1,2}[/-]\d{1,2})",
        re.I,
    ), "Deadline: by {0}"),
    # "Will do" / "Will get back"
    (re.compile(r"\bwill\s+(?:do|get\s+back|send|share|follow\s+up|check|update|review)\b(.{0,60})", re.I),
     "You committed to {0}"),
]

# Patterns in received emails that suggest someone is asking the user to do something
_REQUEST_PATTERNS = [
    (re.compile(r"\b(?:can|could|would)\s+you\s+(.{10,80})", re.I), "Requested: {0}"),
    (re.compile(r"\bplease\s+(.{10,80})", re.I), "Asked to: {0}"),
    (re.compile(r"\b(?:waiting|expecting)\s+(?:for\s+)?(?:your|you)\s+(.{10,60})", re.I), "Awaiting your: {0}"),
    (re.compile(r"\baction\s+required\b", re.I), "Action required in this email"),
]


def _get_email_body(msg: dict) -> str:
    """Extract text body from Gmail message."""
    payload = msg.get("payload", {})
    parts = payload.get("parts", [])
    body = ""

    # Simple message
    if not parts and payload.get("body", {}).get("data"):
        import base64
        body = base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="replace")
    else:
        for part in parts:
            if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
                import base64
                body = base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="replace")
                break

    # Clean up: strip HTML-ish leftovers and long whitespace
    body = re.sub(r"<[^>]+>", "", body)
    body = re.sub(r"\s{3,}", "\n", body)
    return body[:3000]  # cap


def _extract_commitments(body: str, patterns: list) -> list[str]:
    """Run patterns against text and return matches."""
    found = []
    for pattern, template in patterns:
        for m in pattern.finditer(body):
            # Clean the captured group
            captured = m.group(1).strip() if m.lastindex else m.group(0).strip()
            captured = captured.rstrip(".,;:!?")
            if len(captured) > 5:
                text = template.format(captured)
                if text not in found:
                    found.append(text)
    return found


def scan_followups(max_emails: int = 10) -> str:
    """
    Scan recent sent AND received emails for follow-up commitments.
    Returns a formatted summary of detected follow-ups and suggested tasks.
    """
    max_emails = min(max(1, max_emails), 20)

    try:
        svc = get_service("gmail", "v1")
    except Exception as e:
        return f"Follow-up scan error: {e}"

    sections: list[str] = []
    all_followups: list[dict] = []

    # ── Scan SENT emails for your commitments ──
    try:
        result = svc.users().messages().list(
            userId="me", q="in:sent", maxResults=max_emails,
        ).execute()
        sent_msgs = result.get("messages", [])

        for msg_ref in sent_msgs:
            msg = svc.users().messages().get(
                userId="me", id=msg_ref["id"], format="full",
            ).execute()
            headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
            body = _get_email_body(msg)
            commitments = _extract_commitments(body, _COMMITMENT_PATTERNS)

            if commitments:
                to = headers.get("To", "unknown")
                subject = headers.get("Subject", "(No subject)")
                all_followups.append({
                    "direction": "sent",
                    "contact": to.split("<")[0].strip().strip('"'),
                    "subject": subject,
                    "items": commitments,
                })
    except Exception as e:
        sections.append(f"⚠ Error scanning sent emails: {e}")

    # ── Scan RECEIVED emails for requests to you ──
    try:
        result = svc.users().messages().list(
            userId="me", q="is:inbox is:unread", maxResults=max_emails,
        ).execute()
        recv_msgs = result.get("messages", [])

        for msg_ref in recv_msgs:
            msg = svc.users().messages().get(
                userId="me", id=msg_ref["id"], format="full",
            ).execute()
            headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
            body = _get_email_body(msg)
            requests = _extract_commitments(body, _REQUEST_PATTERNS)

            if requests:
                sender = headers.get("From", "unknown")
                subject = headers.get("Subject", "(No subject)")
                # Clean sender
                name_match = re.match(r'^"?([^"<]+)"?\s*<', sender)
                sender_name = name_match.group(1).strip() if name_match else sender
                all_followups.append({
                    "direction": "received",
                    "contact": sender_name,
                    "subject": subject,
                    "items": requests,
                })
    except Exception as e:
        sections.append(f"⚠ Error scanning inbox: {e}")

    # ── Format output ──
    if not all_followups and not sections:
        return "✅ No follow-ups detected. You're all caught up!"

    header = f"🔔 **Smart Follow-ups** — {len(all_followups)} threads with action items\n"
    sections.insert(0, header)

    sent_items = [f for f in all_followups if f["direction"] == "sent"]
    recv_items = [f for f in all_followups if f["direction"] == "received"]

    if sent_items:
        sections.append("### 📤 Your Commitments (from sent emails)\n")
        for i, f in enumerate(sent_items, 1):
            sections.append(f"**{i}. To: {f['contact']}** — {f['subject']}")
            for item in f["items"][:3]:  # cap per email
                sections.append(f"   → {item}")
            sections.append("")

    if recv_items:
        sections.append("### 📥 Requests to You (from inbox)\n")
        for i, f in enumerate(recv_items, 1):
            sections.append(f"**{i}. From: {f['contact']}** — {f['subject']}")
            for item in f["items"][:3]:
                sections.append(f"   → {item}")
            sections.append("")

    # Suggest task creation
    total = sum(len(f["items"]) for f in all_followups)
    sections.append(
        f"---\n💡 **{total} action items detected.** "
        "Say *\"create tasks for these follow-ups\"* to add them to Google Tasks."
    )

    return "\n".join(sections)
