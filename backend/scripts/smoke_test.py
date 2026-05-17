"""
End-to-end smoke test for the Kafka AI Agent backend.

Exercises every non-streaming endpoint with a freshly-created test user via
httpx.AsyncClient + ASGITransport — that lets the whole suite run inside one
event loop so Motor doesn't choke between requests (which it does under
TestClient because each request spins up its own loop).

Usage:
    cd backend && python scripts/smoke_test.py

Requirements:
    - MongoDB reachable on settings.mongodb_uri
    - .env present (JWT_SECRET set to 32+ chars)
"""
from __future__ import annotations

import asyncio
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("KAFKA_SKIP_VALIDATION", "1")

import httpx                                # noqa: E402
from httpx import ASGITransport             # noqa: E402

from app.core.database import get_sync_db   # noqa: E402
from app.main import app                    # noqa: E402


TEST_EMAIL    = "smoketest+kafka@example.com"
TEST_NAME     = "Smoke Test"
TEST_PASSWORD = "SmokeTest@123"


GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
RESET  = "\033[0m"

passed: list[str] = []
failed: list[tuple[str, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    if ok:
        passed.append(name)
        print(f"  {GREEN}PASS{RESET}  {name}")
    else:
        failed.append((name, detail))
        print(f"  {RED}FAIL{RESET}  {name}  {YELLOW}{detail}{RESET}")


def section(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))


def cleanup_user(email: str = TEST_EMAIL) -> None:
    """Remove the test user + related rows from MongoDB (sync — outside loop)."""
    db = get_sync_db()
    user = db.users.find_one({"email": email})
    if user:
        uid = user["_id"]
        sid = str(uid)
        db.conversations.delete_many({"user_id": uid})
        db.memory_exchanges.delete_many({"user_id": uid})
        db.saved_memories.delete_many({"user_id": {"$in": [uid, sid]}})
        db.usage_tracking.delete_many({"user_id": uid})
        db.password_resets.delete_many({"email": email})
        db.oauth_states.delete_many({"user_id": uid})
        db.users.delete_one({"_id": uid})
    db.pending_signups.delete_many({"email": email})


async def run_tests() -> int:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        # 1. Public endpoints
        section("1. Public endpoints")
        r = await c.get("/status")
        check("GET /status returns 200", r.status_code == 200, f"status={r.status_code}")
        if r.status_code == 200:
            check("GET /status returns JSON with model key", "model" in r.json(),
                  f"body={r.json()}")

        # 2. Signup — dev auto-verify path (since Resend rejects non-verified-domain emails)
        section("2. Auth: signup")
        r = await c.post("/auth/signup", json={
            "email": TEST_EMAIL, "name": TEST_NAME, "password": TEST_PASSWORD,
        })
        if r.status_code == 200 and r.json().get("auto_verified"):
            check("POST /auth/signup (dev auto-verify)", True)
            access_token  = r.json()["access_token"]
            refresh_token = r.json()["refresh_token"]
        elif r.status_code == 200 and "Verification code sent" in r.json().get("message", ""):
            check("POST /auth/signup (email sent)", True)
            pending = get_sync_db().pending_signups.find_one({"email": TEST_EMAIL})
            code = pending.get("verification_code") if pending else None
            check("Pending signup row created", code is not None)
            r2 = await c.post("/auth/verify", json={"email": TEST_EMAIL, "code": code or ""})
            check("POST /auth/verify with stored code", r2.status_code == 200,
                  f"status={r2.status_code} body={r2.text[:120]}")
            access_token  = r2.json()["access_token"]
            refresh_token = r2.json()["refresh_token"]
        else:
            check("POST /auth/signup unexpected response", False,
                  f"status={r.status_code} body={r.text[:200]}")
            return 1

        auth_h = {"Authorization": f"Bearer {access_token}"}

        # 3. Login + /me + /usage
        section("3. Auth: login + me + usage")
        r = await c.post("/auth/login", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        check("POST /auth/login returns 200", r.status_code == 200,
              f"status={r.status_code} body={r.text[:120]}")
        check("Login returns access_token", bool(r.json().get("access_token")))

        r = await c.get("/auth/me", headers=auth_h)
        check("GET /auth/me with token returns user",
              r.status_code == 200 and r.json()["user"]["email"] == TEST_EMAIL,
              f"status={r.status_code}")

        r = await c.get("/auth/me")
        check("GET /auth/me WITHOUT token returns 401", r.status_code == 401,
              f"status={r.status_code}")

        r = await c.get("/auth/me", headers={"Authorization": "Bearer not.a.real.jwt"})
        check("GET /auth/me with malformed token returns 401", r.status_code == 401,
              f"status={r.status_code}")

        r = await c.get("/auth/usage", headers=auth_h)
        check("GET /auth/usage returns plan info",
              r.status_code == 200 and "plan" in r.json(),
              f"status={r.status_code}")

        # 4. Token rotation + revocation
        section("4. Token refresh + revocation")
        r = await c.post("/auth/refresh", json={"refresh_token": refresh_token})
        check("POST /auth/refresh returns new tokens",
              r.status_code == 200 and r.json().get("access_token") != access_token,
              f"status={r.status_code}")
        new_refresh = r.json().get("refresh_token")
        check("Refresh rotates the refresh token", new_refresh != refresh_token)

        r = await c.post("/auth/refresh", json={"refresh_token": refresh_token})
        check("Old refresh token is rejected after rotation", r.status_code == 401,
              f"status={r.status_code}")

        r = await c.post("/auth/logout", headers=auth_h,
                         json={"refresh_token": new_refresh})
        check("POST /auth/logout returns 200", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.get("/auth/me", headers=auth_h)
        check("Access token rejected after logout", r.status_code == 401,
              f"status={r.status_code}")

        # Re-login for the rest
        r = await c.post("/auth/login", json={
            "email": TEST_EMAIL, "password": TEST_PASSWORD,
        })
        access_token = r.json()["access_token"]
        auth_h = {"Authorization": f"Bearer {access_token}"}

        # 5. Conversations CRUD
        section("5. Conversations CRUD")
        r = await c.get("/conversations", headers=auth_h)
        check("GET /conversations returns 200 list",
              r.status_code == 200 and isinstance(r.json(), list),
              f"status={r.status_code}")

        r = await c.post("/conversations", headers=auth_h,
                         json={"title": "smoke test conv"})
        check("POST /conversations creates", r.status_code == 201,
              f"status={r.status_code} body={r.text[:120]}")
        conv_id = r.json()["id"]

        r = await c.get(f"/conversations/{conv_id}", headers=auth_h)
        check("GET /conversations/{id} returns it", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.patch(f"/conversations/{conv_id}", headers=auth_h,
                          json={"title": "renamed", "pinned": True})
        check("PATCH /conversations/{id} updates", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.post(f"/conversations/{conv_id}/messages", headers=auth_h,
                         json={"messages": [{"role": "user", "content": "hello"}]})
        check("POST /conversations/{id}/messages appends", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.put(f"/conversations/{conv_id}/messages", headers=auth_h,
                        json={"messages": [{"role": "user", "content": "what's up?"}]})
        check("PUT /conversations/{id}/messages replaces", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.put(f"/conversations/{conv_id}/messages", headers=auth_h,
                        json={"messages": [{"role": "user", "content": "x"} for _ in range(600)]})
        check("PUT with > 500 messages is rejected (cap enforced)",
              r.status_code == 422,
              f"status={r.status_code}")

        r = await c.delete(f"/conversations/{conv_id}", headers=auth_h)
        check("DELETE /conversations/{id} removes", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.get("/conversations/000000000000000000000000", headers=auth_h)
        check("GET non-existent conv returns 404", r.status_code == 404,
              f"status={r.status_code}")

        r = await c.get("/conversations/not-an-objectid", headers=auth_h)
        check("GET with malformed conv id returns 400", r.status_code == 400,
              f"status={r.status_code}")

        # 6. Memory
        section("6. Memory")
        r = await c.delete("/memory", headers=auth_h)
        check("DELETE /memory returns 200", r.status_code == 200,
              f"status={r.status_code}")

        # 7. Analytics + dashboard
        section("7. Analytics + dashboard")
        r = await c.get("/analytics", headers=auth_h)
        check("GET /analytics returns 200", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.get("/dashboard", headers=auth_h)
        check("GET /dashboard returns 200", r.status_code == 200,
              f"status={r.status_code}")

        # 8. Google OAuth surface
        section("8. Google OAuth surface")
        r = await c.get("/auth/google/url", headers=auth_h)
        if r.status_code == 500 and "not configured" in r.text:
            check("Google OAuth disabled (no client_id) — flow gracefully gated",
                  True, "GOOGLE_OAUTH_CLIENT_ID not set; this is expected in dev")
        else:
            check("GET /auth/google/url returns URL",
                  r.status_code == 200 and "url" in r.json() and "accounts.google.com" in r.json()["url"],
                  f"status={r.status_code}")
            state = r.json().get("state")
            check("OAuth state row created in oauth_states",
                  get_sync_db().oauth_states.find_one({"state": state}) is not None)
            if state:
                get_sync_db().oauth_states.delete_many({"state": state})

        r = await c.get("/auth/google/status", headers=auth_h)
        check("GET /auth/google/status returns connected=false",
              r.status_code == 200 and r.json().get("connected") is False,
              f"status={r.status_code} body={r.text[:120]}")

        # 9. Forgot password
        section("9. Forgot password flow")
        r = await c.post("/auth/forgot-password", json={"email": TEST_EMAIL})
        check("POST /auth/forgot-password returns 200", r.status_code == 200,
              f"status={r.status_code}")
        body = r.json()
        dev_code = body.get("dev_code")
        if dev_code:
            check("Dev fallback returned a 6-digit code", len(dev_code) == 6)
            r = await c.post("/auth/reset-password", json={
                "email":        TEST_EMAIL,
                "code":         dev_code,
                "new_password": "NewSmoke@456",
            })
            check("POST /auth/reset-password succeeds with dev_code",
                  r.status_code == 200,
                  f"status={r.status_code} body={r.text[:120]}")
            r = await c.post("/auth/login", json={
                "email": TEST_EMAIL, "password": "NewSmoke@456",
            })
            check("Login works with new password after reset",
                  r.status_code == 200, f"status={r.status_code}")
            # update auth_h for the next sections
            access_token = r.json()["access_token"]
            auth_h = {"Authorization": f"Bearer {access_token}"}
        else:
            check("Email-mode forgot-password returns generic message",
                  "message" in body, str(body))

        # 10. Enumeration safety
        section("10. Enumeration safety")
        r = await c.post("/auth/forgot-password",
                         json={"email": "definitely-not-a-user@example.com"})
        check("forgot-password for unknown email returns generic message",
              r.status_code == 200 and "If an account exists" in r.json().get("message", ""),
              f"body={r.json()}")

        r = await c.post("/auth/login",
                         json={"email": "definitely-not-a-user@example.com",
                               "password": "anything"})
        check("login for unknown email returns 401 (not 404)",
              r.status_code == 401, f"status={r.status_code}")

        # 11. Account deletion
        section("11. Account deletion endpoint")
        r = await c.delete("/auth/account", headers=auth_h)
        check("DELETE /auth/account works", r.status_code == 200,
              f"status={r.status_code}")

        r = await c.post("/auth/login", json={
            "email": TEST_EMAIL, "password": "NewSmoke@456",
        })
        check("Login fails after account deletion", r.status_code == 401,
              f"status={r.status_code}")

    return 0


def main() -> int:
    print(f"\n{YELLOW}Kafka backend smoke test{RESET}")
    print(f"{YELLOW}{'='*40}{RESET}")
    cleanup_user()
    try:
        return asyncio.run(run_tests())
    except Exception:
        print(f"\n{RED}Unhandled exception:{RESET}")
        traceback.print_exc()
        return 2
    finally:
        cleanup_user()


if __name__ == "__main__":
    rc = main()
    print(f"\n{YELLOW}{'='*40}{RESET}")
    print(f"  {GREEN}Passed:{RESET} {len(passed)}")
    print(f"  {RED}Failed:{RESET} {len(failed)}")
    if failed:
        print(f"\n{RED}Failures:{RESET}")
        for name, detail in failed:
            print(f"  - {name}  ({detail})")
        sys.exit(1 if rc == 0 else rc)
    sys.exit(rc)
