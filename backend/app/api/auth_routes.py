"""
Authentication endpoints — signup, login, email verification, token refresh.

Signup flow:
  1. POST /signup → stores in pending_signups (no user created yet), sends code
  2. POST /verify → validates code, creates actual user in users collection
  3. Re-signup with same email just overwrites the pending entry
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.core.email_service import send_verification_email, send_password_reset_email
from app.core.auth import get_current_user
from app.core.token_blacklist import revoke_token

router = APIRouter(prefix="/auth", tags=["auth"])
limiter = Limiter(key_func=get_remote_address)


def _default_timezone() -> str:
    """Default IANA timezone for new user records (configurable via env)."""
    from app.core.config import settings
    return settings.timezone


# ── Request / Response models ───────────────────────────────────────────────

class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    name: str


class VerifyRequest(BaseModel):
    email: EmailStr
    code: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class ResendCodeRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email:        EmailStr
    code:         str
    new_password: str


def _user_response(user: dict) -> dict:
    """Serialize user for API response (strip sensitive fields)."""
    created = user.get("created_at")
    return {
        "id": str(user["_id"]),
        "email": user["email"],
        "name": user["name"],
        "plan": user.get("plan", "free"),
        "email_verified": user.get("email_verified", True),
        "google_connected": user.get("google_connected", False),
        "timezone": user.get("timezone", "Asia/Karachi"),
        "briefing_email": user.get("briefing_email", ""),
        "briefing_enabled": user.get("briefing_enabled", False),
        "briefing_time": user.get("briefing_time", "06:00"),
        "created_at": created.isoformat() if created else None,
    }


# ── Endpoints ───────────────────────────────────────────────────────────────

@router.post("/signup")
@limiter.limit("5/minute")
async def signup(request: Request, body: SignupRequest):
    db = get_db()

    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")

    # Block if a verified user already exists with this email
    existing_user = await db.users.find_one({"email": body.email})
    if existing_user:
        raise HTTPException(409, "An account with this email already exists.")

    code, sent = send_verification_email(body.email)
    now = datetime.now(timezone.utc)

    if not sent:
        # Email service unavailable — create user directly (dev mode)
        user_doc = {
            "email": body.email,
            "password_hash": hash_password(body.password),
            "name": body.name,
            "plan": "free",
            "email_verified": True,
            "google_connected": False,
            "google_token": None,
            "timezone": _default_timezone(),
            "briefing_email": "",
            "created_at": now,
            "updated_at": now,
        }
        result = await db.users.insert_one(user_doc)
        user_doc["_id"] = result.inserted_id
        return {
            "message": "Account created (email verification skipped).",
            "access_token": create_access_token(str(result.inserted_id)),
            "refresh_token": create_refresh_token(str(result.inserted_id)),
            "user": _user_response(user_doc),
            "auto_verified": True,
        }

    # Store in pending_signups — upsert so re-signup overwrites previous attempt
    await db.pending_signups.update_one(
        {"email": body.email},
        {"$set": {
            "email": body.email,
            "password_hash": hash_password(body.password),
            "name": body.name,
            "verification_code": code,
            "verification_expires": now + timedelta(minutes=10),
            "created_at": now,
        }},
        upsert=True,
    )

    return {"message": "Verification code sent to your email."}


@router.post("/verify")
@limiter.limit("10/minute")
async def verify(request: Request, body: VerifyRequest):
    db = get_db()

    # Look up in pending_signups (NOT users — user doesn't exist yet)
    pending = await db.pending_signups.find_one({"email": body.email})
    if not pending:
        raise HTTPException(404, "No pending signup found for this email. Please sign up first.")

    if pending.get("verification_code") != body.code:
        raise HTTPException(400, "Invalid verification code.")

    expires = pending.get("verification_expires")
    if expires:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > expires:
            raise HTTPException(400, "Verification code expired. Request a new one.")

    # Code is valid — create the actual user
    now = datetime.now(timezone.utc)
    user_doc = {
        "email": pending["email"],
        "password_hash": pending["password_hash"],
        "name": pending["name"],
        "plan": "free",
        "email_verified": True,
        "google_connected": False,
        "google_token": None,
        "timezone": _default_timezone(),
        "briefing_email": "",
        "created_at": pending.get("created_at", now),
        "updated_at": now,
    }

    # Double-check no verified user was created in the meantime
    existing = await db.users.find_one({"email": body.email})
    if existing:
        await db.pending_signups.delete_one({"_id": pending["_id"]})
        raise HTTPException(409, "An account with this email already exists.")

    result = await db.users.insert_one(user_doc)
    user_doc["_id"] = result.inserted_id

    # Clean up pending entry
    await db.pending_signups.delete_one({"_id": pending["_id"]})

    user_id = str(result.inserted_id)
    return {
        "access_token": create_access_token(user_id),
        "refresh_token": create_refresh_token(user_id),
        "user": _user_response(user_doc),
    }


@router.post("/login")
@limiter.limit("10/minute")
async def login(request: Request, body: LoginRequest):
    db = get_db()

    user = await db.users.find_one({"email": body.email})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid email or password.")

    user_id = str(user["_id"])
    return {
        "access_token": create_access_token(user_id),
        "refresh_token": create_refresh_token(user_id),
        "user": _user_response(user),
    }


@router.post("/refresh")
@limiter.limit("20/minute")
async def refresh(request: Request, body: RefreshRequest):
    from app.core.token_blacklist import is_revoked

    payload = decode_token(body.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(401, "Invalid or expired refresh token.")
    if await is_revoked(payload):
        raise HTTPException(401, "Refresh token has been revoked.")

    db = get_db()
    user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
    if not user:
        raise HTTPException(401, "User not found.")

    # Rotate: revoke the used refresh token, issue a fresh pair.
    await revoke_token(payload)

    return {
        "access_token":  create_access_token(payload["sub"]),
        "refresh_token": create_refresh_token(payload["sub"]),
        "user":          _user_response(user),
    }


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


@router.post("/logout")
async def logout(
    body: LogoutRequest,
    authorization: str = Header(default=""),
):
    """Revoke the current access token and, if supplied, the matching refresh token."""
    if authorization.startswith("Bearer "):
        access_payload = decode_token(authorization[7:])
        if access_payload:
            await revoke_token(access_payload)
    if body.refresh_token:
        refresh_payload = decode_token(body.refresh_token)
        if refresh_payload and refresh_payload.get("type") == "refresh":
            await revoke_token(refresh_payload)
    return {"message": "Logged out."}


@router.get("/me")
async def me(user: dict = Depends(get_current_user)):
    return {"user": _user_response(user)}


@router.post("/resend-code")
@limiter.limit("3/minute")
async def resend_code(request: Request, body: ResendCodeRequest):
    db = get_db()

    # Look in pending_signups, not users
    pending = await db.pending_signups.find_one({"email": body.email})
    if not pending:
        raise HTTPException(404, "No pending signup found. Please sign up first.")

    code, sent = send_verification_email(body.email)
    if not sent:
        raise HTTPException(502, "Failed to send verification email. Try again.")

    await db.pending_signups.update_one(
        {"_id": pending["_id"]},
        {"$set": {
            "verification_code": code,
            "verification_expires": datetime.now(timezone.utc) + timedelta(minutes=10),
        }},
    )
    return {"message": "New verification code sent."}


# ── Password reset flow ─────────────────────────────────────────────────────
# Step 1: POST /forgot-password — user gives email, we email a 6-digit code.
# Step 2: POST /reset-password  — user gives email + code + new password.
#
# Security notes:
#   - /forgot-password always returns the same response whether or not the
#     email is registered, to avoid leaking which addresses have accounts.
#   - Codes are 6-digit, single-use, TTL-expire after 15 min via Mongo index.
#   - On success we bump `tokens_invalid_before` to force re-login on every
#     existing session (the old password may already be compromised).

@router.post("/forgot-password")
@limiter.limit("3/minute")
async def forgot_password(request: Request, body: ForgotPasswordRequest):
    """Send a password-reset code to the email if an account exists.

    Always returns the same message — do not let the caller distinguish
    "no such email" from "code sent", or this endpoint becomes a user
    enumeration oracle.

    Dev fallback: if the email channel is unreachable (no Resend key, or
    Resend returned an error), the reset row is still created and the code
    is returned in `dev_code` on the response. This mirrors the signup
    `auto_verified` escape hatch — it intentionally breaks enumeration-safety
    so the flow remains testable when email is offline. Disable it for
    production by leaving RESEND_API_KEY set and the channel healthy.
    """
    generic_response = {
        "message": "If an account exists for that email, a reset code has been sent.",
    }

    db = get_db()
    user = await db.users.find_one({"email": body.email})
    if not user:
        return generic_response

    code: str | None = None
    email_ok = False
    try:
        code, email_ok = send_password_reset_email(body.email)
    except RuntimeError:
        # No Resend key configured — fall through to dev mode below.
        from app.core.email_service import _generate_code
        code = _generate_code()
    except Exception as e:
        # Any other unexpected error: log and fall through to dev mode.
        print(f"[FORGOT-PW] send_password_reset_email crashed: {e}")
        from app.core.email_service import _generate_code
        code = _generate_code()

    if code is None:
        from app.core.email_service import _generate_code
        code = _generate_code()

    now = datetime.now(timezone.utc)
    await db.password_resets.update_one(
        {"email": body.email},
        {"$set": {
            "email":       body.email,
            "user_id":     user["_id"],
            "code_hash":   hash_password(code),
            "expires_at":  now + timedelta(minutes=15),
            "created_at":  now,
            "attempts":    0,
        }},
        upsert=True,
    )

    if email_ok:
        return generic_response

    # Dev fallback — surface the code so the user can still complete the flow.
    return {
        "message":  "Email service is offline — using the dev fallback. Use the code below to reset your password.",
        "dev_code": code,
    }


_MAX_RESET_ATTEMPTS = 5


@router.post("/reset-password")
@limiter.limit("10/minute")
async def reset_password(request: Request, body: ResetPasswordRequest):
    """Consume a reset code and set a new password.

    Increments an attempt counter on every mismatch; once it crosses
    _MAX_RESET_ATTEMPTS, the pending reset is deleted so the user has to
    request a fresh code (defends against brute-forcing the 6-digit code).
    """
    if len(body.new_password) < 8:
        raise HTTPException(400, "New password must be at least 8 characters.")

    db = get_db()
    pending = await db.password_resets.find_one({"email": body.email})
    # Same generic error for all "code didn't match" cases so attackers can't
    # tell which step failed.
    invalid_msg = "Invalid or expired reset code."

    if not pending:
        raise HTTPException(400, invalid_msg)

    expires = pending.get("expires_at")
    if expires:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > expires:
            await db.password_resets.delete_one({"_id": pending["_id"]})
            raise HTTPException(400, invalid_msg)

    if pending.get("attempts", 0) >= _MAX_RESET_ATTEMPTS:
        await db.password_resets.delete_one({"_id": pending["_id"]})
        raise HTTPException(400, "Too many failed attempts. Request a new reset code.")

    if not verify_password(body.code, pending.get("code_hash", "")):
        await db.password_resets.update_one(
            {"_id": pending["_id"]},
            {"$inc": {"attempts": 1}},
        )
        raise HTTPException(400, invalid_msg)

    user = await db.users.find_one({"_id": pending["user_id"]})
    if not user:
        await db.password_resets.delete_one({"_id": pending["_id"]})
        raise HTTPException(400, invalid_msg)

    now = datetime.now(timezone.utc)
    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {
            "password_hash":         hash_password(body.new_password),
            "updated_at":            now,
            # Kick every existing session out — the old password may have
            # been the reason for the reset.
            "tokens_invalid_before": int(now.timestamp()),
        }},
    )
    await db.password_resets.delete_one({"_id": pending["_id"]})

    # Issue fresh tokens so the caller can land logged-in immediately after
    # the reset (UX nicety — and the iat/jti pair are well after the
    # invalidation cutoff so they're valid).
    user_id = str(user["_id"])
    return {
        "message":       "Password reset. You're signed in on this device.",
        "access_token":  create_access_token(user_id),
        "refresh_token": create_refresh_token(user_id),
        "user":          _user_response(user),
    }


@router.get("/usage")
async def usage_stats(user: dict = Depends(get_current_user)):
    """Get current plan usage stats."""
    from app.core.usage import get_usage_stats
    stats = await get_usage_stats(user)
    return stats


class PlanUpdateRequest(BaseModel):
    plan: str


@router.patch("/plan")
async def update_plan(body: PlanUpdateRequest, user: dict = Depends(get_current_user)):
    """Switch between free and pro plans (dummy — no payment)."""
    if body.plan not in ("free", "pro"):
        raise HTTPException(400, "Plan must be 'free' or 'pro'.")

    db = get_db()
    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"plan": body.plan, "updated_at": datetime.now(timezone.utc)}},
    )
    return {"plan": body.plan}


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    timezone: str | None = None
    briefing_email: str | None = None
    briefing_enabled: bool | None = None
    briefing_time: str | None = None


@router.patch("/profile")
async def update_profile(body: ProfileUpdateRequest, user: dict = Depends(get_current_user)):
    """Update user profile fields."""
    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "Name cannot be empty.")
        if len(name) > 100:
            raise HTTPException(400, "Name too long (max 100 characters).")
        updates["name"] = name
    if body.timezone is not None:
        tz = body.timezone.strip()
        if not tz:
            raise HTTPException(400, "Timezone cannot be empty.")
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(tz)
        except (KeyError, Exception):
            raise HTTPException(400, f"Invalid timezone: '{tz}'.")
        updates["timezone"] = tz
    if body.briefing_email is not None:
        updates["briefing_email"] = body.briefing_email.strip()
    if body.briefing_enabled is not None:
        if body.briefing_enabled and user.get("plan", "free") != "pro":
            raise HTTPException(400, "Daily briefing requires the Pro plan.")
        updates["briefing_enabled"] = body.briefing_enabled
    if body.briefing_time is not None:
        bt = body.briefing_time.strip()
        # Validate HH:MM format
        import re
        if not re.match(r"^\d{2}:\d{2}$", bt):
            raise HTTPException(400, "Briefing time must be HH:MM format.")
        h, m = int(bt[:2]), int(bt[3:])
        if h > 23 or m > 59:
            raise HTTPException(400, "Invalid time.")
        updates["briefing_time"] = bt

    if len(updates) == 1:  # only updated_at
        raise HTTPException(400, "No fields to update.")

    db = get_db()
    await db.users.update_one({"_id": user["_id"]}, {"$set": updates})

    # Handle briefing schedule changes
    briefing_changed = body.briefing_enabled is not None or body.briefing_time is not None or body.briefing_email is not None
    if briefing_changed:
        updated_user = await db.users.find_one({"_id": user["_id"]})
        _sync_briefing_schedule(updated_user)

    updated = await db.users.find_one({"_id": user["_id"]})
    return {"user": _user_response(updated)}


def _sync_briefing_schedule(user: dict) -> None:
    """Create, update, or remove the daily briefing scheduled job for a user."""
    from app.core.database import get_sync_db
    sdb = get_sync_db()
    user_id = str(user["_id"])
    col = sdb.scheduled_jobs

    # Remove existing briefing job for this user
    col.delete_many({"user_id": user_id, "action_type": "morning_briefing_email"})

    # Also remove from APScheduler
    try:
        from app.services.scheduler import _scheduler
        for job in _scheduler.get_jobs():
            if job.id.startswith("briefing_") and job.args and len(job.args) >= 3 and job.args[2] == user_id:
                _scheduler.remove_job(job.id)
    except Exception:
        pass

    enabled = user.get("briefing_enabled", False)
    email = user.get("briefing_email", "")
    if not enabled or not email or user.get("plan", "free") != "pro":
        return

    # Create new scheduled job
    bt = user.get("briefing_time", "06:00")
    h, m = bt.split(":")
    cron = f"{int(m)} {int(h)} * * *"
    job_id = f"briefing_{user_id}"

    col.insert_one({
        "_id": job_id,
        "user_id": user_id,
        "description": f"Daily morning briefing to {email}",
        "cron": cron,
        "action_type": "morning_briefing_email",
        "action_args": {"to_email": email, "news_topic": ""},
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })

    # Register with APScheduler
    try:
        from app.services.scheduler import _scheduler, _execute_scheduled_action
        from apscheduler.triggers.cron import CronTrigger
        _scheduler.add_job(
            _execute_scheduled_action,
            trigger=CronTrigger.from_crontab(cron),
            id=job_id,
            args=["morning_briefing_email", {"to_email": email, "news_topic": ""}, user_id],
            replace_existing=True,
        )
    except Exception:
        pass


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


@router.patch("/password")
async def change_password(body: PasswordChangeRequest, user: dict = Depends(get_current_user)):
    """Change user password. Requires current password for verification."""
    if not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(400, "Current password is incorrect.")
    if len(body.new_password) < 8:
        raise HTTPException(400, "New password must be at least 8 characters.")

    now = datetime.now(timezone.utc)
    db = get_db()
    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {
            "password_hash":          hash_password(body.new_password),
            "updated_at":             now,
            # Invalidate all tokens issued before now — forces other sessions
            # (other browsers, mobile, etc.) to log in again with the new pwd.
            "tokens_invalid_before":  int(now.timestamp()),
        }},
    )
    # Note: this endpoint requires a valid token, so the caller's current
    # session is also invalidated. The frontend should log them in again with
    # the new credentials.
    return {"message": "Password updated successfully. Please log in again on your other devices."}


@router.delete("/account")
async def delete_account(user: dict = Depends(get_current_user)):
    """Permanently delete user account and all associated data."""
    db = get_db()
    uid = user["_id"]

    # Delete all user data (conversations/memory_exchanges/usage store ObjectId,
    # routines/scheduled_jobs store str — match each collection's actual type)
    str_uid = str(uid)
    await db.conversations.delete_many({"user_id": uid})
    await db.memory_exchanges.delete_many({"user_id": uid})
    await db.saved_memories.delete_many({"user_id": {"$in": [uid, str_uid]}})
    await db.routines.delete_many({"user_id": str_uid})
    await db.scheduled_jobs.delete_many({"user_id": str_uid})
    await db.usage_tracking.delete_many({"user_id": uid})
    await db.users.delete_one({"_id": uid})

    return {"message": "Account deleted."}
