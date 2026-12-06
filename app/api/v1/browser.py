import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.redis import CacheManager
from app.schemas.browser import (
    BrowserInspectRequest,
    BrowserInspectResponse,
    DiscoverResponse,
    SearchSuggestResponse,
)
from app.services.browser_service import (
    get_discover_feed_async,
    get_search_suggestions_async,
    inspect_webpage_async,
)
from app.services.url_normalizer import normalize_url, url_cache_key

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Browser & Discover"])


@router.get("/discover", response_model=DiscoverResponse)
async def discover_feed(
    request: Request,
    category: Literal["trending", "music", "gaming", "shorts", "tech"] = Query(default="trending"),
    limit: int = Query(default=15, ge=1, le=30),
    page: int = Query(default=1, ge=1, le=20),
    interests: str | None = Query(default=None, max_length=250, description="Comma-separated user search history"),
    seed: int | None = Query(default=None, description="Session seed to vary feed order on app open"),
):
    """Serve personalized, paginated trending/discover feed for the app home screen."""
    cache: CacheManager = request.app.state.cache
    seed_bucket = (seed % 10) if seed is not None else 0
    cache_key = url_cache_key(
        f"{category}:{limit}:p{page}:{(interests or '').lower()}:{seed_bucket}",
        prefix="discover",
    )

    cached = await cache.get_json(cache_key)
    if cached:
        return DiscoverResponse(**cached)

    try:
        items = await get_discover_feed_async(
            category=category,
            limit=limit,
            interests=interests,
            seed=seed,
            page=page,
        )
        payload = {"category": category, "count": len(items), "items": items}
        await cache.set_json(cache_key, payload, ttl_seconds=900)
        return DiscoverResponse(**payload)
    except Exception as exc:
        logger.warning("Discover feed failed for %s: %s", category, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to load discover feed: {exc}",
        )


@router.get("/search/suggest", response_model=SearchSuggestResponse)
async def search_suggest(
    request: Request,
    q: str = Query(..., min_length=1, max_length=100),
):
    """Fast cached autocomplete suggestions for the in-app search & browser bar."""
    clean_q = q.strip()
    cache: CacheManager = request.app.state.cache
    cache_key = url_cache_key(clean_q.lower(), prefix="suggest")

    cached = await cache.get_json(cache_key)
    if cached:
        return SearchSuggestResponse(**cached)

    suggestions = await get_search_suggestions_async(clean_q)
    payload = {"query": clean_q, "suggestions": suggestions}
    if suggestions:
        await cache.set_json(cache_key, payload, ttl_seconds=600)
    return SearchSuggestResponse(**payload)


@router.post("/browser/inspect", response_model=BrowserInspectResponse)
async def inspect_webpage(payload: BrowserInspectRequest, request: Request):
    """Inspect a generic webpage (HTML5/OpenGraph/m3u8/mpd) using Chrome TLS impersonation."""
    try:
        normalized_url = normalize_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    cache: CacheManager = request.app.state.cache
    cache_key = url_cache_key(normalized_url, prefix="inspect")
    cached = await cache.get_json(cache_key)
    if cached:
        return BrowserInspectResponse(**cached)

    try:
        result = await inspect_webpage_async(normalized_url)
        await cache.set_json(cache_key, result, ttl_seconds=900)
        return BrowserInspectResponse(**result)
    except Exception as exc:
        logger.warning("Webpage inspect failed for %s: %s", normalized_url, exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not inspect webpage: {exc}",
        )
