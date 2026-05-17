"""
Handles uploaded files — converts to a format the LLM can consume.
  image/*  → base64-encoded string (passed in Ollama's `images` field)
  text/*   → decoded UTF-8 string  (prepended to the user message)
  pdf      → text extraction via pypdf (optional dep)
"""
import base64
from pathlib import Path

IMAGE_EXTS: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

TEXT_EXTS: set[str] = {
    ".txt", ".md", ".csv", ".json", ".yaml", ".yml",
    ".py", ".js", ".ts", ".jsx", ".tsx",
    ".html", ".css", ".xml", ".sh", ".env", ".log", ".toml", ".ini",
}

MAX_TEXT_CHARS = 20_000   # truncate very large text files


def process_upload(filename: str, data: bytes) -> dict:
    """
    Returns one of:
      {"kind": "image", "name": str, "b64": str}
      {"kind": "text",  "name": str, "text": str}
      {"kind": "unsupported", "name": str}
    """
    ext = Path(filename).suffix.lower()

    if ext in IMAGE_EXTS:
        b64 = base64.b64encode(data).decode()
        return {"kind": "image", "name": filename, "b64": b64}

    if ext == ".pdf":
        text = _extract_pdf(data)
        if text is not None:
            return {"kind": "text", "name": filename, "text": _truncate(text)}
        return {"kind": "unsupported", "name": filename}

    if ext in TEXT_EXTS:
        text, lossy = _decode(data)
        out = _truncate(text)
        if lossy:
            out = "[Note: some characters could not be decoded as UTF-8 and were replaced]\n\n" + out
        return {"kind": "text", "name": filename, "text": out}

    # Try decoding unknown extensions strictly — silent replacement on an
    # unknown-type file is worse than telling the user we couldn't read it.
    try:
        text = data.decode("utf-8", errors="strict")
        return {"kind": "text", "name": filename, "text": _truncate(text)}
    except UnicodeDecodeError:
        return {"kind": "unsupported", "name": filename}


def _decode(data: bytes) -> tuple[str, bool]:
    """Decode bytes as UTF-8, returning (text, was_lossy).

    `was_lossy` is True if any byte had to be replaced with U+FFFD — the
    caller decides whether to warn the user. Latin-1 fallback was removed
    because UTF-8 with errors="replace" already never raises.
    """
    text = data.decode("utf-8", errors="replace")
    lossy = "�" in text
    return text, lossy


def _truncate(text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + f"\n\n[... truncated at {MAX_TEXT_CHARS} characters]"
    return text


def _extract_pdf(data: bytes) -> str | None:
    try:
        import io
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except ImportError:
        return None
