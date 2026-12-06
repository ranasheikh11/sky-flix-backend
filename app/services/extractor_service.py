import asyncio
import logging
import time
from typing import Any, Optional
from urllib.parse import urlparse

import yt_dlp

from app.core.config import get_settings
from app.core.network_pool import is_bot_challenge_error, network_pool
from app.services.format_filter import filter_and_normalize_formats

logger = logging.getLogger(__name__)


def _build_base_ydl_opts(
    impersonate: Optional[str] = None,
    proxy: Optional[str] = None,
) -> dict[str, Any]:
    """Build baseline yt-dlp options with TLS impersonation and optional proxy."""
    settings = get_settings()
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "no_color": True,
        "socket_timeout": 15,
        "retries": 2,
    }

    chosen_proxy = proxy if proxy is not None else network_pool.next_proxy()
    if chosen_proxy:
        opts["proxy"] = chosen_proxy

    chosen_profile = impersonate or settings.ytdlp_impersonate
    if chosen_profile:
        try:
            from yt_dlp.networking.impersonate import ImpersonateTarget

            opts["impersonate"] = ImpersonateTarget.from_str(chosen_profile)
        except Exception as exc:
            logger.debug("ImpersonateTarget unavailable (%s); continuing without it.", exc)

    return opts


def _ensure_cdn_headers(raw_headers: dict[str, str], webpage_url: str) -> dict[str, str]:
    """Ensure Referer, Origin, and User-Agent are present so ExoPlayer/OkHttp don't get 403."""
    headers = dict(raw_headers or {})
    parsed = urlparse(webpage_url)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
    if "User-Agent" not in headers:
        headers["User-Agent"] = (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
        )
    if origin and "Referer" not in headers:
        headers["Referer"] = f"{origin}/"
    if origin and "Origin" not in headers:
        headers["Origin"] = origin
    return headers


def extract_media_sync(url: str) -> dict[str, Any]:
    """Blocking yt-dlp extraction with profile/proxy retry and challenge detection."""
    settings = get_settings()
    profiles = network_pool.get_impersonate_profiles()
    last_exc: Optional[Exception] = None
    info: Optional[dict[str, Any]] = None

    for attempt_idx, profile in enumerate(profiles[:3]):
        proxy = network_pool.next_proxy()
        opts = _build_base_ydl_opts(impersonate=profile, proxy=proxy)
        opts["noplaylist"] = True
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            if info:
                break
        except Exception as exc:
            last_exc = exc
            err_str = str(exc)
            if is_bot_challenge_error(err_str):
                logger.info("Challenge detected for %s; delegating to client WebView.", url)
                return {
                    "status": "failed",
                    "webpage_url": url,
                    "requires_webview": True,
                    "error": "Site requires interactive verification in the in-app browser.",
                    "formats": [],
                    "http_headers": _ensure_cdn_headers({}, url),
                }
            logger.debug(
                "Extraction attempt %d (%s) failed for %s: %s",
                attempt_idx + 1,
                profile,
                url,
                err_str,
            )

    if not info:
        raise ValueError(str(last_exc) if last_exc else "No media information returned by extractor.")

    # If a playlist wrapper is returned for a single URL, take the first entry
    if "entries" in info and info["entries"]:
        info = next((e for e in info["entries"] if e), None)
        if not info:
            raise ValueError("Empty media entry returned.")

    duration = info.get("duration")
    formats = filter_and_normalize_formats(
        info.get("formats") or [],
        duration_sec=duration,
    )

    if not formats and info.get("url"):
        formats = [
            {
                "format_id": str(info.get("format_id", "direct")),
                "type": "progressive",
                "ext": (info.get("ext") or "mp4").lower(),
                "resolution": f"{info['height']}p" if info.get("height") else "direct",
                "height": info.get("height"),
                "fps": info.get("fps"),
                "vcodec": info.get("vcodec"),
                "acodec": info.get("acodec"),
                "abr_kbps": None,
                "filesize_bytes": info.get("filesize") or info.get("filesize_approx"),
                "pair_audio_format_id": None,
                "url": info["url"],
            }
        ]

    webpage_url = info.get("webpage_url") or url
    return {
        "status": "ready",
        "id": str(info.get("id") or ""),
        "platform": str(info.get("extractor_key") or info.get("extractor") or "generic").lower(),
        "title": info.get("title") or "Untitled Media",
        "uploader": info.get("uploader") or info.get("channel"),
        "duration_sec": int(duration) if duration else None,
        "thumbnail": info.get("thumbnail"),
        "webpage_url": webpage_url,
        "expires_at": int(time.time()) + settings.cache_ttl_seconds,
        "http_headers": _ensure_cdn_headers(info.get("http_headers") or {}, webpage_url),
        "formats": formats,
        "requires_webview": False,
    }


def extract_playlist_sync(url: str, max_items: int = 30) -> dict[str, Any]:
    """Blocking fast flat extraction for playlists or channels."""
    opts = _build_base_ydl_opts()
    opts["extract_flat"] = "in_playlist"
    opts["playlistend"] = max_items

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info:
            raise ValueError("No playlist information returned.")

        raw_entries = list(info.get("entries") or [])
        items: list[dict[str, Any]] = []
        for entry in raw_entries[:max_items]:
            if not entry:
                continue
            entry_url = entry.get("url") or entry.get("webpage_url")
            if not entry_url and entry.get("id"):
                entry_url = f"https://www.youtube.com/watch?v={entry['id']}"
            items.append(
                {
                    "id": str(entry.get("id") or ""),
                    "title": entry.get("title") or "Untitled",
                    "url": entry_url or "",
                    "duration_sec": int(entry["duration"]) if entry.get("duration") else None,
                    "thumbnail": (entry.get("thumbnails") or [{}])[-1].get("url")
                    if entry.get("thumbnails")
                    else entry.get("thumbnail"),
                    "uploader": entry.get("uploader") or entry.get("channel"),
                }
            )

        return {
            "id": str(info.get("id") or ""),
            "platform": str(info.get("extractor_key") or "generic").lower(),
            "title": info.get("title") or "Playlist",
            "item_count": len(items),
            "items": items,
        }


def search_media_sync(query: str, source: str = "youtube", limit: int = 15) -> list[dict[str, Any]]:
    """Fast flat search using yt-dlp search prefixes (ytsearch / scsearch)."""
    prefix_map = {
        "youtube": "ytsearch",
        "soundcloud": "scsearch",
    }
    prefix = prefix_map.get(source.lower(), "ytsearch")
    search_expr = f"{prefix}{limit}:{query}"

    opts = _build_base_ydl_opts()
    opts["extract_flat"] = True

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(search_expr, download=False)
        entries = list((info or {}).get("entries") or [])
        results: list[dict[str, Any]] = []
        for entry in entries:
            if not entry:
                continue
            entry_url = entry.get("webpage_url") or entry.get("url")
            if not entry_url and entry.get("id") and prefix == "ytsearch":
                entry_url = f"https://www.youtube.com/watch?v={entry['id']}"
            thumbs = entry.get("thumbnails") or []
            thumb_url = thumbs[-1].get("url") if thumbs else entry.get("thumbnail")
            results.append(
                {
                    "id": str(entry.get("id") or ""),
                    "platform": source.lower(),
                    "title": entry.get("title") or "Untitled",
                    "url": entry_url or "",
                    "duration_sec": int(entry["duration"]) if entry.get("duration") else None,
                    "view_count": entry.get("view_count"),
                    "uploader": entry.get("uploader") or entry.get("channel"),
                    "thumbnail": thumb_url,
                }
            )
        return results


async def extract_media_async(url: str, timeout: Optional[float] = None) -> dict[str, Any]:
    """Run blocking extraction in a worker thread with timeout protection."""
    settings = get_settings()
    effective_timeout = timeout or float(settings.extraction_timeout_seconds)
    return await asyncio.wait_for(asyncio.to_thread(extract_media_sync, url), timeout=effective_timeout)


async def extract_playlist_async(url: str, max_items: int = 30) -> dict[str, Any]:
    settings = get_settings()
    return await asyncio.wait_for(
        asyncio.to_thread(extract_playlist_sync, url, max_items),
        timeout=float(settings.extraction_timeout_seconds),
    )


async def search_media_async(query: str, source: str = "youtube", limit: int = 15) -> list[dict[str, Any]]:
    settings = get_settings()
    return await asyncio.wait_for(
        asyncio.to_thread(search_media_sync, query, source, limit),
        timeout=float(settings.extraction_timeout_seconds),
    )
