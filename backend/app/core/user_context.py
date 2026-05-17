"""
Thread-local storage for the current authenticated user.

The agent runs in a daemon thread (not the async event loop). Tools call
Google services synchronously. This module lets every tool access the
current user without changing 58 tool function signatures.

Usage:
  - chat.py sets the user at the start of the agent thread
  - google_services.py reads it to load per-user credentials
  - cleared in the finally block to prevent leaks
"""
import threading

_context = threading.local()


def set_current_user(user: dict) -> None:
    """Store user dict in the current thread's local storage."""
    _context.user = user


def get_current_user_sync() -> dict | None:
    """Read the user dict from thread-local storage (None if not set)."""
    return getattr(_context, "user", None)


def clear_current_user() -> None:
    """Remove user from thread-local storage."""
    _context.user = None


def get_current_user_timezone() -> str:
    """
    Return the current user's IANA timezone (e.g. "America/Los_Angeles").
    Falls back to the global default in settings when no user is set or
    their timezone is empty.
    """
    user = get_current_user_sync()
    if user:
        tz = (user.get("timezone") or "").strip()
        if tz:
            return tz
    from app.core.config import settings
    return settings.timezone
