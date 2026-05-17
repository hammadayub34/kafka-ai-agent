"""
Cached Google API service instances — Multi-User.

Cache key: "user_id:service:version"
Reads current user from thread-local context (set by chat.py before agent runs).

The cache is an LRU bounded by _MAX_CACHE_SIZE — without eviction the cache
would grow forever as new users connect (each build() retains an httplib2
connection + discovery doc, on the order of hundreds of KB).

Usage in tool files (unchanged from single-user):
    from app.core.google_services import get_service
    svc = get_service("gmail", "v1")
"""
import threading
from collections import OrderedDict

from googleapiclient.discovery import build
from app.core.constants import GOOGLE_CACHE_MAX_SIZE
from app.core.google_auth import get_google_creds_for_user, GoogleNotConnectedError
from app.core.user_context import get_current_user_sync

_lock = threading.Lock()
_cache: "OrderedDict[str, object]" = OrderedDict()  # key = "user_id:service:version"


def get_service(service_name: str, version: str):
    """
    Return a cached Google API service object for the current user.
    Creates it on first call. Auto-refreshes credentials if expired.
    Reads the user from thread-local context.

    Raises GoogleNotConnectedError if user has no Google token.
    """
    user = get_current_user_sync()
    if not user:
        raise GoogleNotConnectedError("No user context available.")

    user_id = str(user.get("_id", "anonymous"))
    key = f"{user_id}:{service_name}:{version}"

    with _lock:
        if key in _cache:
            svc = _cache[key]
            try:
                creds = svc._http.credentials  # type: ignore[union-attr]
                if creds.valid:
                    _cache.move_to_end(key)  # LRU touch
                    return svc
            except Exception:
                pass
            # Credentials expired or invalid — rebuild
            del _cache[key]

        creds = get_google_creds_for_user(user)
        svc = build(service_name, version, credentials=creds)
        _cache[key] = svc
        _cache.move_to_end(key)

        # Evict oldest entries until under the size cap.
        while len(_cache) > GOOGLE_CACHE_MAX_SIZE:
            _cache.popitem(last=False)

        return svc


def clear_user_cache(user_id: str) -> None:
    """Clear all cached services for a specific user (e.g., on disconnect)."""
    with _lock:
        keys_to_remove = [k for k in _cache if k.startswith(f"{user_id}:")]
        for k in keys_to_remove:
            del _cache[k]


def clear_cache() -> None:
    """Clear all cached services (useful for testing)."""
    with _lock:
        _cache.clear()
