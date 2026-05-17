# Kafka AI Agent

A multi-user SaaS AI assistant with real tool access to Gmail, Google
Calendar, Drive, Docs, Sheets, Contacts, Tasks, web search, YouTube, URL
fetching, sandboxed Python execution, and a dual-layer memory system.

Built on a **FastAPI** backend, **Next.js 15 / React 18** frontend, **MongoDB**
for all user state, **ChromaDB** for semantic memory, and a self-hosted
**Ollama** LLM (`qwen3.5:27b`). JWT auth with refresh-token rotation,
per-user Google OAuth (web flow, tokens stored in Mongo), free/pro plan
limits, scheduled actions, daily briefing, and an analytics dashboard.

---

## Table of contents

- [Quick start](#quick-start)
- [Architecture overview](#architecture-overview)
- [Project layout](#project-layout)
- [Configuration](#configuration)
- [Local development](#local-development)
- [Docker deployment](#docker-deployment)
- [Tools available to the agent](#tools-available-to-the-agent)
- [Authentication model](#authentication-model)
- [Security model](#security-model)
- [Database schema](#database-schema)
- [API surface](#api-surface)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)

---

## Quick start

You need: Docker + Docker Compose, an OAuth 2.0 client from Google Cloud
Console, and an Ollama instance reachable on the network.

```bash
git clone <repo>
cd ai-agent

# 1. Backend env
cp backend/.env.example backend/.env
# Edit backend/.env — at minimum set:
#   JWT_SECRET                       (python -c "import secrets; print(secrets.token_urlsafe(48))")
#   GOOGLE_OAUTH_CLIENT_ID           (Google Cloud Console)
#   GOOGLE_OAUTH_CLIENT_SECRET       (Google Cloud Console)
#   OLLAMA_URL                       (e.g. http://host.docker.internal:11434/api/chat)
#   RESEND_API_KEY                   (optional; falls back to dev-mode codes)

# 2. Frontend env (only needed for `npm run dev` outside Docker)
cp frontend/.env.example frontend/.env.local

# 3. Boot the stack
docker compose up --build

# 4. Open
# http://localhost:3000      Frontend
# http://localhost:8000/docs Swagger
```

Sign up at `/signup`, verify (or use the dev-mode code shown in the API
response), then connect Google from **Settings → Google**.

---

## Architecture overview

```
                ┌─────────────────────────┐
   Browser ───► │  Next.js 15 (frontend)  │ ──► /api/* rewrites ─┐
                └─────────────────────────┘                       │
                                                                  ▼
            ┌──────────────────────────────────────────────────────────┐
            │  FastAPI :8000                                          │
            │  ├─ /auth/*          JWT + Google OAuth                 │
            │  ├─ /chat/stream     SSE → agent thread → tools         │
            │  ├─ /conversations   CRUD                               │
            │  ├─ /memory          per-user wipe                      │
            │  └─ /analytics       structured-log parser              │
            └──────────────────────────────────────────────────────────┘
                │                  │                  │
                ▼                  ▼                  ▼
          ┌──────────┐     ┌─────────────┐     ┌─────────────────┐
          │ MongoDB  │     │  ChromaDB   │     │  Ollama (LLM)   │
          │ users    │     │ per-user    │     │  qwen3.5:27b    │
          │ convs    │     │ embeddings  │     │  remote endpt   │
          │ tokens   │     └─────────────┘     └─────────────────┘
          │ scheds   │
          └──────────┘
```

**Agent pipeline** (`backend/app/services/agent.py`):

1. **Hint routing** — keyword match → preferred tool + directive
2. **Continuation detection** — recognises user answering a clarification
3. **Date pre-processing** — relative dates (`tomorrow`, `next Monday`)
   replaced with absolute ISO dates **in the user's timezone**
4. **Pre-flight clarification** — deterministic missing-info check (no LLM)
5. **Multi-step detection** — compound requests get a plan directive
6. **ReAct loop** with 7 escalation layers (hallucination guard, text-call
   parser, refusal retry, direct arg-extract fallback, write-arg validation,
   smart retry, loop guard)
7. **Persist** — exchange written to ChromaDB + MongoDB

The robustness layers compensate for the small open-source model's poor
instruction following. Switching to a frontier model deletes most of this.

---

## Project layout

```
ai-agent/
├── backend/
│   ├── app/
│   │   ├── main.py                 FastAPI factory, CORS, rate limit, routes
│   │   ├── core/
│   │   │   ├── config.py           Pydantic settings, env validation
│   │   │   ├── constants.py        Centralised numeric constants
│   │   │   ├── auth.py             get_current_user dependency
│   │   │   ├── security.py         bcrypt + JWT
│   │   │   ├── token_blacklist.py  Mongo-backed revoke + check
│   │   │   ├── database.py         Motor + PyMongo + index init
│   │   │   ├── usage.py            Atomic plan-limit enforcement
│   │   │   ├── google_auth.py      Mongo-only token storage + refresh
│   │   │   ├── google_services.py  LRU cache of Google API clients
│   │   │   ├── user_context.py     Thread-local current user + tz
│   │   │   ├── logger.py           Structured JSON logger
│   │   │   ├── email_service.py    Resend (verification + reset codes)
│   │   │   └── file_handler.py     Upload → image / text / pdf
│   │   ├── api/
│   │   │   ├── chat.py             POST /chat/stream + /chat/confirm
│   │   │   ├── auth_routes.py      signup / login / refresh / logout /
│   │   │   │                       forgot-password / reset-password
│   │   │   ├── google_oauth.py     /auth/google/{url, callback, status, disconnect}
│   │   │   ├── conversations.py    CRUD + message append/replace (capped)
│   │   │   ├── memory.py           DELETE /memory
│   │   │   ├── analytics.py        Parses logs/agent.log
│   │   │   ├── dashboard.py        Stats endpoints
│   │   │   └── status.py           GET /status (Ollama health)
│   │   ├── services/
│   │   │   ├── agent.py            chat() + ReAct loop
│   │   │   ├── llm.py              Ollama HTTP (pooled, retry, timeout-tunable)
│   │   │   ├── tool_registry.py    TOOLS schema + execute_tool dispatcher
│   │   │   ├── robustness.py       hallucination guard, text parser, arg extract
│   │   │   ├── date_resolver.py    Relative → absolute date (per-user tz)
│   │   │   ├── preflight.py        Clarification + multi-step detection
│   │   │   └── scheduler.py        APScheduler + MongoDB jobs
│   │   └── tools/                  Per-category tool implementations
│   │       ├── gmail_tool.py
│   │       ├── calendar_tool.py
│   │       ├── drive_tool.py
│   │       ├── docs_tool.py
│   │       ├── sheets_tool.py
│   │       ├── people_tool.py
│   │       ├── tasks_tool.py
│   │       ├── web_search.py
│   │       ├── url_tool.py
│   │       ├── youtube_tool.py
│   │       ├── code_tool.py        Sandboxed subprocess
│   │       ├── memory.py           ChromaDB + MongoDB
│   │       ├── briefing_tool.py
│   │       ├── meeting_prep.py
│   │       ├── email_digest.py
│   │       ├── followups_tool.py
│   │       ├── routines_tool.py
│   │       └── prompt_config.py    System prompt + HINT_RULES
│   ├── scripts/
│   │   └── smoke_test.py           End-to-end backend smoke suite
│   ├── data/memory_db/             ChromaDB persistence dir (gitignored)
│   ├── logs/                       Structured JSON logs (gitignored)
│   ├── Dockerfile                  Multi-stage, non-root, healthcheck
│   ├── .dockerignore
│   ├── .env.example
│   ├── requirements.txt            Version-bounded
│   └── run.py                      Dev server entry
│
├── frontend/
│   ├── app/
│   │   ├── page.tsx                Main chat page
│   │   ├── login/, signup/
│   │   ├── forgot-password/        Two-step reset flow
│   │   ├── analytics/, dashboard/, settings/, plans/
│   │   └── api/chat/stream/        Server-side rewrite to backend
│   ├── components/
│   │   ├── Sidebar.tsx, Header.tsx
│   │   ├── ChatWindow.tsx, Message.tsx, InputBar.tsx
│   │   ├── ToolPanel.tsx, ErrorBoundary.tsx, Toast.tsx
│   ├── lib/
│   │   ├── auth.tsx                JWT + authFetch + auto-refresh
│   │   ├── useAgent.ts             SSE fetch / abort / confirm
│   │   ├── useConversations.ts     API-backed CRUD
│   │   ├── useGoogleConnect.ts     Popup + polling + blocked-fallback
│   │   ├── useToast.ts, useKeyboardShortcuts.ts
│   │   ├── markdown.ts             Custom Markdown parser
│   │   └── safeMarkdown.ts         DOMPurify + link-hardening
│   ├── middleware.ts               Public-route allowlist
│   ├── next.config.js              standalone output + API rewrites
│   ├── Dockerfile                  3-stage, standalone, non-root
│   ├── .dockerignore
│   ├── .env.example
│   └── package.json
│
├── docker-compose.yml              mongodb + backend + frontend (+ optional ollama)
├── .gitignore                      Excludes .env, secrets, logs, Claude files
└── README.md                       This file
```

---

## Configuration

All backend config is env-driven. See `backend/.env.example` for the
complete list with explanations. Key vars:

| Var | Required? | Notes |
|---|---|---|
| `JWT_SECRET` | **Yes** | ≥ 32 chars. Generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `MONGODB_URI` | Yes | Defaults to `mongodb://localhost:27017` |
| `OLLAMA_URL` | Yes | Full URL incl. `/api/chat` |
| `OLLAMA_MODEL` | Yes | e.g. `qwen3.5:27b` |
| `GOOGLE_OAUTH_CLIENT_ID` | For Google | OAuth 2.0 **Web** Client from Google Cloud Console |
| `GOOGLE_OAUTH_CLIENT_SECRET` | For Google | Same as above |
| `GOOGLE_OAUTH_REDIRECT_URI` | For Google | Must match the URI registered in Google Cloud Console |
| `RESEND_API_KEY` | Optional | Without it, signup auto-verifies and password reset returns the code in the API response (dev fallback) |
| `TIMEZONE` | No | Default for new users only — each user has their own tz |
| `FREE_DAILY_MESSAGES` | No | Default 25 |
| `FREE_DAILY_TOOL_CALLS` | No | Default 50 |
| `CORS_ORIGINS` | No | Comma-separated; defaults to localhost |

Startup fails fast on missing `JWT_SECRET` / `MONGODB_URI`. Missing
`GOOGLE_OAUTH_CLIENT_*` and `RESEND_API_KEY` only emit warnings — the
relevant features simply degrade.

---

## Local development

```bash
# ── Backend ────────────────────────────────────────────────────────────────
cd backend
python -m venv .venv
source .venv/bin/activate            # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
python run.py                        # uvicorn on :8000 with reload

# ── Frontend ───────────────────────────────────────────────────────────────
cd frontend
npm install
npm run dev                          # Next on :3000 with HMR
```

Frontend `/api/*` requests are proxied to the backend via Next.js rewrites
(see `next.config.js`).

**MongoDB**: easiest is `docker run -d -p 27017:27017 mongo:7`. You can
also run only Mongo via compose: `docker compose up -d mongodb`.

**Ollama**: run separately. The agent's `OLLAMA_URL` should point at
`http://host.docker.internal:11434/api/chat` when the backend is in Docker
but Ollama is on the host.

---

## Docker deployment

```bash
docker compose up --build
```

Brings up three services:

| Service | Image | Port | Purpose |
|---|---|---|---|
| `mongodb` | `mongo:7` | 27017 | All user state |
| `backend` | built from `backend/Dockerfile` | 8000 | FastAPI |
| `frontend` | built from `frontend/Dockerfile` | 3000 | Next.js standalone |

**Volumes** (named, survive `docker compose down`):

- `mongodb-data` — MongoDB datafiles
- `backend-data` — ChromaDB embeddings index
- `backend-logs` — `agent.log` (parsed by `/analytics`)

Wipe everything with `docker compose down -v`.

**Optional in-compose Ollama**: there's a commented-out service in
`docker-compose.yml` you can enable if you want Ollama in the same network.
GPU access requires NVIDIA Container Toolkit and the commented `deploy`
section.

**Production checklist**:

- [ ] `JWT_SECRET` is at least 48 bytes of `secrets.token_urlsafe(...)`.
- [ ] `RESEND_API_KEY` set and the `from` address is a verified domain (the
      example uses Resend's sandbox `onboarding@resend.dev` which only sends
      to your own email).
- [ ] `GOOGLE_OAUTH_REDIRECT_URI` matches what's registered in Google Cloud
      Console — `https://YOUR_HOST/auth/google/callback` for prod.
- [ ] `CORS_ORIGINS` is your actual frontend origin, no wildcards.
- [ ] TLS termination in front of the stack (nginx / Caddy / a load balancer).
      The backend uses `--proxy-headers` so it'll pick up `X-Forwarded-*`.
- [ ] MongoDB on a private network, not exposed to the public internet.

---

## Tools available to the agent

| Category | Tools |
|---|---|
| Gmail | `read_emails`, `read_email`, `search_emails`, `send_email`, `send_reply`, `trash_email`, `mark_email_read/unread` |
| Calendar | `fetch_calendar`, `get_event`, `create_event`, `update_event`, `delete_event` (Google Meet auto-attached when attendees present) |
| Drive | `list_drive_files`, `get_file_info`, `create_folder`, `share_file` |
| Docs | `list_docs`, `read_doc`, `create_doc`, `append_doc` |
| Sheets | `list_sheets`, `read_sheet`, `write_sheet`, `append_sheet`, `create_sheet` |
| Contacts | `list_contacts`, `search_contacts`, `get_contact`, `create_contact` |
| Tasks | `list_tasks`, `create_task`, `update_task`, `complete_task`, `delete_task` |
| Web | `web_search` (DuckDuckGo), `fetch_url`, `summarize_url` |
| YouTube | `youtube_search` |
| Code | `run_code` — sandboxed Python subprocess (40+ pattern blocklist, isolated mode, 10s timeout) |
| Memory | `search_memory`, `save_memory`, `list_saved_memories`, `delete_memory`, `memory_stats` |
| News | `fetch_news` |
| Briefing | `morning_briefing`, `send_briefing_email` (Pro) |
| Routines | `create_routine`, `run_routine`, `list_routines`, `delete_routine` (Pro) |
| Follow-ups | `scan_followups` |
| Email Digest | `email_digest` |
| Meeting Prep | `meeting_prep` |
| Scheduler | `schedule_action`, `list_scheduled_actions`, `delete_scheduled_action` (Pro) |

Write tools (anything mutating Google or sending email) trigger a
**confirmation flow**: the agent emits a `confirm` SSE event, the UI shows
an approve/cancel card, and the user response unblocks the agent thread.
A 120-second timeout returns `None` (distinct from declined) so the UI can
tell the user the action was skipped rather than rejected.

---

## Authentication model

**JWT** with two token types:

- **Access token** (`type=access`, 24h, includes `jti` and `iat`)
- **Refresh token** (`type=refresh`, 7d, includes `jti` and `iat`)

Both are HS256-signed with `JWT_SECRET`.

**Revocation**: each token's `jti` lives in `revoked_tokens` (TTL-indexed)
after logout. `get_current_user()` rejects revoked tokens. Refresh tokens
are **single-use** — `POST /auth/refresh` revokes the consumed token and
issues a new pair.

**Session invalidation**: password change and password reset bump
`users.tokens_invalid_before` to "now" (unix ts). `get_current_user()`
rejects any token with `iat < tokens_invalid_before` — forces every other
session to log in again with the new password.

**Email verification** (signup):

1. `POST /auth/signup` → pending row in `pending_signups`, 6-digit code emailed
2. `POST /auth/verify` → user created in `users`, tokens issued

**Password reset**:

1. `POST /auth/forgot-password` → enumeration-safe generic response; hashed
   code stored in `password_resets` (TTL 15 min, 5 attempts max)
2. `POST /auth/reset-password` → validates code, hashes new password, bumps
   `tokens_invalid_before`, returns fresh tokens

**Dev fallback** (no `RESEND_API_KEY`): both verification and reset return
the code in the API response. Convenient for local dev; do NOT use in
production.

---

## Security model

| Layer | Mechanism |
|---|---|
| Password storage | bcrypt via `passlib`, auto-deprecation enabled |
| Token integrity | HS256 + `jti` for revocation + `iat` for session invalidation |
| Rate limiting | `slowapi`. `/chat/stream` 10/min; `/auth/login` 10/min; `/auth/signup` 5/min; `/auth/forgot-password` 3/min; `/auth/reset-password` 10/min; `/auth/refresh` 20/min; `/auth/verify` 10/min |
| OAuth CSRF | Random 32-byte URL-safe state in `oauth_states` (Mongo, TTL 10 min), single-use via `find_one_and_delete` |
| OAuth tokens | Stored only in MongoDB (`users.google_token`). Refresh failure on `invalid_grant` auto-wipes the token + service cache so the user gets a clear "reconnect" message rather than an opaque error loop |
| Code execution | Subprocess in isolated mode (`python -I -c`), 40+ pattern blocklist (covers `__builtins__`, `importlib`, reflection escapes, file I/O, OS / socket / ctypes), 10s timeout, 10K char input cap. Treat as defence-in-depth, not a true sandbox — keep it off untrusted networks |
| XSS | Custom Markdown parser → DOMPurify with narrow `ALLOWED_TAGS`, no `style` attribute. Anchors are force-rewritten via `afterSanitizeAttributes` hook to `target=_blank rel=noopener noreferrer` |
| CORS | Origin allowlist, narrow methods, narrow headers, `allow_credentials=false` (the app uses Bearer tokens, not cookies) |
| Auth enumeration | `/auth/forgot-password` returns the same generic message whether or not the email exists. `/auth/login` returns 401 for both unknown email and bad password |
| Confirmation race | Write-op confirm returns `True` / `False` / `None` (timeout) so the agent surfaces the distinction |
| Daemon thread safety | Agent thread wraps every exception, always emits the SSE sentinel, always clears thread-local user |
| MongoDB indexes | Unique on `users.email`, `pending_signups.email`, `routines.{user_id,name}`, `usage_tracking.{user_id,date}`, `revoked_tokens.jti`, `oauth_states.state`, `password_resets.email`. TTLs on pending signups (1h), password resets (15m), revoked tokens (token-expiry), oauth states (10m) |

---

## Database schema

Top-level collections in MongoDB (`kafka_agent` by default):

| Collection | Key fields |
|---|---|
| `users` | `email` (unique), `password_hash`, `name`, `plan`, `timezone`, `email_verified`, `google_connected`, `google_connected_at`, `google_token` (serialised creds), `tokens_invalid_before`, `briefing_email`, `briefing_enabled`, `briefing_time` |
| `conversations` | `user_id`, `title`, `messages[]`, `pinned`, `created_at`, `updated_at` |
| `memory_exchanges` | `user_id`, `user_msg`, `assistant_msg`, `timestamp` (short-term context buffer) |
| `saved_memories` | `user_id`, `content`, `category`, `label`, `timestamp` |
| `routines` | `user_id`, `name` (unique per user), `steps_json` |
| `scheduled_jobs` | `user_id`, `description`, `cron`, `action_type`, `action_args` |
| `usage_tracking` | `user_id`, `date` (UTC), `message_count`, `tool_call_count` |
| `pending_signups` | `email`, `password_hash`, `name`, `verification_code`, `created_at` (TTL 1h) |
| `revoked_tokens` | `jti`, `expires_at` (TTL = token expiry) |
| `oauth_states` | `state`, `user_id`, `created_at` (TTL 10m) |
| `password_resets` | `email`, `user_id`, `code_hash`, `expires_at`, `attempts`, `created_at` (TTL 15m) |

Semantic embeddings live in **ChromaDB** (`backend/data/memory_db/`) with
per-user collections.

---

## API surface

`/docs` (Swagger) at runtime. Highlights:

### Auth (public)
- `POST /auth/signup` `{email, name, password}`
- `POST /auth/verify` `{email, code}`
- `POST /auth/login` `{email, password}` → `{access_token, refresh_token, user}`
- `POST /auth/refresh` `{refresh_token}` → new pair (rotates)
- `POST /auth/logout` `{refresh_token?}` (revokes presented tokens)
- `POST /auth/forgot-password` `{email}` (enumeration-safe)
- `POST /auth/reset-password` `{email, code, new_password}`
- `POST /auth/resend-code` `{email}`

### Auth (authenticated)
- `GET  /auth/me`
- `GET  /auth/usage`
- `PATCH /auth/plan` `{plan}` (free|pro)
- `PATCH /auth/profile` `{name?, timezone?, briefing_*?}`
- `PATCH /auth/password` `{current_password, new_password}`
- `DELETE /auth/account`

### Google OAuth (authenticated)
- `GET    /auth/google/url`         → `{url, state}` (popup target)
- `GET    /auth/google/callback`    (Google redirects here; HTML response)
- `GET    /auth/google/status`      → `{connected, scopes, connected_at}`
- `DELETE /auth/google/disconnect`

### Chat
- `POST /chat/stream` `multipart` (`message`, optional `file`) → SSE
- `POST /chat/confirm` `{approved: bool}`

### Conversations / memory / analytics
- `GET/POST/PATCH/DELETE /conversations[/{id}][/messages]` (capped at 500 msgs per call)
- `DELETE /memory`
- `GET /analytics`
- `GET /dashboard`

### Public
- `GET /status` — Ollama health + model name

---

## Testing

End-to-end backend smoke test exercises every non-streaming endpoint:

```bash
cd backend
PYTHONIOENCODING=utf-8 python scripts/smoke_test.py
```

Output is colour-coded `PASS` / `FAIL` per check. The test creates a
dedicated `smoketest+kafka@example.com` user and cleans up afterwards,
so it's safe to re-run.

Currently covers (38 checks): public endpoints, signup → login → me →
usage, token refresh + rotation + revocation, logout, full conversations
CRUD with cap enforcement, memory wipe, analytics + dashboard, Google
OAuth URL minting + state row creation, forgot-password dev fallback →
reset → re-login, enumeration safety, account deletion.

What's **not** covered (needs live external services):

- Actual `/chat/stream` end-to-end (needs Ollama)
- Real Google API calls (needs a test Google account in CI)
- Rate-limit enforcement under load

---

## Troubleshooting

**`invalid_grant` from a Gmail tool right after connecting**
Your in-memory Google service cache had stale credentials. Disconnect
and reconnect from Settings — the cache is now invalidated on token save
and the code self-heals on `invalid_grant` by wiping the bad token and
prompting reconnect. If it persists, check that
`GOOGLE_OAUTH_REDIRECT_URI` exactly matches what's registered in Google
Cloud Console.

**Frontend builds in dev but `npm run build` fails**
Make sure `BACKEND_URL` is set (or accept the default `http://localhost:8000`).
The build doesn't actually hit the backend, but it bakes the URL into
the rewrites manifest.

**MongoDB indexes not created**
Indexes are created at app startup via the `lifespan` hook. If you
manually skipped the startup or hit Mongo before the app booted, run any
endpoint that triggers `init_indexes` (e.g. `GET /status`).

**Signup says "verification sent" but no email arrives**
Resend's sandbox `from` address (`onboarding@resend.dev`) only delivers
to your own verified email. For testing with arbitrary addresses, verify
a domain in Resend and change the `from` in `email_service.py`. Without
`RESEND_API_KEY` set, signup auto-verifies — useful for dev.

**`Event loop is closed` in smoke test**
You're not using the included script — Motor's async client requires one
event loop across calls. `backend/scripts/smoke_test.py` handles this
via `httpx.AsyncClient + ASGITransport`.

---

## Roadmap

- Frontier-model option (Claude / OpenAI) — would delete ~600 LOC of
  robustness layers
- Async-only agent loop (drop the daemon-thread + sync DB client)
- Real test suite (pytest fixtures + Mongo isolation + mocked Ollama)
- Stripe billing for Pro plan
- WebSocket support (currently SSE only)
- Slice `tool_registry.py` into per-category dispatch modules

See `PROGRESS.md` (gitignored, local notes) for in-flight work.

---

## License

Private / unlicensed — internal project.
