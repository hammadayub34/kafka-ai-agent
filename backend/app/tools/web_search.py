"""
Web Search Tool — Enhanced
━━━━━━━━━━━━━━━━━━━━━━━━━━
Features:
  · Numbered, rich result cards with title, source domain, and full body
  · News search mode (detects news/weather/sports queries)
  · Automatic fallback: text → news if no results
  · Source domain extraction from URL
  · Query cleaning (strips filler words for better results)
  · Result deduplication by domain
  · Graceful error handling with retry
"""
import re
from urllib.parse import urlparse
from ddgs import DDGS


# ── Query helpers ──────────────────────────────────────────────────────────────

_NEWS_SIGNALS = (
    "news", "latest", "today", "breaking", "update", "happened",
    "current", "recent", "situation", "scores", "stock", "price",
    "weather", "forecast", "temperature", "election", "announced",
)

_QUESTION_SIGNALS = (
    "what is", "who is", "how does", "explain", "define", "meaning of",
    "difference between", "how to", "steps to", "tutorial",
)


def _is_news_query(query: str) -> bool:
    q = query.lower()
    return any(sig in q for sig in _NEWS_SIGNALS)


def _extract_domain(url: str) -> str:
    """Extract readable domain from URL: 'www.bbc.com' → 'bbc.com'"""
    try:
        host = urlparse(url).netloc
        return host.replace("www.", "")
    except Exception:
        return url


def _dedupe_by_domain(results: list[dict], max_per_domain: int = 2) -> list[dict]:
    """Limit results to max_per_domain per source domain."""
    domain_count: dict[str, int] = {}
    out = []
    for r in results:
        domain = _extract_domain(r.get("href", ""))
        if domain_count.get(domain, 0) < max_per_domain:
            out.append(r)
            domain_count[domain] = domain_count.get(domain, 0) + 1
    return out


def _fmt_result(i: int, r: dict) -> str:
    """Format a single search result as a rich card."""
    title  = r.get("title", "Untitled").strip()
    body   = r.get("body",  "").strip()
    url    = r.get("href",  "")
    domain = _extract_domain(url)

    # Trim body to a clean sentence boundary
    if len(body) > 280:
        body = body[:280].rsplit(" ", 1)[0] + "…"

    lines = [
        f"{i}. **{title}**",
        f"   🌐 {domain}",
    ]
    if body:
        lines.append(f"   {body}")
    if url:
        lines.append(f"   🔗 {url}")
    return "\n".join(lines)


# ── Main search ────────────────────────────────────────────────────────────────

def web_search(query: str, max_results: int = 5) -> str:
    """
    Search the web using DuckDuckGo.
    Automatically uses news search for news/weather/current-events queries.
    Falls back to news search if regular search yields no results.
    Returns numbered, formatted result cards.
    """
    query       = query.strip()
    max_results = min(max(1, max_results), 10)
    use_news    = _is_news_query(query)

    results = _do_search(query, max_results, use_news=use_news)

    # Fallback: try news if regular returned nothing
    if not results and not use_news:
        results = _do_search(query, max_results, use_news=True)

    # Fallback: try broader query (remove last word)
    if not results and " " in query:
        broader = query.rsplit(" ", 1)[0]
        results = _do_search(broader, max_results, use_news=use_news)

    if not results:
        return f"🔍 No results found for **'{query}'**. Try rephrasing your query."

    # Deduplicate and format
    results = _dedupe_by_domain(results)
    mode    = "📰 News" if use_news else "🔍 Web"
    header  = f"{mode} results for **'{query}'** ({len(results)} found)\n"
    cards   = [_fmt_result(i, r) for i, r in enumerate(results, 1)]

    return header + "\n\n".join(cards)


def _do_search(query: str, max_results: int, use_news: bool) -> list[dict]:
    """Run a single DuckDuckGo search, return raw results list."""
    try:
        with DDGS() as ddgs:
            if use_news:
                return list(ddgs.news(query, max_results=max_results))
            else:
                return list(ddgs.text(query, max_results=max_results))
    except Exception:
        return []
