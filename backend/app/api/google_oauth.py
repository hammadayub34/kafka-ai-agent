"""
Per-user Google OAuth endpoints — Mongo-only token storage.

Flow:
  1. Frontend calls GET /auth/google/url → gets a random, single-use state
     stored in `oauth_states` (TTL 10 min) bound to the authenticated user.
  2. User opens the URL, grants access → Google redirects to /callback?code&state.
  3. /callback looks up the state in Mongo, gets the user_id, deletes the
     state row (single-use), exchanges the code, and persists the token.
  4. Frontend polls GET /auth/google/status until connected=true.

Why a random state instead of `state=user_id`:
  · user_id is predictable. An attacker who knows a victim's id could complete
    OAuth in their own browser and end up linking *their* Google account to
    the victim's app account (or vice versa).
  · A 32-byte URL-safe token isn't guessable, single-use, and TTL-expires —
    standard CSRF defence for OAuth.
"""
import logging
import secrets
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse

from google_auth_oauthlib.flow import Flow

from app.core.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.google_auth import (
    SCOPES,
    clear_user_token,
    get_oauth_client_config,
    save_user_token,
)

router = APIRouter(prefix="/auth/google", tags=["google-oauth"])
log = logging.getLogger("kafka_agent.google_oauth")


def _build_flow(state: str | None = None) -> Flow:
    """Construct a Google OAuth `Flow` from env-backed client credentials."""
    try:
        client_config = get_oauth_client_config()
    except RuntimeError as e:
        raise HTTPException(500, str(e))

    flow = Flow.from_client_config(
        {"web": client_config},
        scopes=SCOPES,
        state=state,
    )
    flow.redirect_uri = settings.google_oauth_redirect_uri
    return flow


def _popup_html(title: str, body: str, *, ok: bool, status: int = 200) -> HTMLResponse:
    """Render the small HTML page the OAuth callback returns to the popup window."""
    colour    = "#d4a574" if ok else "#ff6b6b"
    notify    = "'google-connected'" if ok else "'google-connect-failed'"
    auto_close = "setTimeout(() => window.close(), 2000);" if ok else "setTimeout(() => window.close(), 5000);"
    return HTMLResponse(f"""
    <html><body style="background:#1a1a1a;color:{colour};font-family:monospace;padding:40px;text-align:center">
        <h2>{title}</h2>
        <p style="color:#a0a0a0">{body}</p>
        <script>
            if (window.opener) {{
                window.opener.postMessage({{ type: {notify} }}, '*');
            }}
            {auto_close}
        </script>
    </body></html>
    """, status_code=status)


@router.get("/url")
async def google_auth_url(user: dict = Depends(get_current_user)):
    """
    Mint a fresh, single-use OAuth state token, store it in Mongo bound to
    this user, and return the authorization URL. The state is what protects
    against CSRF and victim/attacker account confusion.
    """
    state = secrets.token_urlsafe(32)
    await get_db().oauth_states.insert_one({
        "state":      state,
        "user_id":    user["_id"],
        "created_at": datetime.now(timezone.utc),
    })

    flow = _build_flow()
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",       # ensures a refresh_token is returned on every consent
        state=state,
    )
    return {"url": auth_url, "state": state}


@router.get("/callback")
async def google_auth_callback(code: str, state: str):
    """
    Google redirects here after the user grants access. We:
      1. Look up the state in `oauth_states` to identify which user this is for.
      2. Delete the state row so it can't be replayed.
      3. Exchange the code for an access + refresh token.
      4. Persist the token in users.google_token.
      5. Render an HTML page that closes the popup and notifies the opener.
    """
    if not state or len(state) < 16:
        return _popup_html("Invalid request", "State parameter was missing or malformed.", ok=False, status=400)

    db = get_db()
    # Single-use: find_one_and_delete prevents replay even if Google sends the
    # same code+state twice (or someone intercepts and tries to reuse it).
    state_doc = await db.oauth_states.find_one_and_delete({"state": state})
    if not state_doc:
        return _popup_html(
            "Authorization expired",
            "This authorization link expired or was already used. Please start the connect flow again.",
            ok=False, status=400,
        )

    user_id_raw = state_doc.get("user_id")
    if not user_id_raw:
        return _popup_html("Invalid request", "State did not resolve to a user.", ok=False, status=400)
    user_id = str(user_id_raw)

    flow = _build_flow(state=state)

    try:
        flow.fetch_token(code=code)
    except Exception as e:
        log.error("Google token exchange failed for user %s: %s", user_id, e)
        return _popup_html("Authorization failed", str(e)[:200], ok=False, status=400)

    creds = flow.credentials
    if not creds.refresh_token:
        # Google only returns refresh_token if prompt=consent was honoured.
        # Without one, the connection is effectively unusable after 1h.
        log.warning("Google issued no refresh_token for user %s", user_id)
        return _popup_html(
            "Reconnect needed",
            "Google didn't return a refresh token. Please revoke access at "
            "myaccount.google.com/permissions and try again.",
            ok=False, status=400,
        )

    # Look up the user so save_user_token has the in-memory dict to update.
    user_doc = await db.users.find_one({"_id": user_id_raw if isinstance(user_id_raw, ObjectId) else ObjectId(user_id_raw)})
    if not user_doc:
        return _popup_html("User not found", "Could not find your account.", ok=False, status=404)

    save_user_token(user_doc, creds)
    log.info("Google account connected for user %s", user_id)

    return _popup_html(
        "Google Account Connected!",
        "You can close this window now.",
        ok=True,
    )


@router.get("/status")
async def google_auth_status(user: dict = Depends(get_current_user)):
    """Check if the user has connected their Google account."""
    token = user.get("google_token") or {}
    return {
        "connected":    bool(user.get("google_connected") and token.get("refresh_token")),
        "scopes":       token.get("scopes", []),
        "connected_at": (
            user["google_connected_at"].isoformat()
            if user.get("google_connected_at") and hasattr(user["google_connected_at"], "isoformat")
            else user.get("google_connected_at")
        ),
    }


@router.delete("/disconnect")
async def google_disconnect(user: dict = Depends(get_current_user)):
    """Forget the user's Google token (frontend should also call Google's revoke URL)."""
    clear_user_token(user["_id"])
    # Clear cached services for this user
    from app.core.google_services import clear_user_cache
    clear_user_cache(str(user["_id"]))
    return {"ok": True}
