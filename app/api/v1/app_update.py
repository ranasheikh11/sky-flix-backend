from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.meta import AppVersionResponse

router = APIRouter(prefix="/app", tags=["App Updates"])


@router.get("/version", response_model=AppVersionResponse)
async def get_app_version():
    """Return latest Android APK metadata for website direct-download self-updater."""
    settings = get_settings()
    return AppVersionResponse(
        latest_version=settings.latest_app_version,
        latest_version_code=settings.latest_app_version_code,
        min_supported_version_code=settings.min_supported_version_code,
        download_url=settings.apk_download_url,
        sha256=settings.apk_sha256,
        changelog=settings.apk_changelog,
    )
