"""
Google OAuth — credential lifecycle for multi-user mode.

  · App-level client credentials come from settings (env vars).
  · Per-user OAuth tokens live in `users.google_token` in MongoDB.
  · Nothing is read from or written to disk.

The Credentials object Google's SDK uses is reconstructed from MongoDB on
every call; if it's expired we refresh in-place and write the new token
(and the new expiry) back to MongoDB so subsequent calls don't keep
refreshing on every request.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.core.config import settings

_log = logging.getLogger("kafka_agent.google_auth")

# ── OAuth scopes ────────────────────────────────────────────────────────────────
SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",        # Gmail read + send
    "https://www.googleapis.com/auth/calendar",             # Calendar read + write
    "https://www.googleapis.com/auth/drive",                # Drive files + folders
    "https://www.googleapis.com/auth/documents",            # Google Docs
    "https://www.googleapis.com/auth/spreadsheets",         # Google Sheets
    "https://www.googleapis.com/auth/contacts",             # Contacts read + write
    "https://www.googleapis.com/auth/tasks",                # Google Tasks read + write
]

# Default endpoints — explicit so we never need to read them off disk.
_DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
_DEFAULT_AUTH_URI  = "https://accounts.google.com/o/oauth2/auth"


class GoogleNotConnectedError(Exception):
    """Raised when a user hasn't connected their Google account."""
    pass


# ── App-level (client_id/client_secret) ────────────────────────────────────────

def get_oauth_client_config() -> dict:
    """
    Return the app-level OAuth client config Google's flow expects.
    Values come from env vars (GOOGLE_OAUTH_CLIENT_ID / _SECRET).

    Raises RuntimeError if the env vars aren't set.
    """
    cid = settings.google_oauth_client_id.strip()
    csec = settings.google_oauth_client_secret.strip()
    if not cid or not csec:
        raise RuntimeError(
            "Google OAuth client is not configured. Set GOOGLE_OAUTH_CLIENT_ID "
            "and GOOGLE_OAUTH_CLIENT_SECRET in your .env — values come from "
            "Google Cloud Console → OAuth 2.0 Client."
        )
    return {
        "client_id":     cid,
        "client_secret": csec,
        "auth_uri":      _DEFAULT_AUTH_URI,
        "token_uri":     _DEFAULT_TOKEN_URI,
        "redirect_uris": [settings.google_oauth_redirect_uri],
    }


# ── Token (de)serialization ────────────────────────────────────────────────────

def _serialize_creds(creds: Credentials) -> dict:
    """Convert a Credentials object to the JSON-friendly dict we store in Mongo."""
    expiry_iso = None
    if creds.expiry:
        # Google's SDK stores expiry as a naive UTC datetime — make it explicit.
        exp = creds.expiry if creds.expiry.tzinfo else creds.expiry.replace(tzinfo=timezone.utc)
        expiry_iso = exp.isoformat()
    return {
        "token":         creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri":     creds.token_uri or _DEFAULT_TOKEN_URI,
        "client_id":     creds.client_id,
        "client_secret": creds.client_secret,
        "scopes":        list(creds.scopes) if creds.scopes else SCOPES,
        "expiry":        expiry_iso,
        "updated_at":    datetime.now(timezone.utc).isoformat(),
    }


def _deserialize_creds(token_data: dict) -> Credentials:
    """Rebuild a Credentials object from the dict stored in Mongo.

    If no `expiry` is recorded (legacy tokens stored before we tracked it),
    we set expiry to the epoch so google-auth treats the credentials as
    already expired and proactively refreshes before the first API call.
    Without this, the access_token would race against expiry and we'd
    occasionally hit 401s in the middle of a tool call.
    """
    expiry: datetime | None = None
    exp_raw = token_data.get("expiry")
    if exp_raw:
        try:
            parsed = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
            # Google's SDK expects a naive UTC datetime for `expiry`.
            expiry = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        except Exception:
            expiry = None

    if expiry is None:
        # Force-expire so get_google_creds_for_user refreshes proactively.
        expiry = datetime(1970, 1, 1)

    return Credentials(
        token=token_data.get("token"),
        refresh_token=token_data.get("refresh_token"),
        token_uri=token_data.get("token_uri", _DEFAULT_TOKEN_URI),
        client_id=token_data.get("client_id"),
        client_secret=token_data.get("client_secret"),
        scopes=token_data.get("scopes", SCOPES),
        expiry=expiry,
    )


# ── Per-user credentials (from MongoDB) ────────────────────────────────────────

def get_google_creds_for_user(user: dict) -> Credentials:
    """
    Build Google OAuth credentials from the user's stored token in MongoDB.
    Auto-refreshes expired credentials and writes the refreshed token back.
    Raises GoogleNotConnectedError if the user has no token or the refresh
    token has been revoked.
    """
    token_data: dict[str, Any] | None = user.get("google_token")
    if not token_data:
        raise GoogleNotConnectedError(
            "Google account not connected. Please connect your Google account in Settings."
        )

    # Backfill client_id/client_secret from app config — if a user connected
    # before we migrated client creds into env vars, the token doc may have
    # the *old* client_id; honour the saved one. Only fill from settings when
    # the saved doc is missing them (legacy bug). This keeps existing users
    # connected through the migration.
    if not token_data.get("client_id") or not token_data.get("client_secret"):
        cfg = get_oauth_client_config()
        token_data.setdefault("client_id",     cfg["client_id"])
        token_data.setdefault("client_secret", cfg["client_secret"])

    creds = _deserialize_creds(token_data)

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as e:
                # Google rejected the refresh — token was revoked / expired /
                # bound to a different client. Wipe the bad token so the user
                # sees "not connected" instead of the same error on every call.
                _log.warning(
                    "Google refresh failed for user %s, wiping token: %s",
                    user.get("_id"), e,
                )
                _invalidate_token(user)
                raise GoogleNotConnectedError(
                    "Google session expired or was revoked. "
                    "Please reconnect your Google account in Settings."
                )
            except Exception as e:
                # Network / transient — don't wipe the token, just surface it.
                raise GoogleNotConnectedError(
                    f"Google refresh failed ({e}). Please try again, "
                    "or reconnect in Settings if this persists."
                )
            _persist_user_token(user, creds, mark_connected=True)
        else:
            _invalidate_token(user)
            raise GoogleNotConnectedError(
                "Google credentials expired and cannot be refreshed. "
                "Please reconnect your Google account in Settings."
            )

    return creds


def _invalidate_token(user: dict) -> None:
    """Wipe a user's google_token from Mongo + in-memory dict + service cache."""
    from app.core.database import get_sync_db
    uid = user["_id"]
    if isinstance(uid, str):
        uid = ObjectId(uid)
    get_sync_db().users.update_one(
        {"_id": uid},
        {"$set": {"google_token": None, "google_connected": False}},
    )
    user["google_token"] = None
    user["google_connected"] = False
    try:
        from app.core.google_services import clear_user_cache
        clear_user_cache(str(uid))
    except Exception:
        pass


def save_user_token(user: dict, creds: Credentials) -> None:
    """Public entry point for the OAuth callback to persist a freshly-issued token."""
    _persist_user_token(user, creds, mark_connected=True)


def clear_user_token(user_id: str | ObjectId) -> None:
    """Remove a user's stored Google token (called on /auth/google/disconnect)."""
    from app.core.database import get_sync_db
    uid = ObjectId(user_id) if isinstance(user_id, str) else user_id
    get_sync_db().users.update_one(
        {"_id": uid},
        {"$set": {
            "google_token":     None,
            "google_connected": False,
        }},
    )


def _persist_user_token(user: dict, creds: Credentials, mark_connected: bool) -> None:
    """Write the user's credentials back to MongoDB. Sync — safe for agent thread.

    Also invalidates this user's cached Google service objects. Without this
    invalidation, subsequent tool calls would keep returning the previously
    cached service (built from the *old* credentials) — which is the exact
    cause of `invalid_grant` errors right after a re-connect: Google revokes
    the old refresh_token when a new consent is granted, but the in-process
    cache happily keeps using it.
    """
    from app.core.database import get_sync_db

    uid = user["_id"]
    if isinstance(uid, str):
        uid = ObjectId(uid)

    update: dict[str, Any] = {"google_token": _serialize_creds(creds)}
    if mark_connected:
        update["google_connected"] = True
        update["google_connected_at"] = datetime.now(timezone.utc)

    get_sync_db().users.update_one({"_id": uid}, {"$set": update})

    # Keep the in-memory user dict in sync so subsequent calls in the same
    # request see the refreshed token without re-fetching.
    user["google_token"] = update["google_token"]
    if mark_connected:
        user["google_connected"] = True

    # Drop any cached service objects built from the previous token.
    try:
        from app.core.google_services import clear_user_cache
        clear_user_cache(str(uid))
    except Exception:
        # Cache invalidation must never block the token-save path.
        pass
