import json
import queue
import threading
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.auth import get_current_user
from app.core.constants import (
    CONFIRM_TIMEOUT_SEC,
    MAX_MESSAGE_CHARS,
    MAX_UPLOAD_BYTES,
    SSE_DONE_SENTINEL,
)
from app.core.file_handler import process_upload
from app.core.usage import check_and_increment_message
from app.core.user_context import set_current_user, clear_current_user
from app.services.agent import chat

router = APIRouter(tags=["chat"])
limiter = Limiter(key_func=get_remote_address)

# ── Per-user write-confirmation bridge ──────────────────────────────────────
# Each user gets their own Event + result dict. Keyed by user_id string.
_user_confirms: dict[str, dict] = {}
_confirms_lock = threading.Lock()


def _get_confirm_state(user_id: str) -> dict:
    with _confirms_lock:
        if user_id not in _user_confirms:
            _user_confirms[user_id] = {
                "event": threading.Event(),
                "result": None,
            }
        return _user_confirms[user_id]


def _cleanup_confirm_state(user_id: str) -> None:
    with _confirms_lock:
        _user_confirms.pop(user_id, None)


class ConfirmRequest(BaseModel):
    approved: bool


@router.post("/chat/confirm")
async def chat_confirm(body: ConfirmRequest, user: dict = Depends(get_current_user)):
    """Frontend sends user's approve/deny decision here."""
    user_id = str(user["_id"])
    state = _get_confirm_state(user_id)
    state["result"] = body.approved
    state["event"].set()
    return {"ok": True}


@router.post("/chat/stream")
@limiter.limit("10/minute")
async def chat_stream(
    request: Request,
    message: str = Form(...),
    file: Optional[UploadFile] = File(None),
    user: dict = Depends(get_current_user),
):
    """
    Stream an agent response as Server-Sent Events (SSE).

    Event types:
      token       — partial LLM text token
      tool_call   — tool being invoked (name + args)
      tool_result — raw tool output
      info        — status / progress message
      error       — error description
      confirm     — write-op confirmation request
      [DONE]      — stream finished sentinel
    """
    if not message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    if len(message) > MAX_MESSAGE_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Message too long (max {MAX_MESSAGE_CHARS:,} characters).",
        )

    # Atomically check & increment the daily message counter (raises 429 on limit).
    await check_and_increment_message(user)

    attachment = None
    if file and file.filename:
        data = await file.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File too large (max 10 MB).")
        attachment = process_upload(file.filename, data)

    user_id = str(user["_id"])
    event_q: queue.Queue = queue.Queue()

    def on_token(token: str) -> None:
        event_q.put({"type": "token", "content": token})

    def on_event(event_type: str, content: str) -> None:
        event_q.put({"type": event_type, "content": content})

    def confirm_fn(action_description: str) -> bool | None:
        """Send confirm event to frontend, block until user responds.

        Returns True (approved), False (declined), or None (timed out — the
        agent should surface this distinction so the user knows the action
        was skipped because they didn't respond, not because they said no.
        """
        state = _get_confirm_state(user_id)
        state["event"].clear()
        state["result"] = None  # sentinel: untouched
        event_q.put({
            "type":    "confirm",
            "content": action_description,
            "timeout": CONFIRM_TIMEOUT_SEC,
        })
        if not state["event"].wait(timeout=CONFIRM_TIMEOUT_SEC):
            # User never responded.
            event_q.put({
                "type":    "info",
                "content": "Confirmation timed out — action was skipped.",
            })
            return None
        return bool(state["result"])

    def run() -> None:
        try:
            try:
                set_current_user(user)
            except Exception as setup_exc:
                event_q.put({
                    "type":    "error",
                    "content": f"Failed to start agent: {setup_exc}",
                })
                return
            try:
                chat(
                    message,
                    user_id=user_id,
                    verbose=False,
                    confirm_fn=confirm_fn,
                    on_token=on_token,
                    on_event=on_event,
                    attachment=attachment,
                )
            except Exception as exc:
                import traceback
                from app.core.logger import log as _log
                _log._log(40, "agent_crash", {  # 40 = ERROR
                    "error": str(exc),
                    "traceback": traceback.format_exc()[-1500:],
                })
                event_q.put({
                    "type":    "error",
                    "content": f"Agent error: {exc}",
                })
        finally:
            try:
                clear_current_user()
            finally:
                _cleanup_confirm_state(user_id)
                event_q.put(None)  # sentinel — always emitted

    threading.Thread(target=run, daemon=True).start()

    def generate():
        while True:
            item = event_q.get()
            if item is None:
                yield f"data: {SSE_DONE_SENTINEL}\n\n"
                break
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
