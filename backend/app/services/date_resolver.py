"""
Date pre-processing — resolve relative date/time words to absolute strings.

Replace "tomorrow", "next Monday", etc. with concrete dates BEFORE the
message reaches the LLM, so small models never need to do date arithmetic.

"Now" is computed in the *current user's* timezone (from thread-local
context), not server-local time — otherwise "tomorrow" can land on the
wrong calendar day for users in distant timezones.
"""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.user_context import get_current_user_timezone

_WEEKDAY_IDX = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


def _resolve_dates(text: str) -> str:
    """
    Replace relative temporal words with absolute date strings that include
    both human-readable AND ISO format so the LLM can copy the ISO date
    directly into tool arguments.

    e.g. "tomorrow at 9am" -> "Wednesday 09 April 2026 (ISO: 2026-04-09) at 9am"
    """
    try:
        tz = ZoneInfo(get_current_user_timezone())
    except Exception:
        tz = None
    now = datetime.now(tz) if tz else datetime.now()

    def abs_date(d: datetime) -> str:
        return d.strftime("%A %d %B %Y") + " (ISO: " + d.strftime("%Y-%m-%d") + ")"

    replacements: list[tuple[str, str]] = [
        (r"\bday after tomorrow\b", abs_date(now + timedelta(days=2))),
        (r"\btomorrow\b",           abs_date(now + timedelta(days=1))),
        (r"\btoday\b",              abs_date(now)),
        (r"\btonight\b",            abs_date(now) + " evening"),
        (r"\bthis evening\b",       abs_date(now) + " evening"),
        (r"\bthis morning\b",       abs_date(now) + " morning"),
        (r"\bthis afternoon\b",     abs_date(now) + " afternoon"),
        (r"\bnext week\b",          abs_date(now + timedelta(days=7))),
        (r"\bthis weekend\b",       abs_date(now + timedelta(days=(5 - now.weekday()) % 7 or 7))),
    ]

    # "next Monday", "this Friday", etc.
    for day_name, day_idx in _WEEKDAY_IDX.items():
        days_ahead = (day_idx - now.weekday()) % 7 or 7
        next_day   = now + timedelta(days=days_ahead)
        replacements.append((rf"\bnext {day_name}\b", abs_date(next_day)))
        replacements.append((rf"\bthis {day_name}\b", abs_date(next_day)))

    result = text
    for pattern, replacement in replacements:
        result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
    return result
