import asyncio
import html
import logging
import random
import re
from typing import Any, Optional
from urllib.parse import quote_plus, urljoin

import httpx
from curl_cffi import requests as curl_requests

from app.core.config import get_settings
from app.services.extractor_service import search_media_async

logger = logging.getLogger(__name__)

DISCOVER_QUERY_POOLS = {
    "trending": [
        "trending music video 2026",
        "viral videos today",
        "new hit songs 2026",
        "trending entertainment clips",
    ],
    "music": [
        "official music video hits",
        "new hindi bangla english songs 2026",
        "lofi chill beats mix",
    ],
    "gaming": [
        "gaming highlights walkthrough",
        "esports best moments 2026",
        "new pc mobile gameplays",
    ],
    "shorts": [
        "viral short clips",
        "funny trending shorts 2026",
    ],
    "tech": [
        "tech review 2026",
        "latest smartphone gadgets review",
    ],
}

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_OG_TITLE_RE = re.compile(
    r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\'](.*?)["\']', re.IGNORECASE
)
_OG_IMAGE_RE = re.compile(
    r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\'](.*?)["\']', re.IGNORECASE
)
_OG_VIDEO_RE = re.compile(
    r'<meta[^>]+property=["\']og:video(?::secure_url|:url)?["\'][^>]+content=["\'](.*?)["\']',
    re.IGNORECASE,
)
_VIDEO_TAG_RE = re.compile(
    r'<(?:video|source)[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE
)
_STREAM_URL_RE = re.compile(
    r'(https?://[^\s"\'<>\\]+?\.(?:m3u8|mpd|mp4|webm|m4a)(?:\?[^\s"\'<>\\]*)?)',
    re.IGNORECASE,
)


async def get_discover_feed_async(
    category: str = "trending",
    limit: int = 15,
    interests: Optional[str] = None,
    seed: Optional[int] = None,
    page: int = 1,
) -> list[dict[str, Any]]:
    """Fetch personalized, paginated & rotating discovery feed items."""
    rng = random.Random((seed or 0) + page * 31)
    pool = DISCOVER_QUERY_POOLS.get(category.lower(), DISCOVER_QUERY_POOLS["trending"])
    base_query = pool[((seed or 0) + page - 1) % len(pool)]

    interest_terms = [
        t.strip() for t in (interests or "").split(",") if t.strip()
    ][:6]

    # On page > 1, append a fresh modifier or rotate interests so infinite scroll brings new videos
    if interest_terms and category.lower() == "trending":
        chosen_interest = interest_terms[(page - 1) % len(interest_terms)]
        per_query = max(6, limit // 2 + 2)
        res_interest, res_base = await asyncio.gather(
            search_media_async(query=chosen_interest, source="youtube", limit=per_query),
            search_media_async(query=base_query, source="youtube", limit=per_query),
            return_exceptions=True,
        )
        merged: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for batch in (res_interest, res_base):
            if isinstance(batch, list):
                for item in batch:
                    vid = item.get("id") or item.get("url")
                    if vid and vid not in seen_ids:
                        seen_ids.add(vid)
                        merged.append(item)
        rng.shuffle(merged)
        return merged[:limit]

    # Rotate search query modifiers on deeper pages for fresh non-duplicate results
    modifiers = ["", "latest", "full video", "highlights", "popular"]
    mod = modifiers[(page - 1) % len(modifiers)]
    effective_query = f"{base_query} {mod}".strip()
    items = await search_media_async(query=effective_query, source="youtube", limit=limit)
    rng.shuffle(items)
    return items[:limit]


async def get_search_suggestions_async(query: str) -> list[str]:
    """Fetch lightweight autocomplete suggestions for the in-app search/browser bar."""
    url = f"https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q={quote_plus(query)}"
    try:
        async with httpx.AsyncClient(timeout=3.5) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                    return [str(item) for item in data[1][:10]]
    except Exception as exc:
        logger.debug("Autocomplete fetch failed for '%s': %s", query, exc)
    return []


def _classify_stream(url: str) -> str:
    lower = url.lower()
    if ".m3u8" in lower:
        return "hls"
    if ".mpd" in lower:
        return "dash"
    if ".m4a" in lower or ".mp3" in lower:
        return "audio"
    if ".mp4" in lower or ".webm" in lower:
        return "mp4"
    return "unknown"


def _inspect_webpage_sync(url: str) -> dict[str, Any]:
    """Fetch a generic webpage using Chrome TLS impersonation and scan for embedded streams."""
    settings = get_settings()
    kwargs: dict[str, Any] = {
        "impersonate": settings.ytdlp_impersonate or "chrome",
        "timeout": 12,
        "allow_redirects": True,
    }
    if settings.ytdlp_proxy:
        kwargs["proxies"] = {"http": settings.ytdlp_proxy, "https": settings.ytdlp_proxy}

    resp = curl_requests.get(url, **kwargs)
    resp.raise_for_status()
    body = resp.text

    og_title = _OG_TITLE_RE.search(body)
    tag_title = _TITLE_RE.search(body)
    title = html.unescape((og_title or tag_title).group(1)).strip() if (og_title or tag_title) else None

    og_img = _OG_IMAGE_RE.search(body)
    thumbnail = urljoin(url, html.unescape(og_img.group(1))) if og_img else None

    streams: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    def add_stream(raw_u: str, source: str) -> None:
        resolved = urljoin(url, html.unescape(raw_u.strip()))
        if not resolved.startswith(("http://", "https://")) or resolved in seen_urls:
            return
        seen_urls.add(resolved)
        streams.append(
            {
                "url": resolved,
                "stream_type": _classify_stream(resolved),
                "source": source,
            }
        )

    for m in _OG_VIDEO_RE.finditer(body):
        add_stream(m.group(1), "og_video")
    for m in _VIDEO_TAG_RE.finditer(body):
        add_stream(m.group(1), "html_tag")
    for m in _STREAM_URL_RE.finditer(body):
        add_stream(m.group(1), "script_regex")

    return {
        "url": str(resp.url or url),
        "title": title,
        "thumbnail": thumbnail,
        "streams": streams[:25],
    }


async def inspect_webpage_async(url: str) -> dict[str, Any]:
    return await asyncio.wait_for(asyncio.to_thread(_inspect_webpage_sync, url), timeout=15.0)
