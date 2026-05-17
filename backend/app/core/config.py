"""
Centralized application settings.
All configuration is read from environment variables / .env file.
Nothing sensitive is hardcoded here.
"""
import logging
import os
from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

_log = logging.getLogger("kafka_agent.config")

# backend/ root — always absolute, regardless of cwd.
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE     = _BACKEND_ROOT / ".env"


class Settings(BaseSettings):
    # ── LLM ────────────────────────────────────────────────────────────────────
    ollama_url:   str = "http://localhost:11434/api/chat"
    ollama_model: str = "qwen3.5:27b"

    # ── Timezone ────────────────────────────────────────────────────────────────
    # Default for new users only — each user has their own `timezone` field.
    timezone: str = "Asia/Karachi"

    # ── Google OAuth ────────────────────────────────────────────────────────────
    # App-level client credentials from Google Cloud Console (OAuth 2.0 Web).
    # Per-user tokens live in MongoDB users.google_token — never on disk.
    google_oauth_client_id:     str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri:  str = "http://localhost:8000/auth/google/callback"

    # ── Memory storage ──────────────────────────────────────────────────────────
    # ChromaDB persistence directory. Per-user conversations + saved facts
    # are stored in MongoDB; this directory holds the embedding index.
    memory_db_dir: str = "data/memory_db"

    # ── MongoDB ─────────────────────────────────────────────────────────────────
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db:  str = "kafka_agent"

    # ── JWT Auth ────────────────────────────────────────────────────────────────
    jwt_secret:                str = ""
    jwt_algorithm:             str = "HS256"
    jwt_access_expire_minutes: int = 1440   # 24 hours
    jwt_refresh_expire_days:   int = 7

    # ── Resend (email verification + password reset) ─────────────────────────
    resend_api_key: str = ""

    # ── Free plan limits ────────────────────────────────────────────────────────
    free_daily_messages:   int = 25
    free_daily_tool_calls: int = 50

    # ── Server ──────────────────────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000

    # ── CORS ────────────────────────────────────────────────────────────────────
    cors_origins: str = "http://localhost:3000,http://localhost:3001"

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    def _abs(self, p: str) -> Path:
        """Resolve a path relative to backend/ root if not already absolute."""
        path = Path(p)
        return path if path.is_absolute() else _BACKEND_ROOT / path

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def memory_db_path(self) -> Path:
        return self._abs(self.memory_db_dir)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    _validate_settings(s)
    return s


def _validate_settings(s: Settings) -> None:
    """Fail fast on misconfiguration. Tests can bypass by setting KAFKA_SKIP_VALIDATION=1."""
    if os.environ.get("KAFKA_SKIP_VALIDATION"):
        return

    errors: list[str] = []
    if len(s.jwt_secret) < 32:
        errors.append(
            "JWT_SECRET must be set to at least 32 random bytes (use "
            "`python -c 'import secrets; print(secrets.token_urlsafe(48))'`)."
        )
    if not s.mongodb_uri:
        errors.append("MONGODB_URI must be set.")

    if not s.google_oauth_client_id or not s.google_oauth_client_secret:
        _log.warning(
            "GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET not set — "
            "Google integration will be disabled until configured."
        )
    if not s.resend_api_key:
        _log.warning(
            "RESEND_API_KEY is empty — email verification and password reset "
            "will use dev-mode fallback (code returned in API response)."
        )

    if errors:
        raise RuntimeError(
            "Invalid configuration:\n  - " + "\n  - ".join(errors)
        )


# Module-level singleton — import this everywhere.
settings = get_settings()
