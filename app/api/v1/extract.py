import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request, status

from app.core.config import get_settings
from app.core.redis import CacheManager
from app.schemas.extract import ExtractRequest, ExtractResponse, PlaylistRequest, PlaylistResponse
from app.services.extractor_service import extract_media_async, extract_playlist_async
from app.services.url_normalizer import normalize_url, url_cache_key

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/extract", tags=["Extraction"])


@router.post("", response_model=ExtractResponse)
async def extract_media(payload: ExtractRequest, request: Request):
    """Extract media metadata and direct CDN stream formats for a URL."""
    try:
        normalized_url = normalize_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    cache: CacheManager = request.app.state.cache
    settings = get_settings()
    cache_key = url_cache_key(normalized_url)

    # 1. Fast Cache Hit
    cached = await cache.get_json(cache_key)
    if cached:
        return ExtractResponse(**cached)

    # 2. Deduplication Lock
    lock_key = f"lock:{cache_key}"
    acquired = await cache.acquire_lock(lock_key, ttl_seconds=settings.lock_ttl_seconds)

    if not acquired:
        # Another worker/request is extracting this exact URL right now; wait briefly for cache
        for _ in range(10):
            await asyncio.sleep(0.5)
            cached = await cache.get_json(cache_key)
            if cached:
                return ExtractResponse(**cached)

        # If still pending and ARQ pool is available, let caller know or retry
        raise HTTPException(
            status_code=status.HTTP_202_ACCEPTED,
            detail="Extraction in progress, please retry shortly.",
        )

    try:
        # Double-check cache after acquiring lock
        cached = await cache.get_json(cache_key)
        if cached:
            return ExtractResponse(**cached)

        # If ARQ Redis queue is available, enqueue and wait up to inline_wait_timeout_seconds
        arq_pool = getattr(request.app.state, "arq_pool", None)
        if arq_pool is not None:
            job = await arq_pool.enqueue_job("extract_media_task", normalized_url)
            try:
                result = await job.result(timeout=settings.inline_wait_timeout_seconds)
                return ExtractResponse(**result)
            except asyncio.TimeoutError:
                return ExtractResponse(status="pending", task_id=job.job_id)

        # Direct async threadpool execution (local dev or no ARQ pool)
        result = await extract_media_async(normalized_url)
        await cache.set_json(cache_key, result, ttl_seconds=settings.cache_ttl_seconds)
        return ExtractResponse(**result)
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Media extraction timed out.",
        )
    except Exception as exc:
        logger.warning("Extraction failed for %s: %s", normalized_url, exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not extract media: {exc}",
        )
    finally:
        await cache.release_lock(lock_key)


@router.get("/{task_id}", response_model=ExtractResponse)
async def get_extraction_task(task_id: str, request: Request):
    """Poll status of a queued ARQ extraction job."""
    arq_pool = getattr(request.app.state, "arq_pool", None)
    if arq_pool is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task queue is not active in standalone mode.",
        )

    from arq.jobs import Job, JobStatus

    job = Job(task_id, redis=arq_pool)
    job_status = await job.status()

    if job_status == JobStatus.complete:
        try:
            result = await job.result(timeout=1.0)
            return ExtractResponse(**result)
        except Exception as exc:
            return ExtractResponse(status="failed", task_id=task_id, error=str(exc))

    if job_status in {JobStatus.queued, JobStatus.in_progress, JobStatus.deferred}:
        return ExtractResponse(status="pending", task_id=task_id)

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")


@router.post("/playlist", response_model=PlaylistResponse)
async def extract_playlist(payload: PlaylistRequest, request: Request):
    """Extract flat entries from a playlist or channel URL."""
    try:
        normalized_url = normalize_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    cache: CacheManager = request.app.state.cache
    settings = get_settings()
    max_items = min(payload.max_items, settings.playlist_max_items)
    cache_key = url_cache_key(f"{normalized_url}#max={max_items}", prefix="playlist")

    cached = await cache.get_json(cache_key)
    if cached:
        return PlaylistResponse(**cached)

    try:
        result = await extract_playlist_async(normalized_url, max_items=max_items)
        await cache.set_json(cache_key, result, ttl_seconds=settings.cache_ttl_seconds)
        return PlaylistResponse(**result)
    except Exception as exc:
        logger.warning("Playlist extraction failed for %s: %s", normalized_url, exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not extract playlist: {exc}",
        )
