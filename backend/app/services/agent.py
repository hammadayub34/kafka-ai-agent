"""
AI Agent — Orchestrator

Architecture:
  chat()              -> entry point: pre-flight -> resolve dates -> run_agent()
  run_agent()         -> ReAct loop: LLM -> tool_calls -> execute -> repeat -> answer
  _guarded_execute()  -> confirms write ops, then executes, validates result

Robustness layers (escalation order):
  0. Pre-flight clarification  -- deterministic missing-info detection (no LLM)
  1. Date pre-processing       -- resolve "tomorrow/next week/..." to ISO dates
  2. Hint injection            -- directive in user message for small-model routing
  3. Hallucination guard       -- detect fake "I did it" with no tool call -> force execution
  4. Retry on refusal          -- strengthened directive on first LLM refusal
  5. Text-call parser          -- extract tool call from plain text response
  6. Arg extraction fallback   -- dedicated LLM call to build args when routing fails
  7. Loop guard                -- force answer if same tool called >= 2 times
"""
import json
import time

from app.core.constants import (
    AGENT_MAX_ITER,
    LOOP_GUARD_REPEAT_LIMIT,
    RECENT_CONTEXT_COUNT,
    TOOL_MAX_RETRIES,
    TOOL_RETRY_DELAY_SEC,
)
from app.core.logger import log
from app.services.llm import _call_llm
from app.services.tool_registry import TOOLS, WRITE_TOOLS, execute_tool
from app.services.robustness import (
    _is_hallucinated_action,
    _is_refusal,
    _parse_text_tool_call,
    _extract_args_for_tool,
    _validate_write_args,
    _is_tool_error,
    _compress_result,
)
from app.services.date_resolver import _resolve_dates
from app.services.preflight import (
    _detect_continuation,
    _preflight_clarification,
    detect_multi_step,
    build_plan_directive,
)
from app.tools.memory import get_recent_context, add_exchange, search_memory
from app.tools.prompt_config import build_system_prompt, get_tool_hint


# ── Output helpers ────────────────────────────────────────────────────────────

def _emit(verbose: bool, on_event, event_type: str, content: str) -> None:
    if verbose:
        prefix = {"tool_call": "  ->", "tool_result": "  <-", "info": "  ."}.get(event_type, "  ")
        print(f"{prefix} {content}")
    if on_event:
        on_event(event_type, content)


def _stream(on_token, text: str) -> None:
    if on_token:
        for ch in text:
            on_token(ch)


# ── Retryable error detection ────────────────────────────────────────────────

_RETRYABLE_PATTERNS = [
    "timeout", "timed out", "connection reset", "connection refused",
    "429", "rate limit", "too many requests",
    "503", "service unavailable", "temporarily unavailable",
    "502", "bad gateway",
    "token has been expired or revoked", "invalid_grant",
]


def _is_retryable(error_text: str) -> bool:
    low = error_text.lower()
    return any(p in low for p in _RETRYABLE_PATTERNS)


# ── Guarded execute ──────────────────────────────────────────────────────────

_TOOL_MAX_RETRIES = TOOL_MAX_RETRIES
_TOOL_RETRY_DELAY = TOOL_RETRY_DELAY_SEC


def _format_confirm_message(name: str, args: dict) -> str:
    """Build a human-readable confirmation message, with rich preview for emails/calendar/tasks."""
    if name in ("send_email", "send_reply"):
        lines = [f"📧 {name}"]
        if args.get("to"):      lines.append(f"  To: {args['to']}")
        if args.get("subject"): lines.append(f"  Subject: {args['subject']}")
        if args.get("cc"):      lines.append(f"  CC: {args['cc']}")
        if args.get("body"):    lines.append(f"  ───────────\n  {args['body'][:500]}")
        return "\n".join(lines)
    if name in ("create_event", "update_event"):
        lines = [f"📅 {name}"]
        for k, v in args.items():
            if v and k != "add_meet":
                lines.append(f"  {k}: {v}")
        if args.get("add_meet"): lines.append(f"  📹 Google Meet link will be attached")
        return "\n".join(lines)
    if name in ("create_task", "update_task", "complete_task", "delete_task"):
        lines = [f"📋 {name}"]
        if args.get("title"):        lines.append(f"  Title: {args['title']}")
        if args.get("title_search"): lines.append(f"  Task: {args['title_search']}")
        if args.get("due"):          lines.append(f"  Due: {args['due']}")
        if args.get("new_title"):    lines.append(f"  New title: {args['new_title']}")
        if args.get("new_due"):      lines.append(f"  New due: {args['new_due']}")
        if args.get("notes"):        lines.append(f"  Notes: {args['notes'][:200]}")
        if args.get("new_notes"):    lines.append(f"  New notes: {args['new_notes'][:200]}")
        return "\n".join(lines)
    if name == "send_briefing_email":
        lines = [f"📧 Send Morning Briefing"]
        # Show the actual email that will be used (saved > LLM-provided)
        from app.core.user_context import get_current_user_sync
        u = get_current_user_sync()
        display_email = (u.get("briefing_email", "") if u else "") or args.get("to_email", "")
        if display_email: lines.append(f"  To: {display_email}")
        if args.get("news_topic"): lines.append(f"  News topic: {args['news_topic']}")
        else: lines.append(f"  News topic: top global news")
        lines.append(f"  Includes: weather, calendar, emails, tasks, news")
        return "\n".join(lines)
    if name in ("create_routine", "delete_routine"):
        lines = [f"⚡ {name}"]
        if args.get("name"): lines.append(f"  Routine: {args['name']}")
        if args.get("steps_json"): lines.append(f"  Steps: {args['steps_json'][:300]}")
        return "\n".join(lines)
    return f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"


def _guarded_execute(name: str, args: dict, confirm_fn, user_id: str = "") -> str:
    if name in WRITE_TOOLS and confirm_fn:
        confirm_msg = _format_confirm_message(name, args)
        approved = confirm_fn(confirm_msg)
        log.confirmation(name, bool(approved))
        if approved is None:
            return (
                "Action skipped: you didn't respond to the confirmation in time. "
                "Ask again if you'd like to retry."
            )
        if not approved:
            return "Action cancelled by user."

    for attempt in range(_TOOL_MAX_RETRIES + 1):
        log.tool_call(name, args)
        start = time.perf_counter()
        try:
            result = execute_tool(name, args, user_id=user_id)
            elapsed = int((time.perf_counter() - start) * 1000)
            is_err = _is_tool_error(result)

            if is_err and attempt < _TOOL_MAX_RETRIES and _is_retryable(result):
                log.robustness("tool_retry", f"{name} attempt {attempt+1}: {result[:100]}")
                time.sleep(_TOOL_RETRY_DELAY)
                continue

            log.tool_result(name, result[:200], elapsed, is_error=is_err)
            return result
        except Exception as e:
            elapsed = int((time.perf_counter() - start) * 1000)
            err_str = str(e)

            if attempt < _TOOL_MAX_RETRIES and _is_retryable(err_str):
                log.robustness("tool_retry", f"{name} attempt {attempt+1}: {err_str[:100]}")
                time.sleep(_TOOL_RETRY_DELAY)
                continue

            err_msg = f"Tool '{name}' error: {e}"
            log.tool_result(name, err_msg, elapsed, is_error=True)
            return err_msg

    # Should not reach here, but safety fallback
    return f"Tool '{name}' failed after retries."


# ── Agent loop ───────────────────────────────────────────────────────────────

def run_agent(
    messages:        list,
    verbose:         bool,
    confirm_fn,
    on_token,
    on_event,
    hint:            str,
    hint_tool:       str,
    resolved_message: str,
    user_id:         str = "",
) -> str:
    """
    ReAct loop with full robustness stack.
    resolved_message: the date-pre-processed user message (used in fallbacks).
    """
    retried            = False
    original_last      = messages[-1]["content"]
    tool_call_counts:  dict[str, int] = {}
    tools_called_ever: set[str]       = set()

    for _ in range(AGENT_MAX_ITER):
        msg        = _call_llm(messages, tools=TOOLS)
        tool_calls = msg.get("tool_calls") or []
        content    = msg.get("content", "")

        # ── No structured tool calls ─────────────────────────────────────────
        if not tool_calls:

            # A -- Hallucination guard: model claimed it did something without calling a tool
            if hint_tool in WRITE_TOOLS and _is_hallucinated_action(content, tools_called_ever):
                log.robustness("hallucination_guard", f"forcing {hint_tool}")
                _emit(verbose, on_event, "info",
                      f"hallucination detected -- forcing {hint_tool}")
                args   = _extract_args_for_tool(hint_tool, resolved_message)
                qs     = _validate_write_args(hint_tool, args)
                if qs:
                    clarification = "I need a few more details:\n" + "\n".join(f"- {q}" for q in qs)
                    _stream(on_token, clarification)
                    return clarification
                result = _guarded_execute(hint_tool, args, confirm_fn, user_id=user_id)
                result = _compress_result(result)
                _emit(verbose, on_event, "tool_call",   f"{hint_tool}({args})")
                _emit(verbose, on_event, "tool_result", result.replace("\n", " ")[:140])
                messages.append({"role": "tool", "content": result})
                messages.append({
                    "role": "user",
                    "content": "Confirm what you did using the tool result. Be concise.",
                })
                continue

            # B -- Text tool call: model wrote a tool call as plain text
            if content:
                parsed = _parse_text_tool_call(content)
                if parsed:
                    text_name, text_args = parsed
                    if not text_args:
                        text_args = _extract_args_for_tool(text_name, resolved_message)
                    log.robustness("text_call_parser", f"extracted {text_name}")
                    _emit(verbose, on_event, "info", f"text-call: {text_name}")
                    if text_name in WRITE_TOOLS:
                        qs = _validate_write_args(text_name, text_args)
                        if qs:
                            clarification = "Before I do that:\n" + "\n".join(f"- {q}" for q in qs)
                            _stream(on_token, clarification)
                            return clarification
                    result = _guarded_execute(text_name, text_args, confirm_fn, user_id=user_id)
                    result = _compress_result(result)
                    _emit(verbose, on_event, "tool_call",   f"{text_name}({text_args})")
                    _emit(verbose, on_event, "tool_result", result.replace("\n", " ")[:140])
                    messages.append({"role": "assistant", "content": content})
                    messages.append({"role": "tool",      "content": result})
                    tools_called_ever.add(text_name)
                    tool_call_counts[text_name] = tool_call_counts.get(text_name, 0) + 1
                    continue

            # C -- First refusal -> retry with stronger directive
            if hint and not retried and _is_refusal(content):
                retried = True
                log.robustness("refusal_retry", f"hint_tool={hint_tool}")
                _emit(verbose, on_event, "info", "retry -- model refused, boosting hint")
                messages[-1]["content"] = (
                    f"{original_last}\n\n"
                    f"CRITICAL: {hint} "
                    "You MUST call the tool now. No refusals. No explanations. Call it."
                )
                continue

            # D -- Second refusal -> extract args and call directly
            if hint_tool and retried and _is_refusal(content):
                log.robustness("direct_fallback", f"forcing {hint_tool}")
                _emit(verbose, on_event, "info", f"direct fallback: {hint_tool}")
                args   = _extract_args_for_tool(hint_tool, resolved_message)
                qs     = _validate_write_args(hint_tool, args)
                if qs:
                    clarification = "I need a few more details:\n" + "\n".join(f"- {q}" for q in qs)
                    _stream(on_token, clarification)
                    return clarification
                result = _guarded_execute(hint_tool, args, confirm_fn, user_id=user_id)
                result = _compress_result(result)
                _emit(verbose, on_event, "tool_call",   f"{hint_tool}({args})")
                _emit(verbose, on_event, "tool_result", result.replace("\n", " ")[:140])
                messages.append({"role": "tool", "content": result})
                messages.append({
                    "role":    "user",
                    "content": "Answer the user's original question using the tool result above.",
                })
                continue

            # E -- Genuine final answer (guard against empty-after-think-strip)
            if not content:
                content = "I ran into an issue completing that request. Please try again."
            _stream(on_token, content)
            return content

        # ── Structured tool calls ────────────────────────────────────────────
        messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})

        for tc in tool_calls:
            fn   = tc.get("function", {})
            name = fn.get("name", "")
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    args = {}

            _emit(verbose, on_event, "tool_call",
                  ", ".join(f"{k}={v!r}" for k, v in args.items()) and f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})" or name)

            # Validate write args before executing
            if name in WRITE_TOOLS:
                qs = _validate_write_args(name, args)
                if qs:
                    clarification = "Before I do that, I need:\n" + "\n".join(f"- {q}" for q in qs)
                    _stream(on_token, clarification)
                    return clarification

            result = _guarded_execute(name, args, confirm_fn, user_id=user_id)
            result = _compress_result(result)
            preview = result.replace("\n", " ")[:140]
            _emit(verbose, on_event, "tool_result", preview + ("..." if len(result) > 140 else ""))

            # Surface tool errors with actionable context for the LLM
            if _is_tool_error(result):
                error_guidance = (
                    f"ERROR from {name}: {result}\n"
                    "Tell the user what went wrong in plain language. "
                    "If you can retry with different arguments, do so. "
                    "Otherwise suggest what the user can do."
                )
                messages.append({
                    "role":    "tool",
                    "content": error_guidance,
                })
            else:
                messages.append({"role": "tool", "content": result})

            tools_called_ever.add(name)
            tool_call_counts[name] = tool_call_counts.get(name, 0) + 1
            if tool_call_counts[name] >= LOOP_GUARD_REPEAT_LIMIT:
                messages.append({
                    "role":    "user",
                    "content": (
                        f"You have already called `{name}` {tool_call_counts[name]} "
                        "times this turn. Repeating the same tool with the same or "
                        "near-identical arguments will not produce new information. "
                        "Use the results you already have to answer the user now — "
                        "even if the data is incomplete, summarize what you found "
                        "and tell the user what's missing."
                    ),
                })

    fallback = "I was unable to complete that task. Please try rephrasing."
    _stream(on_token, fallback)
    return fallback


# ── Main entry point ─────────────────────────────────────────────────────────

def chat(
    user_message: str,
    user_id:      str  = "",
    verbose:      bool = False,
    confirm_fn          = None,
    on_token            = None,
    on_event            = None,
    attachment:   dict | None = None,
) -> str:
    """
    Single conversational turn.

    Pipeline:
      1. Detect tool intent (hint routing)
      2. Continuation detection (user answering a clarification)
      3. Pre-resolve relative dates in the message
      4. Pre-flight clarification (missing info check, no LLM)
      5. Build context (system prompt + memory + history)
      6. Run ReAct agent loop
      7. Persist exchange to memory
    """
    chat_start_time = time.perf_counter()

    # 1. Hint routing
    hint, hint_tool = get_tool_hint(user_message)
    log.chat_start(user_message, hint_tool=hint_tool)

    # 2. Continuation: if no hint matched, check if user is answering a clarification
    if not hint_tool:
        recent = get_recent_context(user_id, n=2)
        cont_hint, cont_tool = _detect_continuation(recent)
        if cont_hint:
            hint, hint_tool = cont_hint, cont_tool

    # 3. Resolve relative dates before anything else touches the message
    resolved_message = _resolve_dates(user_message)
    log.date_resolved(user_message, resolved_message)

    # 4. Pre-flight clarification (deterministic, no LLM)
    clarification = _preflight_clarification(hint_tool, resolved_message)
    if clarification:
        log.preflight_clarification(hint_tool, clarification)
        _stream(on_token, clarification)
        add_exchange(user_id, user_message, clarification)
        return clarification

    # 5. Build context
    messages = [{"role": "system", "content": build_system_prompt()}]

    # Pull semantic memory for read ops, AND for write ops whose arguments
    # may depend on previously stated facts ("email my manager", "schedule
    # with the design team"). The hard skip on every WRITE_TOOLS call was
    # too broad — it stripped useful context from common write requests.
    _WRITE_TOOLS_NEEDING_MEMORY = {
        "send_email", "send_reply", "create_event", "update_event",
        "create_task", "update_task",
    }
    needs_memory = (
        hint_tool not in WRITE_TOOLS
        or hint_tool in _WRITE_TOOLS_NEEDING_MEMORY
    )
    if needs_memory:
        past_memory = search_memory(user_id, user_message, n=2)
        if past_memory:
            messages.append({
                "role":    "system",
                "content": (
                    "[Past context -- reference only, do NOT use as tool arguments "
                    "unless the user clearly intended you to use a remembered fact]\n"
                    + past_memory
                ),
            })

    messages.extend(get_recent_context(user_id, n=RECENT_CONTEXT_COUNT))

    # Inject hint + resolved dates into user message
    if hint:
        user_content = f"{resolved_message}\n\n[Instruction: {hint}]"
    else:
        user_content = resolved_message

    # Detect multi-step intents and inject plan directive
    steps = detect_multi_step(user_message)
    if steps:
        log.robustness("multi_step_plan", f"{len(steps)} steps detected")
        _emit(verbose, on_event, "info", f"Multi-step plan: {len(steps)} steps")
        user_content += build_plan_directive(steps)

    user_msg: dict = {"role": "user", "content": user_content}

    # Attach file content to the user message
    if attachment:
        kind = attachment.get("kind")
        name = attachment.get("name", "file")
        if kind == "image":
            user_msg["images"] = [attachment["b64"]]
        elif kind == "text":
            user_msg["content"] = (
                f"[Attached file: {name}]\n"
                f"```\n{attachment['text']}\n```\n\n"
                + user_content
            )
        else:
            user_msg["content"] = f"[Attached file: {name} -- unsupported format]\n\n" + user_content

    messages.append(user_msg)

    # 6. Agent loop
    response = run_agent(
        messages,
        verbose,
        confirm_fn,
        on_token,
        on_event,
        hint=hint,
        hint_tool=hint_tool,
        resolved_message=resolved_message,
        user_id=user_id,
    )

    # 7. Persist
    add_exchange(user_id, user_message, response)
    elapsed_ms = int((time.perf_counter() - chat_start_time) * 1000)
    log.chat_end(user_message, len(response), elapsed_ms)
    return response
