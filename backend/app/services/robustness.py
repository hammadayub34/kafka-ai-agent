"""
Robustness layers — hallucination guard, text-call parser, arg extraction,
write-arg validation, refusal detection, and result utilities.

These compensate for small-model unreliability (qwen3.5:27b). If the model
is upgraded to a large frontier model, most of this file can be deleted.
"""
import json
import re

from app.core.constants import LLM_ARG_EXTRACT_TIMEOUT_SEC, RESULT_MAX_CHARS
from app.services.llm import _call_llm
from app.services.tool_registry import TOOLS, _TOOL_NAMES, WRITE_TOOLS, _ERROR_PREFIXES
from app.tools.prompt_config import build_arg_extraction_prompt


# ── Constants ─────────────────────────────────────────────────────────────────

_RESULT_MAX_CHARS = RESULT_MAX_CHARS

_REFUSAL_SIGNALS = (
    "i don't have the ability", "i cannot", "i can't access", "i'm unable",
    "i am unable", "i don't have access", "i'm not able", "not possible for me",
    "as an ai", "i lack the ability", "i do not have the ability",
    "unfortunately i cannot", "i don't support", "i cannot perform",
    "i don't have real-time", "i don't have the capability",
    "i'm not connected", "no access to", "i cannot retrieve",
    "i'm not able to access", "i don't have the tools",
)

# Patterns that indicate the model fabricated a completed action.
_HALLUCINATION_PATTERNS = (
    r"(?:meeting|event|appointment)\s+(?:has been |is |was )?(?:scheduled|created|added|booked)",
    r"(?:email|message)\s+(?:has been |is |was )?(?:sent|delivered)",
    r"(?:event|meeting|appointment)\s+(?:has been |is |was )?(?:deleted|cancelled|removed)",
    r"i(?:'ve| have)\s+(?:scheduled|created|sent|deleted|updated|booked)",
    r"successfully\s+(?:scheduled|created|sent|deleted|updated|booked)",
    r"(?:created|scheduled)\s+for\s+\d{4}-\d{2}-\d{2}",
)


# ── Refusal detection ────────────────────────────────────────────────────────

def _is_refusal(content: str) -> bool:
    c = content.lower()
    return any(s in c for s in _REFUSAL_SIGNALS)


# ── Hallucination detection ──────────────────────────────────────────────────

def _is_hallucinated_action(content: str, tools_called: set) -> bool:
    """
    Return True if the model's text claims an action was completed but no
    tool matching that action was actually called during this iteration.
    """
    if tools_called & WRITE_TOOLS:
        return False   # a real write tool was called -- not a hallucination
    c = content.lower()
    return any(re.search(p, c) for p in _HALLUCINATION_PATTERNS)


# ── Text-based tool call parser ──────────────────────────────────────────────
# Small models sometimes output tool calls as plain text rather than structured
# tool_calls. This catches common patterns.

_TEXT_CALL_RE = [
    re.compile(r'\{[^{}]*"name"\s*:\s*"(\w+)"[^{}]*"arguments"\s*:\s*(\{[^}]*\})', re.DOTALL),
    re.compile(r'\b(\w+)\s*\(\s*(\{[^}]*\})\s*\)', re.DOTALL),
]


def _parse_text_tool_call(content: str) -> tuple[str, dict] | None:
    for pattern in _TEXT_CALL_RE:
        m = pattern.search(content)
        if m and m.group(1) in _TOOL_NAMES:
            try:
                return m.group(1), json.loads(m.group(2))
            except Exception:
                pass
    # Last resort: tool name mentioned in text (no parseable args)
    for tool_name in _TOOL_NAMES:
        if re.search(rf"\b{re.escape(tool_name)}\b", content, re.IGNORECASE):
            return tool_name, {}
    return None


# ── Fallback arg extraction ──────────────────────────────────────────────────

def _extract_args_for_tool(tool_name: str, resolved_message: str) -> dict:
    """
    Dedicated LLM call to extract structured JSON args for a tool.
    Uses the date-resolved user message so no relative dates remain.
    """
    tool_def = next((t for t in TOOLS if t["function"]["name"] == tool_name), None)
    if not tool_def:
        return {}

    props_json = json.dumps(tool_def["function"]["parameters"]["properties"], indent=2)
    prompt     = build_arg_extraction_prompt(tool_name, props_json)

    # Arg extraction is a small, focused prompt — cap it tightly so a hung
    # Ollama doesn't burn the agent thread's whole 300s LLM budget.
    response = _call_llm(
        [
            {"role": "system", "content": prompt},
            {"role": "user",   "content": resolved_message},
        ],
        use_tools=False,
        timeout=LLM_ARG_EXTRACT_TIMEOUT_SEC,
    )
    raw = response.get("content", "{}")
    try:
        match = re.search(r"\{[\s\S]*\}", raw)
        return json.loads(match.group()) if match else {}
    except Exception:
        return {}


# ── Write-tool argument validation ───────────────────────────────────────────

_GENERIC_VALUES = {
    "", "none", "n/a", "na", "tbd", "tba", "unknown",
    "meeting", "event", "appointment", "call", "task", "untitled",
}

_WRITE_TOOL_VALIDATION: dict[str, dict] = {
    "create_event": {
        "check": {
            "summary": "What should the event be called / what is it for?",
            "start":   "What date and time should it start?",
        },
        "datetime_fields": ["start", "end"],
    },
    "update_event": {
        "check": {"search_term": "Which event should I update?"},
        "datetime_fields": [],
    },
    "delete_event": {
        "check": {"search_term": "Which event should I delete?"},
        "datetime_fields": [],
    },
    "send_email": {
        "check": {
            "to":      "Who should I send the email to?",
            "subject": "What should the subject line be?",
            "body":    "What should the email say?",
        },
        "datetime_fields": [],
    },
    "send_reply": {
        "check": {"body": "What would you like to say in the reply?"},
        "datetime_fields": [],
    },
    "create_task": {
        "check": {"title": "What should the task be called?"},
        "datetime_fields": [],
    },
    "update_task": {
        "check": {"title_search": "Which task should I update?"},
        "datetime_fields": [],
    },
    "complete_task": {
        "check": {"title_search": "Which task should I mark as completed?"},
        "datetime_fields": [],
    },
    "delete_task": {
        "check": {"title_search": "Which task should I delete?"},
        "datetime_fields": [],
    },
    "send_briefing_email": {
        "check": {},
        "datetime_fields": [],
    },
    "create_routine": {
        "check": {
            "name":       "What should this routine be called?",
            "steps_json": "What steps should the routine include?",
        },
        "datetime_fields": [],
    },
    "delete_routine": {
        "check": {"name": "Which routine should I delete?"},
        "datetime_fields": [],
    },
}

_ISO_DT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


def _validate_write_args(tool_name: str, args: dict) -> list[str]:
    rules = _WRITE_TOOL_VALIDATION.get(tool_name)
    if not rules:
        return []
    questions: list[str] = []
    for field, question in rules["check"].items():
        val = str(args.get(field, "")).strip().lower()
        if val in _GENERIC_VALUES:
            questions.append(question)
    for field in rules.get("datetime_fields", []):
        val = str(args.get(field, "")).strip()
        if val and not _ISO_DT_RE.match(val):
            questions.append(
                f"The {field} time wasn't clear -- please give an exact date and time "
                "(e.g. tomorrow at 3pm, or 2026-03-16T15:00:00)"
            )
    return questions


# ── Tool result validation ───────────────────────────────────────────────────

def _is_tool_error(result: str) -> bool:
    """Return True if the tool returned an error string."""
    lower = result.strip().lower()
    return any(lower.startswith(p) for p in _ERROR_PREFIXES)


# ── Result compression ───────────────────────────────────────────────────────

def _compress_result(result: str) -> str:
    if len(result) <= _RESULT_MAX_CHARS:
        return result
    return result[:_RESULT_MAX_CHARS - 80] + f"\n\n[... truncated at {_RESULT_MAX_CHARS} chars ...]"
