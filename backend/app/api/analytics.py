"""
Analytics endpoint — parses the structured JSON log file to surface
per-user tool usage, response times, error counts, and robustness triggers.
"""
import json
from collections import defaultdict
from pathlib import Path

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user

router = APIRouter(tags=["analytics"])

_LOG_FILE = Path(__file__).resolve().parent.parent.parent / "logs" / "agent.log"

# Maximum number of log lines to read (from the tail of the file).
_MAX_LINES = 2000


def _read_tail(path: Path, max_lines: int) -> list[str]:
    """Return up to *max_lines* lines from the end of the file."""
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        return lines[-max_lines:]
    except OSError:
        return []


def _parse_log_lines(lines: list[str]) -> list[dict]:
    """Parse JSON log lines, silently skipping malformed entries."""
    entries: list[dict] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


@router.get("/analytics")
async def get_analytics(user: dict = Depends(get_current_user)):
    """
    Compute per-user analytics from the agent log file.

    Returns
    -------
    dict
        - tool_usage:          {tool_name: count}
        - avg_response_ms:     average LLM response time (float)
        - error_count:         total ERROR-level entries
        - robustness_triggers: {layer_name: count}
        - total_chats:         number of chat_start events
        - total_tool_calls:    total tool_call events
        - recent_errors:       last 5 error entries
    """
    user_id = str(user["_id"])
    raw_lines = _read_tail(_LOG_FILE, _MAX_LINES)
    entries = _parse_log_lines(raw_lines)

    # Accumulators
    tool_usage: dict[str, int] = defaultdict(int)
    response_times: list[int] = []
    error_entries: list[dict] = []
    robustness_triggers: dict[str, int] = defaultdict(int)
    total_chats = 0
    total_tool_calls = 0

    for entry in entries:
        # Filter by user_id — skip entries from other users
        entry_user = entry.get("user_id", "")
        if entry_user and entry_user != user_id:
            continue
        # Also skip entries without user_id (global/system entries)
        # unless they're errors (keep those for debugging)
        if not entry_user and entry.get("level") != "ERROR":
            continue

        event = entry.get("event", "")
        level = entry.get("level", "")
        data = entry.get("data") or {}

        # Chat starts
        if event == "chat_start":
            total_chats += 1

        # Tool calls
        elif event == "tool_call":
            total_tool_calls += 1
            tool_name = data.get("tool", "unknown")
            tool_usage[tool_name] += 1

        # LLM response times
        elif event == "llm_response":
            elapsed = data.get("elapsed_ms")
            if isinstance(elapsed, (int, float)):
                response_times.append(int(elapsed))

        # Robustness triggers
        elif event == "robustness_trigger":
            layer = data.get("layer", "unknown")
            robustness_triggers[layer] += 1

        # Errors (any level == ERROR)
        if level == "ERROR":
            error_entries.append(entry)

    avg_response_ms = (
        round(sum(response_times) / len(response_times), 1)
        if response_times
        else 0.0
    )

    return {
        "tool_usage": dict(tool_usage),
        "avg_response_ms": avg_response_ms,
        "error_count": len(error_entries),
        "robustness_triggers": dict(robustness_triggers),
        "total_chats": total_chats,
        "total_tool_calls": total_tool_calls,
        "recent_errors": error_entries[-5:],
    }
