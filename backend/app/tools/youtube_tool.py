"""YouTube video search tool using DuckDuckGo video search.

Searches for YouTube videos via the ddgs library, avoiding the need
for a YouTube Data API key. Results are filtered to youtube.com.
"""

from ddgs import DDGS


def youtube_search(query: str, max_results: int = 5) -> str:
    """Search for YouTube videos using DuckDuckGo video search.

    Args:
        query: The search query for finding YouTube videos.
        max_results: Maximum number of results to return (default 5, max 20).

    Returns:
        A formatted string of numbered video results, or an error message.
    """
    try:
        max_results = max(1, min(int(max_results), 20))

        with DDGS() as ddgs:
            results = list(ddgs.videos(
                query + " site:youtube.com",
                max_results=max_results,
            ))

        if not results:
            return "No YouTube videos found for that query."

        lines = []
        for i, video in enumerate(results, 1):
            title = video.get("title", "Unknown title")
            channel = video.get("publisher", video.get("uploader", "Unknown channel"))
            duration = video.get("duration", "Unknown duration")
            url = video.get("content", video.get("url", "No URL"))
            description = video.get("description", "No description")

            # Trim long descriptions
            if len(description) > 200:
                description = description[:200].rstrip() + "..."

            lines.append(
                f"{i}. {title}\n"
                f"   Channel: {channel}\n"
                f"   Duration: {duration}\n"
                f"   URL: {url}\n"
                f"   {description}"
            )

        return "\n\n".join(lines)

    except Exception as e:
        return f"YouTube search failed: {str(e)}"
