"""
Pre-flight checks — deterministic clarification, continuation detection,
and multi-step plan injection.

These run BEFORE the LLM is called, catching obviously incomplete requests,
multi-turn follow-ups, and multi-step intents without spending an LLM round-trip.
"""
import re

# ── Continuation detection ────────────────────────────────────────────────────
# Maps assistant clarification phrases → (hint directive, tool name) so that
# when the user answers a clarification, we know which tool to route to.

_CONTINUATION_MAP: list[tuple[list[str], str, str]] = [
    (
        ["what's the meeting about", "meeting about / title", "need a couple of details",
         "just need a couple", "happy to schedule", "a few details"],
        "Call create_event using the title, date and time from the user's message. "
        "Set end = start + 1 hour if not specified. Use ISO 8601 datetimes.",
        "create_event",
    ),
    (
        ["who should i send the email to", "what should the subject", "what should the email say"],
        "Call send_email with recipient, subject and body from the user's message.",
        "send_email",
    ),
    (
        ["what would you like to say in the reply", "what would you like to reply"],
        "Call send_reply using the body from the user's message.",
        "send_reply",
    ),
    (
        ["which event should i delete"],
        "Call delete_event with the event name from the user's message.",
        "delete_event",
    ),
    (
        ["which event should i update", "which event should i reschedule"],
        "Call update_event with the event name and new details from the user's message.",
        "update_event",
    ),
]


def _detect_continuation(recent_messages: list) -> tuple[str, str]:
    """
    Check if the user is answering a previous clarification question.
    Returns (hint, tool_name) or ("", "").
    """
    last_asst = ""
    for msg in reversed(recent_messages):
        if msg.get("role") == "assistant":
            last_asst = msg.get("content", "").lower()
            break
    if not last_asst:
        return "", ""
    for patterns, hint, tool_name in _CONTINUATION_MAP:
        if any(p in last_asst for p in patterns):
            return hint, tool_name
    return "", ""


# ── Pre-flight clarification ─────────────────────────────────────────────────

_NOISE_WORDS = re.compile(
    r"\b(schedule|create|add|book|set up|set|plan|arrange|put|make|organise|organize|"
    r"meeting|event|appointment|reminder|a|an|the|for|me|my|us|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"at \d{1,2}(?::\d{2})?\s*(?:am|pm)?|\d{1,2}(?::\d{2})?\s*(?:am|pm)|"
    r"in the morning|in the afternoon|in the evening|morning|afternoon|evening|tonight)\b",
    re.IGNORECASE,
)


def _preflight_clarification(hint_tool: str, user_message: str) -> str | None:
    """
    Deterministically check if required info is missing before calling the LLM.
    Returns clarification string, or None if the request is complete.
    """
    msg = user_message.strip()

    if hint_tool == "create_event":
        # Strip date-resolved noise (absolute dates like "Monday 16 March 2026") too
        cleaned = re.sub(
            r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s+\d{1,2}\s+\w+\s+\d{4}\b",
            "", msg, flags=re.IGNORECASE,
        )
        cleaned = _NOISE_WORDS.sub("", cleaned).strip(" .,?!-")
        # Check if what remains after removing only the scheduling verbs is meaningful
        scheduling_verbs = re.sub(
            r"\b(schedule|create|add|book|set up|plan|arrange|put|make|organise|organize)\b",
            "", msg, flags=re.IGNORECASE,
        ).strip()
        if len(scheduling_verbs) < 4:
            return (
                "Sure! Just need a couple of details:\n"
                "- **What's the meeting about / title?** (e.g. Team Sync, Client Call, 1:1 with Alex)\n"
                "- **Any attendees?** (optional)\n"
                "- **Location or agenda?** (optional)"
            )

    elif hint_tool == "send_email":
        if "@" not in msg and not re.search(r"\bto\s+\w", msg, re.IGNORECASE):
            return "Who should I send the email to? (name or email address)"

    elif hint_tool == "send_reply":
        body = re.sub(
            r"\b(reply|respond|write back|reply back)\s+(to\s+)?[\w@.\-]+\b",
            "", msg, flags=re.IGNORECASE,
        ).strip(" .,?!")
        if len(body) < 5:
            return "What would you like to say in the reply?"

    return None


# ── Multi-step plan detection ────────────────────────────────────────────────

# Intent patterns: (regex, action label)
_INTENT_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:send|write|compose|draft)\s+(?:an?\s+)?(?:email|mail)\b", re.I),
     "send an email"),
    (re.compile(r"\b(?:reply|respond)\s+(?:to)?\b", re.I),
     "reply to email"),
    (re.compile(r"\b(?:schedule|create|add|book|set up)\s+(?:a\s+)?(?:meeting|event|appointment|reminder)\b", re.I),
     "create a calendar event"),
    (re.compile(r"\b(?:search|look up|find|google|check)\s+(?:the\s+)?(?:web|online|internet|news|weather|price)\b", re.I),
     "search the web"),
    (re.compile(r"\b(?:search|find|look for)\s+(?:an?\s+)?(?:email|mail)\b", re.I),
     "search emails"),
    (re.compile(r"\b(?:read|show|get|check|list)\s+(?:my\s+)?(?:emails?|inbox|unread)\b", re.I),
     "read emails"),
    (re.compile(r"\b(?:read|show|get|check|list)\s+(?:my\s+)?(?:calendar|events?|meetings?|schedule)\b", re.I),
     "check calendar"),
    (re.compile(r"\b(?:delete|remove|cancel)\s+(?:the\s+)?(?:event|meeting|appointment)\b", re.I),
     "delete an event"),
    (re.compile(r"\b(?:update|reschedule|change|modify)\s+(?:the\s+)?(?:event|meeting|appointment)\b", re.I),
     "update an event"),
    (re.compile(r"\b(?:create|make|new)\s+(?:a\s+)?(?:doc|document)\b", re.I),
     "create a document"),
    (re.compile(r"\b(?:create|make|new)\s+(?:a\s+)?(?:spreadsheet|sheet)\b", re.I),
     "create a spreadsheet"),
    (re.compile(r"\b(?:share|give access)\b", re.I),
     "share a file"),
    (re.compile(r"\b(?:trash|delete)\s+(?:the\s+)?(?:email|mail)\b", re.I),
     "trash email"),
]

# Conjunctions that separate steps
_STEP_SPLIT = re.compile(
    r"\b(?:and\s+(?:then\s+)?(?:also\s+)?|then\s+|also\s+|after\s+that\s+|plus\s+|additionally\s+)",
    re.I,
)


def detect_multi_step(message: str) -> list[str] | None:
    """
    Detect if a message contains multiple distinct tool intents.
    Returns a list of step descriptions if multi-step, or None if single-step.
    """
    # Split on conjunctions
    segments = _STEP_SPLIT.split(message)
    if len(segments) < 2:
        return None

    steps: list[str] = []
    seen_actions: set[str] = set()

    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        for pattern, action in _INTENT_PATTERNS:
            if pattern.search(segment):
                if action not in seen_actions:
                    steps.append(f"{action}: {segment.strip(' .,;')}")
                    seen_actions.add(action)
                break

    # Only treat as multi-step if we found >= 2 distinct intents
    if len(steps) >= 2:
        return steps
    return None


def build_plan_directive(steps: list[str]) -> str:
    """Build a plan instruction to inject into the user message."""
    plan_lines = "\n".join(f"  Step {i+1}. {step}" for i, step in enumerate(steps))
    return (
        f"\n\n[MULTI-STEP PLAN — execute each step in order, one tool call at a time]\n"
        f"{plan_lines}\n"
        f"[Complete step 1 first, then proceed to step 2, etc. "
        f"Report results after all steps are done.]"
    )
