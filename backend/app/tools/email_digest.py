"""
Email Digest Tool
━━━━━━━━━━━━━━━━━
Reads unread emails and produces a structured summary grouped by priority.

Uses fetch_emails() from gmail_tool to retrieve inbox messages, then parses
and categorises them into urgent vs. normal buckets for quick scanning.
"""
import re

from app.tools.gmail_tool import fetch_emails, search_emails


_URGENT_KEYWORDS = re.compile(
    r"\b(urgent|important|asap|critical|immediate|action\s+required|time[- ]sensitive)\b",
    re.IGNORECASE,
)


def _parse_email_blocks(raw_text: str) -> list[dict]:
    """
    Parse the formatted output from fetch_emails() into structured dicts.

    Each email block produced by fetch_emails() looks like:
        1. <read_dot> **Sender Name** [Category] <badges>
           <email>
           <time>
           <subject>
           <snippet>
    """
    blocks: list[dict] = []
    # Split on the numbered prefix pattern (e.g. "1. ", "2. ")
    entries = re.split(r"\n(?=\d+\.\s)", raw_text)

    for entry in entries:
        entry = entry.strip()
        if not entry or not re.match(r"^\d+\.\s", entry):
            continue

        sender = ""
        sender_email = ""
        time = ""
        subject = ""
        snippet = ""
        is_unread = False

        lines = entry.split("\n")
        for line in lines:
            stripped = line.strip()
            if re.match(r"^\d+\.\s", stripped):
                # First line: contains sender name and read/unread marker
                is_unread = "● " in stripped  # solid dot = unread  (see gmail_tool.py)
                name_match = re.search(r"\*\*(.+?)\*\*", stripped)
                if name_match:
                    sender = name_match.group(1)
            elif stripped.startswith("📧"):
                sender_email = stripped.replace("📧", "").strip()
            elif stripped.startswith("🕐"):
                time = stripped.replace("🕐", "").strip()
            elif stripped.startswith("📌"):
                subject = stripped.replace("📌", "").strip()
            elif stripped.startswith("💬"):
                snippet = stripped.replace("💬", "").strip()

        blocks.append({
            "sender": sender,
            "email": sender_email,
            "time": time,
            "subject": subject,
            "snippet": snippet,
            "is_unread": is_unread,
        })

    return blocks


def email_digest(max_results: int = 15) -> str:
    """
    Build a prioritised digest of unread inbox emails.

    Returns a formatted string with:
      - Total unread count
      - Urgent/important emails listed first
      - Remaining emails listed after
      - Each entry: sender, subject, snippet, time
    """
    try:
        # Fetch unread inbox emails
        raw = fetch_emails(max_results=max_results, query="is:unread is:inbox")

        # Handle empty inbox
        if not raw or "No emails found" in raw:
            return "✅ Inbox zero! No unread emails."

        emails = _parse_email_blocks(raw)
        if not emails:
            return "✅ Inbox zero! No unread emails."

        # Split into urgent vs. normal based on keyword matching
        urgent: list[dict] = []
        normal: list[dict] = []

        for em in emails:
            searchable = f"{em['subject']} {em['snippet']}"
            if _URGENT_KEYWORDS.search(searchable):
                urgent.append(em)
            else:
                normal.append(em)

        # Build the digest output
        total = len(emails)
        lines: list[str] = [
            f"📬 **Email Digest — {total} unread email(s)**\n"
        ]

        def _format_entry(em: dict, index: int) -> str:
            parts = [f"{index}. **{em['sender']}**"]
            if em["email"]:
                parts.append(f"   📧 {em['email']}")
            if em["subject"]:
                parts.append(f"   📌 {em['subject']}")
            if em["snippet"]:
                parts.append(f"   💬 {em['snippet']}")
            if em["time"]:
                parts.append(f"   🕐 {em['time']}")
            return "\n".join(parts)

        idx = 1

        if urgent:
            lines.append(f"🔴 **Urgent / Important ({len(urgent)})**\n")
            for em in urgent:
                lines.append(_format_entry(em, idx))
                lines.append("")
                idx += 1

        if normal:
            header = "📋 **Other Emails" + (f" ({len(normal)})" if urgent else "") + "**\n"
            lines.append(header)
            for em in normal:
                lines.append(_format_entry(em, idx))
                lines.append("")
                idx += 1

        return "\n".join(lines).strip()

    except Exception as e:
        return f"Email digest error: {e}"
