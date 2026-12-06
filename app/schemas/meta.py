from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app_name: str
    redis_connected: bool
    ytdlp_version: str


class AppVersionResponse(BaseModel):
    latest_version: str
    latest_version_code: int
    min_supported_version_code: int
    download_url: str
    sha256: str
    changelog: str
