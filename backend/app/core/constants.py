"""
Centralized numeric and string constants.

Anything tunable that isn't user-configurable env config lives here so the
"why is this 120?" question always has one answer to point at. Env-tunable
values stay in `config.py`; this file is for in-code constants that have
behavioural meaning across multiple modules.
"""

# ── Chat / streaming ─────────────────────────────────────────────────────────
MAX_MESSAGE_CHARS:        int = 10_000             # /chat/stream message body
MAX_UPLOAD_BYTES:         int = 10 * 1024 * 1024   # /chat/stream attachment
CONFIRM_TIMEOUT_SEC:      int = 120                # write-op confirmation wait
SSE_DONE_SENTINEL:        str = "[DONE]"

# ── Agent ReAct loop ─────────────────────────────────────────────────────────
AGENT_MAX_ITER:           int = 10                 # max LLM↔tool round-trips
TOOL_MAX_RETRIES:         int = 1                  # retries on transient tool errors
TOOL_RETRY_DELAY_SEC:     float = 2.0
LOOP_GUARD_REPEAT_LIMIT:  int = 2                  # same tool called this many → force answer
RESULT_MAX_CHARS:         int = 4000               # truncation of tool result before LLM

# ── LLM ──────────────────────────────────────────────────────────────────────
LLM_TIMEOUT_SEC:          int   = 300              # full agent-loop call ceiling
LLM_RETRIES:              int   = 2
LLM_ARG_EXTRACT_TIMEOUT_SEC: float = 60.0          # cap for robustness-layer extract calls
LLM_TEMP_TOOL:            float = 0.15
LLM_TEMP_TEXT:            float = 0.5
LLM_NUM_CTX:              int   = 16384
LLM_NUM_PREDICT:          int   = 2048

# ── Auth ─────────────────────────────────────────────────────────────────────
PASSWORD_MIN_LENGTH:      int = 8
RESET_CODE_TTL_SEC:       int = 900                # password_resets TTL (15 min)
RESET_MAX_ATTEMPTS:       int = 5
SIGNUP_CODE_TTL_SEC:      int = 3600               # pending_signups TTL (1 hour)
OAUTH_STATE_TTL_SEC:      int = 600                # google oauth_states TTL (10 min)

# ── Memory ───────────────────────────────────────────────────────────────────
MEMORY_CAP_PER_USER:      int = 500                # per-user ChromaDB conversation cap
MEMORY_MIN_ASSISTANT_LEN: int = 10                 # skip recording shorter exchanges
RECENT_CONTEXT_COUNT:     int = 4                  # past turns injected into the prompt

# ── Google service cache ─────────────────────────────────────────────────────
GOOGLE_CACHE_MAX_SIZE:    int = 500                # LRU entries (≈ users × services)
