import itertools
import threading
from typing import Optional

from app.core.config import get_settings


class NetworkPool:
    """Thread-safe round-robin proxy & browser impersonation profile selector."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proxy_cycle = None
        self._last_proxy_cfg: Optional[str] = None

    def get_proxies(self) -> list[str]:
        settings = get_settings()
        raw = settings.ytdlp_proxy_pool.strip() or settings.ytdlp_proxy.strip()
        if not raw:
            return []
        return [p.strip() for p in raw.split(",") if p.strip()]

    def next_proxy(self) -> Optional[str]:
        proxies = self.get_proxies()
        if not proxies:
            return None
        cfg_key = ",".join(proxies)
        with self._lock:
            if self._proxy_cycle is None or self._last_proxy_cfg != cfg_key:
                self._proxy_cycle = itertools.cycle(proxies)
                self._last_proxy_cfg = cfg_key
            return next(self._proxy_cycle)

    def get_impersonate_profiles(self) -> list[str]:
        settings = get_settings()
        raw = settings.ytdlp_impersonate_fallbacks.strip() or settings.ytdlp_impersonate.strip()
        profiles = [p.strip() for p in raw.split(",") if p.strip()]
        return profiles or ["chrome"]


network_pool = NetworkPool()

CHALLENGE_MARKERS = (
    "cf-turnstile",
    "challenge-platform",
    "just a moment",
    "verify you are human",
    "confirm you're not a bot",
    "captcha",
    "hcaptcha",
    "g-recaptcha",
)


def is_bot_challenge_error(message: str) -> bool:
    """Detect whether an upstream error indicates a human-verification/CAPTCHA gate."""
    lower = message.lower()
    return any(marker in lower for marker in CHALLENGE_MARKERS)
