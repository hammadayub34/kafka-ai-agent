"""
Structured logging for the agent pipeline.

Logs JSON-formatted entries to both console and a rotating log file.
Every tool call, LLM call, robustness trigger, and timing is captured.

Usage:
    from app.core.logger import log
    log.tool_call("web_search", {"query": "weather"})
    log.tool_result("web_search", "Sunny, 32C", elapsed_ms=450)
"""
import json
import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from functools import wraps

# ── Log directory ─────────────────────────────────────────────────────────────

_LOG_DIR = Path(__file__).resolve().parent.parent.parent / "logs"
_LOG_DIR.mkdir(exist_ok=True)

# ── Python logger setup ──────────────────────────────────────────────────────

_logger = logging.getLogger("kafka_agent")
_logger.setLevel(logging.DEBUG)

# Cache the import once — the per-record `from … import` inside format() was
# both slow (it ran on every log line) and silently swallowed any errors.
try:
    from app.core.user_context import get_current_user_sync as _get_user_sync
except Exception:  # pragma: no cover — module always importable at runtime
    _get_user_sync = lambda: None  # type: ignore[assignment]


def _current_user_id() -> str | None:
    user = _get_user_sync()
    if user and "_id" in user:
        return str(user["_id"])
    return None


# JSON formatter
class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "event": getattr(record, "event", record.getMessage()),
        }
        data = getattr(record, "data", None)
        if data:
            entry["data"] = data
        uid = _current_user_id()
        if uid:
            entry["user_id"] = uid
        return json.dumps(entry, ensure_ascii=False, default=str)

_fmt = _JsonFormatter()

# Console handler (concise)
_ch = logging.StreamHandler()
_ch.setLevel(logging.INFO)
_ch.setFormatter(_fmt)
_logger.addHandler(_ch)

# File handler (detailed, rotating)
_fh = RotatingFileHandler(
    str(_LOG_DIR / "agent.log"),
    maxBytes=5 * 1024 * 1024,  # 5 MB
    backupCount=3,
    encoding="utf-8",
)
_fh.setLevel(logging.DEBUG)
_fh.setFormatter(_fmt)
_logger.addHandler(_fh)


# ── Structured log API ────────────────────────────────────────────────────────

class AgentLogger:
    """Structured logging for the agent pipeline."""

    def _log(self, level: int, event: str, data: dict | None = None):
        record = _logger.makeRecord(
            _logger.name, level, "", 0, event, (), None,
        )
        record.event = event  # type: ignore[attr-defined]
        record.data = data    # type: ignore[attr-defined]
        _logger.handle(record)

    # ── Pipeline events ──────────────────────────────────────────────────

    def chat_start(self, message: str, hint_tool: str = ""):
        self._log(logging.INFO, "chat_start", {
            "message": message[:200],
            "hint_tool": hint_tool or None,
        })

    def chat_end(self, message: str, response_len: int, elapsed_ms: int):
        self._log(logging.INFO, "chat_end", {
            "message": message[:100],
            "response_len": response_len,
            "elapsed_ms": elapsed_ms,
        })

    def preflight_clarification(self, tool: str, question: str):
        self._log(logging.INFO, "preflight_clarification", {
            "tool": tool,
            "question": question[:100],
        })

    def date_resolved(self, original: str, resolved: str):
        if original != resolved:
            self._log(logging.DEBUG, "date_resolved", {
                "original": original[:100],
                "resolved": resolved[:100],
            })

    # ── LLM events ───────────────────────────────────────────────────────

    def llm_call(self, use_tools: bool, message_count: int):
        self._log(logging.DEBUG, "llm_call", {
            "use_tools": use_tools,
            "message_count": message_count,
        })

    def llm_response(self, has_tool_calls: bool, content_len: int, elapsed_ms: int):
        self._log(logging.INFO, "llm_response", {
            "has_tool_calls": has_tool_calls,
            "content_len": content_len,
            "elapsed_ms": elapsed_ms,
        })

    def llm_error(self, error: str):
        self._log(logging.ERROR, "llm_error", {"error": error})

    # ── Tool events ──────────────────────────────────────────────────────

    def tool_call(self, name: str, args: dict):
        self._log(logging.INFO, "tool_call", {
            "tool": name,
            "args": {k: str(v)[:100] for k, v in args.items()},
        })

    def tool_result(self, name: str, result_preview: str, elapsed_ms: int, is_error: bool = False):
        self._log(
            logging.WARNING if is_error else logging.INFO,
            "tool_result",
            {
                "tool": name,
                "preview": result_preview[:200],
                "elapsed_ms": elapsed_ms,
                "is_error": is_error,
            },
        )

    # ── Robustness events ────────────────────────────────────────────────

    def robustness(self, layer: str, detail: str = ""):
        self._log(logging.WARNING, "robustness_trigger", {
            "layer": layer,
            "detail": detail[:200],
        })

    def confirmation(self, tool: str, approved: bool):
        self._log(logging.INFO, "confirmation", {
            "tool": tool,
            "approved": approved,
        })


log = AgentLogger()


# ── Timing helper ─────────────────────────────────────────────────────────────

def timed(fn):
    """Decorator that returns (result, elapsed_ms)."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = fn(*args, **kwargs)
        elapsed = int((time.perf_counter() - start) * 1000)
        return result, elapsed
    return wrapper
