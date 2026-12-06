from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VidMate-Backend"
    app_env: str = "development"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # Redis & Caching
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 1800
    lock_ttl_seconds: int = 20

    # Rate Limiting
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60

    # Extraction & yt-dlp
    extraction_timeout_seconds: int = 25
    inline_wait_timeout_seconds: float = 8.0
    ytdlp_impersonate: str = "chrome"
    ytdlp_impersonate_fallbacks: str = "chrome,edge,safari"
    ytdlp_proxy: str = ""
    ytdlp_proxy_pool: str = ""  # Comma-separated list of proxies for rotation
    playlist_max_items: int = 30

    # Direct APK Self-Updater
    latest_app_version: str = "1.0.0"
    latest_app_version_code: int = 1
    min_supported_version_code: int = 1
    apk_download_url: str = "https://example.com/downloads/app-release.apk"
    apk_sha256: str = ""
    apk_changelog: str = "Initial release with multi-threaded downloader and Media3 player."


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
