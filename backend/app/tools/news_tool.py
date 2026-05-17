"""
News Tool
━━━━━━━━━
Fetches latest news articles using DuckDuckGo News search.
Returns formatted, deduplicated news cards grouped by topic.
"""
import re
from datetime import datetime
from urllib.parse import urlparse
from ddgs import DDGS


def _extract_domain(url: str) -> str:
    try:
        host = urlparse(url).netloc
        return host.replace("www.", "")
    except Exception:
        return url


def _dedupe(results: list[dict], max_per_domain: int = 2) -> list[dict]:
    seen: dict[str, int] = {}
    out = []
    for r in results:
        domain = _extract_domain(r.get("url", r.get("href", "")))
        if seen.get(domain, 0) < max_per_domain:
            out.append(r)
            seen[domain] = seen.get(domain, 0) + 1
    return out


def _relative_time(date_str: str) -> str:
    """Try to make the date relative (e.g., '2h ago')."""
    if not date_str:
        return ""
    # ddgs news returns dates like "2026-04-08T10:30:00+00:00"
    try:
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        now = datetime.now(dt.tzinfo)
        secs = int((now - dt).total_seconds())
        if secs < 0:
            return ""
        if secs < 3600:
            return f"{secs // 60}m ago"
        if secs < 86400:
            return f"{secs // 3600}h ago"
        if secs < 172800:
            return "Yesterday"
        return f"{secs // 86400}d ago"
    except Exception:
        return date_str[:16] if len(date_str) > 16 else date_str


def fetch_news(topic: str = "", max_results: int = 8) -> str:
    """
    Fetch latest news articles, optionally filtered by topic.
    Returns formatted markdown cards.
    """
    topic = topic.strip()
    max_results = min(max(1, max_results), 15)
    query = topic if topic else "top world news today"

    try:
        with DDGS() as ddgs:
            results = list(ddgs.news(query, max_results=max_results))
    except Exception as e:
        return f"News error: {e}"

    if not results:
        return f"📰 No news found for **'{topic or 'top world news'}'**. Try a different topic."

    results = _dedupe(results)

    lines = [f"📰 **News: {topic or 'Top Global News'}** ({len(results)} articles)\n"]

    for i, r in enumerate(results, 1):
        title = r.get("title", "Untitled").strip()
        body = r.get("body", "").strip()
        url = r.get("url", r.get("href", ""))
        source = r.get("source", _extract_domain(url))
        date = _relative_time(r.get("date", ""))

        if len(body) > 200:
            body = body[:200].rsplit(" ", 1)[0] + "…"

        card = [f"{i}. **{title}**"]
        if source or date:
            meta = f"   📰 {source}" + (f" · {date}" if date else "")
            card.append(meta)
        if body:
            card.append(f"   {body}")
        if url:
            card.append(f"   🔗 {url}")
        lines.append("\n".join(card))

    return "\n\n".join(lines)


def fetch_news_json(topic: str = "", max_results: int = 6) -> list[dict]:
    """
    Fetch news as structured dicts (for dashboard API).
    """
    query = topic.strip() if topic else "top news today"
    max_results = min(max(1, max_results), 15)

    try:
        with DDGS() as ddgs:
            results = list(ddgs.news(query, max_results=max_results))
    except Exception:
        return [{"error": "Failed to fetch news"}]

    if not results:
        return []

    results = _dedupe(results)
    out = []
    for r in results:
        url = r.get("url", r.get("href", ""))
        out.append({
            "title": r.get("title", "Untitled").strip(),
            "body": (r.get("body", "").strip())[:180],
            "source": r.get("source", _extract_domain(url)),
            "url": url,
            "age": _relative_time(r.get("date", "")),
        })
    return out
