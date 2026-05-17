"""
LLM interface — Ollama HTTP with connection pooling, retry, and think-tag stripping.
"""
import json
import re
import time

import httpx

from app.core.config import settings
from app.core.constants import (
    LLM_NUM_CTX,
    LLM_NUM_PREDICT,
    LLM_RETRIES,
    LLM_TEMP_TEXT,
    LLM_TEMP_TOOL,
    LLM_TIMEOUT_SEC,
)
from app.core.logger import log, timed

OLLAMA_URL   = settings.ollama_url
MODEL        = settings.ollama_model
_LLM_TIMEOUT = LLM_TIMEOUT_SEC
_LLM_RETRIES = LLM_RETRIES

# 27b model tuning lives in constants.py so it can be tuned without code dives.
_LLM_PARAMS_TOOL = {"temperature": LLM_TEMP_TOOL, "top_p": 0.9,  "num_predict": LLM_NUM_PREDICT, "num_ctx": LLM_NUM_CTX}
_LLM_PARAMS_TEXT = {"temperature": LLM_TEMP_TEXT, "top_p": 0.95, "num_predict": LLM_NUM_PREDICT, "num_ctx": LLM_NUM_CTX}

# Connection-pooled HTTP client (reused across calls)
_http_client = httpx.Client(timeout=httpx.Timeout(_LLM_TIMEOUT, connect=10.0))


def _call_llm(
    messages: list,
    use_tools: bool = True,
    tools: list | None = None,
    timeout: float | None = None,
) -> dict:
    """
    Call Ollama with retry on transient network errors.
    Strips <think>...</think> blocks from all responses.

    Parameters:
        messages:  Chat messages list.
        use_tools: Whether to include tool definitions in the request.
        tools:     The TOOLS schema list (required when use_tools=True).
        timeout:   Per-call override (seconds). Use a shorter timeout for
                   robustness-layer helper calls (arg extraction etc.) so a
                   hung Ollama doesn't block the agent thread for 5 minutes.
    """
    params  = _LLM_PARAMS_TOOL if use_tools else _LLM_PARAMS_TEXT
    payload = {
        "model":    MODEL,
        "messages": messages,
        "stream":   False,
        "think":    False,
        "options":  params,
    }
    if use_tools and tools:
        payload["tools"] = tools

    log.llm_call(use_tools=use_tools, message_count=len(messages))
    start = time.perf_counter()

    request_timeout = (
        httpx.Timeout(timeout, connect=10.0) if timeout is not None else None
    )

    for attempt in range(_LLM_RETRIES):
        try:
            resp = _http_client.post(
                OLLAMA_URL,
                json=payload,
                timeout=request_timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            break
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            if attempt == _LLM_RETRIES - 1:
                log.llm_error(str(e))
                return {"content": f"LLM unavailable: {e}", "tool_calls": []}
            time.sleep(1.5 * (attempt + 1))

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    msg     = data.get("message", {})
    content = re.sub(r"<think>[\s\S]*?</think>", "", msg.get("content", ""), flags=re.IGNORECASE).strip()
    msg["content"] = content

    log.llm_response(
        has_tool_calls=bool(msg.get("tool_calls")),
        content_len=len(content),
        elapsed_ms=elapsed_ms,
    )
    return msg
