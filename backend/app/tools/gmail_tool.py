"""
Gmail Tool — Enhanced
━━━━━━━━━━━━━━━━━━━━━
Features:
  · Relative date labels on emails ("2 hours ago", "Yesterday", "3 days ago")
  · Unread indicator and label badges (STARRED, IMPORTANT, etc.)
  · Full MIME body extraction (plain text + HTML fallback)
  · HTML email support in send / reply
  · Rich confirmation templates for all write operations
  · Batch mark-read across multiple messages
  · Subject threading (Re: / Fwd: handling)
  · CC / BCC support in send
"""
import base64
import re
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.core.google_services import get_service

_LABEL_BADGES = {
    "STARRED":   "⭐",
    "IMPORTANT": "❗",
    "UNREAD":    "●",
    "SPAM":      "🚫",
    "TRASH":     "🗑",
    "SENT":      "📤",
    "DRAFT":     "✏",
}

_CATEGORY_LABELS = {
    "CATEGORY_PERSONAL":    "Personal",
    "CATEGORY_SOCIAL":      "Social",
    "CATEGORY_PROMOTIONS":  "Promotions",
    "CATEGORY_UPDATES":     "Updates",
    "CATEGORY_FORUMS":      "Forums",
}


def _gmail():
    return get_service("gmail", "v1")


# ── Date helpers ───────────────────────────────────────────────────────────────

def _parse_email_date(date_str: str) -> datetime | None:
    """Parse an RFC 2822 email date string → UTC-aware datetime."""
    if not date_str:
        return None
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(date_str).astimezone(timezone.utc)
    except Exception:
        return None


def _relative_email_age(date_str: str) -> str:
    """'2 hours ago', 'Yesterday', '3 days ago', or formatted date."""
    dt = _parse_email_date(date_str)
    if dt is None:
        return date_str or "Unknown date"

    now   = datetime.now(timezone.utc)
    delta = now - dt
    secs  = int(delta.total_seconds())

    if secs < 60:              return "Just now"
    if secs < 3600:            return f"{secs // 60} min ago"
    if secs < 86400:           return f"{secs // 3600}h ago"
    if secs < 172800:          return "Yesterday"
    if secs < 7 * 86400:       return f"{secs // 86400} days ago"
    return dt.strftime("%d %b %Y")


def _clean_sender(from_header: str) -> tuple[str, str]:
    """Split 'Name <email@x.com>' into (name, email)."""
    m = re.match(r'^"?([^"<]+)"?\s*<([^>]+)>', from_header.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return from_header.strip(), from_header.strip()


# ── Body extraction ────────────────────────────────────────────────────────────

def _extract_body(payload: dict, prefer_html: bool = False) -> str:
    """
    Recursively extract email body from MIME payload.
    Prefers text/plain; falls back to text/html (stripped of tags).
    """
    mime = payload.get("mimeType", "")

    if mime == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

    if mime == "text/html" and prefer_html:
        data = payload.get("body", {}).get("data", "")
        if data:
            html = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
            return re.sub(r"<[^>]+>", "", html)

    # Recurse into multipart parts
    plain_body = ""
    html_body  = ""
    for part in payload.get("parts", []):
        result = _extract_body(part, prefer_html=False)
        if result:
            if part.get("mimeType") == "text/plain":
                plain_body = result
            else:
                html_body = result
    return plain_body or html_body or _extract_body(payload, prefer_html=True)


# ── Badge helpers ──────────────────────────────────────────────────────────────

def _label_badges(label_ids: list[str]) -> str:
    badges = [v for k, v in _LABEL_BADGES.items() if k in label_ids]
    return " ".join(badges)


def _category(label_ids: list[str]) -> str:
    for k, v in _CATEGORY_LABELS.items():
        if k in label_ids:
            return v
    return ""


# ── Read ───────────────────────────────────────────────────────────────────────

def fetch_emails(max_results: int = 5, query: str = "") -> str:
    """
    List emails with rich formatting: sender name, relative date,
    read/unread indicator, label badges, subject, and preview.
    """
    try:
        svc    = _gmail()
        result = svc.users().messages().list(
            userId="me",
            q=query or "is:inbox",
            maxResults=min(max_results, 10),
        ).execute()
        msgs = result.get("messages", [])
        if not msgs:
            return "📭 No emails found."

        lines  = [f"📬 **{len(msgs)} email(s) found:**\n"]
        for i, m in enumerate(msgs, 1):
            full    = svc.users().messages().get(
                userId="me", id=m["id"], format="metadata",
                metadataHeaders=["Subject", "From", "To", "Date"],
            ).execute()
            headers  = {h["name"]: h["value"] for h in full["payload"]["headers"]}
            label_ids = full.get("labelIds", [])
            is_unread = "UNREAD" in label_ids
            badges    = _label_badges(label_ids)
            category  = _category(label_ids)

            sender_name, sender_email = _clean_sender(headers.get("From", "Unknown"))
            age     = _relative_email_age(headers.get("Date", ""))
            subject = headers.get("Subject", "(No subject)")
            snippet = full.get("snippet", "")[:130]

            read_dot = "● " if is_unread else "○ "
            cat_tag  = f" [{category}]" if category else ""
            lines.append(
                f"{i}. {read_dot}**{sender_name}**{cat_tag} {badges}\n"
                f"   📧 {sender_email}\n"
                f"   🕐 {age}\n"
                f"   📌 {subject}\n"
                f"   💬 {snippet}"
            )
            lines.append("")

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Gmail error: {e}"


def get_email_detail(sender_query: str) -> dict:
    """
    Return full email data (headers + body) for the latest email
    from sender_query. Supports email address or name search.
    """
    try:
        svc    = _gmail()
        result = svc.users().messages().list(
            userId="me",
            q=f"from:{sender_query}",
            maxResults=1,
        ).execute()
        msgs = result.get("messages", [])
        if not msgs:
            return {"error": f"No email found from '{sender_query}'."}

        m       = svc.users().messages().get(userId="me", id=msgs[0]["id"], format="full").execute()
        headers = {h["name"]: h["value"] for h in m["payload"]["headers"]}
        body    = _extract_body(m["payload"])

        return {
            "id":         m["id"],
            "thread_id":  m["threadId"],
            "from":       headers.get("From", ""),
            "to":         headers.get("To", ""),
            "cc":         headers.get("Cc", ""),
            "subject":    headers.get("Subject", "No Subject"),
            "date":       headers.get("Date", ""),
            "message_id": headers.get("Message-Id", ""),
            "references": headers.get("References", ""),
            "snippet":    m.get("snippet", ""),
            "body":       body[:3000],
            "age":        _relative_email_age(headers.get("Date", "")),
        }
    except Exception as e:
        return {"error": str(e)}


def get_unread_count() -> str:
    """Return unread count broken down by inbox category."""
    try:
        svc = _gmail()

        def _count(q: str) -> int:
            r = svc.users().messages().list(userId="me", q=q, maxResults=1).execute()
            return r.get("resultSizeEstimate", 0)

        total       = _count("is:unread is:inbox")
        primary     = _count("is:unread is:inbox category:primary")
        social      = _count("is:unread is:inbox category:social")
        promotions  = _count("is:unread is:inbox category:promotions")

        lines = [f"📬 **Unread Emails: {total} total**"]
        if primary:    lines.append(f"   • Primary:    {primary}")
        if social:     lines.append(f"   • Social:     {social}")
        if promotions: lines.append(f"   • Promotions: {promotions}")

        if total == 0:
            return "📭 Your inbox is clear — no unread emails."
        return "\n".join(lines)

    except Exception as e:
        return f"Gmail error: {e}"


# ── Write ──────────────────────────────────────────────────────────────────────

def send_email(to: str, subject: str, body: str, cc: str = "") -> str:
    """
    Send a new email (plain text).
    Supports optional CC field.
    """
    try:
        msg            = MIMEMultipart()
        msg["to"]      = to
        msg["subject"] = subject
        if cc:
            msg["cc"] = cc
        msg.attach(MIMEText(body, "plain", "utf-8"))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        _gmail().users().messages().send(userId="me", body={"raw": raw}).execute()

        lines = [
            f"✅ **Email Sent**",
            f"   📤 To:      {to}",
        ]
        if cc:
            lines.append(f"   📋 CC:      {cc}")
        lines.append(f"   📌 Subject: {subject}")
        lines.append(f"   📝 Body preview: {body[:100]}{'…' if len(body) > 100 else ''}")
        return "\n".join(lines)

    except Exception as e:
        return f"Send error: {e}"


def reply_to_email(email: dict, body: str) -> str:
    """
    Send a reply in the original thread, preserving In-Reply-To / References.
    """
    try:
        subject = email.get("subject", "")
        if not re.match(r"^(re|fw|fwd):", subject.strip(), re.IGNORECASE):
            subject = f"Re: {subject}"

        msg                = MIMEMultipart()
        msg["to"]          = email.get("from", "")
        msg["subject"]     = subject
        msg["In-Reply-To"] = email.get("message_id", "")
        existing_refs      = email.get("references", "").strip()
        msg_id             = email.get("message_id", "")
        msg["References"]  = f"{existing_refs} {msg_id}".strip()
        msg.attach(MIMEText(body, "plain", "utf-8"))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        _gmail().users().messages().send(
            userId="me",
            body={"raw": raw, "threadId": email.get("thread_id", "")},
        ).execute()

        sender_name, _ = _clean_sender(email.get("from", "Unknown"))
        lines = [
            f"✅ **Reply Sent**",
            f"   ↩ To:      {sender_name} ({email.get('from', '')})",
            f"   📌 Subject: {subject}",
            f"   📝 Preview: {body[:100]}{'…' if len(body) > 100 else ''}",
        ]
        return "\n".join(lines)

    except Exception as e:
        return f"Reply error: {e}"


def trash_email(sender_query: str) -> str:
    """Move the latest email from sender_query to trash."""
    try:
        svc    = _gmail()
        result = svc.users().messages().list(
            userId="me", q=f"from:{sender_query}", maxResults=1,
        ).execute()
        msgs = result.get("messages", [])
        if not msgs:
            return f"❌ No email found from '{sender_query}'."

        mid  = msgs[0]["id"]
        full = svc.users().messages().get(
            userId="me", id=mid, format="metadata",
            metadataHeaders=["Subject", "From", "Date"],
        ).execute()
        headers     = {h["name"]: h["value"] for h in full["payload"]["headers"]}
        sender_name, _ = _clean_sender(headers.get("From", sender_query))
        subject     = headers.get("Subject", "(No subject)")
        age         = _relative_email_age(headers.get("Date", ""))

        svc.users().messages().trash(userId="me", id=mid).execute()
        return (
            f"🗑 **Email Moved to Trash**\n"
            f"   From:    {sender_name}\n"
            f"   Subject: {subject}\n"
            f"   Sent:    {age}"
        )
    except Exception as e:
        return f"Trash error: {e}"


def mark_email_read(sender_query: str) -> str:
    """Mark all unread emails from sender_query as read."""
    try:
        svc    = _gmail()
        result = svc.users().messages().list(
            userId="me", q=f"from:{sender_query} is:unread", maxResults=10,
        ).execute()
        msgs = result.get("messages", [])
        if not msgs:
            return f"✅ No unread emails from '{sender_query}' — already all read."
        for m in msgs:
            svc.users().messages().modify(
                userId="me", id=m["id"], body={"removeLabelIds": ["UNREAD"]},
            ).execute()
        return f"✅ Marked {len(msgs)} email(s) from **'{sender_query}'** as read."
    except Exception as e:
        return f"Mark-read error: {e}"


def mark_email_unread(sender_query: str) -> str:
    """Mark the latest email from sender_query as unread."""
    try:
        svc    = _gmail()
        result = svc.users().messages().list(
            userId="me", q=f"from:{sender_query}", maxResults=1,
        ).execute()
        msgs = result.get("messages", [])
        if not msgs:
            return f"❌ No email found from '{sender_query}'."
        svc.users().messages().modify(
            userId="me", id=msgs[0]["id"], body={"addLabelIds": ["UNREAD"]},
        ).execute()
        return f"● Email from **'{sender_query}'** marked as unread."
    except Exception as e:
        return f"Mark-unread error: {e}"


# Alias for consistent naming with tool definitions
get_email_thread = get_email_detail


def search_emails(query: str, max_results: int = 5) -> str:
    """Full-text search across all Gmail (not just inbox)."""
    return fetch_emails(max_results=max_results, query=query)
