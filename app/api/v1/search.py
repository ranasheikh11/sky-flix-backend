import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.config import get_settings
from app.core.redis import CacheManager
from app.schemas.search import SearchResponse
from app.services.extractor_service import search_media_async
from app.services.url_normalizer import url_cache_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/search", tags=["Search"])


@router.get("", response_model=SearchResponse)
async def search_media(
    request: Request,
    q: str = Query(..., min_length=1, max_length=200, description="Search query"),
    source: Literal["youtube", "soundcloud"] = Query(default="youtube"),
    limit: int = Query(default=15, ge=1, le=30),
):
    """Search videos or audio across supported platforms with short-TTL caching."""
    cache: CacheManager = request.app.state.cache
    settings = get_settings()
    clean_q = q.strip()
    cache_key = url_cache_key(f"{source}:{limit}:{clean_q.lower()}", prefix="search")

    cached = await cache.get_json(cache_key)
    if cached:
        return SearchResponse(**cached)

    try:
        items = await search_media_async(clean_q, source=source, limit=limit)
        payload = {
            "query": clean_q,
            "source": source,
            "count": len(items),
            "results": items,
        }
        await cache.set_json(cache_key, payload, ttl_seconds=600)
        return SearchResponse(**payload)
    except Exception as exc:
        logger.warning("Search failed for '%s': %s", clean_q, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Search failed: {exc}",
        )
