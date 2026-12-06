from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.rate_limit import RateLimitMiddleware
from app.core.redis import CacheManager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.debug)

    cache = CacheManager(settings.redis_url)
    await cache.connect()
    app.state.cache = cache
    app.state.arq_pool = None

    # Initialize ARQ pool only when Redis is actually reachable
    if cache.is_redis_connected:
        try:
            from arq import create_pool
            from arq.connections import RedisSettings

            app.state.arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            logger.info("ARQ Redis worker pool initialized.")
        except Exception as exc:
            logger.warning("ARQ pool init skipped (%s); using inline threadpool.", exc)

    yield

    if app.state.arq_pool is not None:
        await app.state.arq_pool.aclose()
    await cache.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        default_response_class=ORJSONResponse,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware)
    app.include_router(api_router)
    return app


app = create_app()
