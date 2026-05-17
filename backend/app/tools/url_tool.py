"""
URL Fetch Tool
━━━━━━━━━━━━━━
Features:
  · Fetches and extracts readable text from any URL
  · Strips nav, footer, header, script, and style elements
  · Prefers <article> or <main> content over full <body>
  · Extracts page title
  · Configurable character limit with clean truncation
  · Summarize mode for longer extraction
"""
import httpx
from bs4 import BeautifulSoup

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_STRIP_TAGS = ("script", "style", "nav", "footer", "header", "aside", "noscript")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _extract_text(soup: BeautifulSoup, max_chars: int) -> tuple[str, str]:
    """
    Extract page title and main text content from parsed HTML.
    Returns (title, text).
    """
    # Page title
    title = ""
    title_tag = soup.find("title")
    if title_tag and title_tag.string:
        title = title_tag.string.strip()

    # Remove noisy elements
    for tag_name in _STRIP_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    # Prefer <article>, then <main>, then <body>
    content_node = (
        soup.find("article")
        or soup.find("main")
        or soup.find("body")
    )

    if not content_node:
        return title, ""

    # Get text with newline separators, collapse whitespace
    raw = content_node.get_text(separator="\n", strip=True)
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    text = "\n".join(lines)

    # Truncate at a word boundary
    if len(text) > max_chars:
        text = text[:max_chars].rsplit(" ", 1)[0] + "..."

    return title, text


# ── Public functions ──────────────────────────────────────────────────────────

def fetch_url(url: str, max_chars: int = 5000) -> str:
    """
    Fetch a URL and extract its readable text content.
    Returns a formatted string with the page title, URL, and extracted text.
    """
    try:
        with httpx.Client(timeout=15, follow_redirects=True, headers=_HEADERS) as client:
            resp = client.get(url)
            resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        title, text = _extract_text(soup, max_chars)

        if not text:
            return f"URL fetch error: no readable text found at {url}"

        parts = []
        if title:
            parts.append(f"**{title}**")
        parts.append(f"Source: {url}")
        parts.append("")
        parts.append(text)

        return "\n".join(parts)

    except httpx.HTTPStatusError as e:
        return f"URL fetch error: HTTP {e.response.status_code} for {url}"
    except httpx.TimeoutException:
        return f"URL fetch error: request timed out for {url}"
    except Exception as e:
        return f"URL fetch error: {e}"


def summarize_url(url: str) -> str:
    """
    Fetch a URL with a larger character limit for summarization.
    The LLM will receive the extracted content and produce a summary.
    """
    return fetch_url(url, max_chars=8000)
