import logging
from typing import Any

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.redis import CacheManager
from app.services.extractor_service import extract_media_async
from app.services.url_normalizer import url_cache_key

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    cache = CacheManager(settings.redis_url)
    await cache.connect()
    ctx["cache"] = cache
    ctx["settings"] = settings


async def shutdown(ctx: dict[str, Any]) -> None:
    cache: CacheManager | None = ctx.get("cache")
    if cache:
        await cache.close()


async def extract_media_task(ctx: dict[str, Any], normalized_url: str) -> dict[str, Any]:
    """ARQ background task to extract media metadata and cache it in Redis."""
    cache: CacheManager = ctx["cache"]
    settings = ctx["settings"]
    cache_key = url_cache_key(normalized_url)

    cached = await cache.get_json(cache_key)
    if cached:
        return cached

    try:
        result = await extract_media_async(normalized_url)
    except Exception as exc:
        raise RuntimeError(str(exc)) from None
    await cache.set_json(cache_key, result, ttl_seconds=settings.cache_ttl_seconds)
    logger.info("Worker extracted and cached %s", normalized_url)
    return result


class WorkerSettings:
    """ARQ worker entrypoint: `arq app.workers.arq_worker.WorkerSettings`."""

    functions = [extract_media_task]
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 20
    job_timeout = 35
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
