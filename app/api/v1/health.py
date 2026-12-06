import yt_dlp.version
from fastapi import APIRouter, Request

from app.core.config import get_settings
from app.schemas.meta import HealthResponse

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse)
async def health_check(request: Request):
    """Health check endpoint for Docker/VPS load balancers."""
    settings = get_settings()
    cache = getattr(request.app.state, "cache", None)
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        redis_connected=bool(cache and cache.is_redis_connected),
        ytdlp_version=yt_dlp.version.__version__,
    )
