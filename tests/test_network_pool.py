from app.core.network_pool import NetworkPool, is_bot_challenge_error
from app.services.extractor_service import _ensure_cdn_headers


def test_network_pool_round_robin(monkeypatch):
    monkeypatch.setenv("YTDLP_PROXY_POOL", "http://p1:8080, http://p2:8080")
    from app.core.config import get_settings

    get_settings.cache_clear()
    pool = NetworkPool()
    assert pool.next_proxy() == "http://p1:8080"
    assert pool.next_proxy() == "http://p2:8080"
    assert pool.next_proxy() == "http://p1:8080"
    monkeypatch.delenv("YTDLP_PROXY_POOL", raising=False)
    get_settings.cache_clear()


def test_challenge_detection():
    assert is_bot_challenge_error("HTTP Error 403: cf-turnstile verification required")
    assert is_bot_challenge_error("Sign in to confirm you're not a bot")
    assert not is_bot_challenge_error("Video unavailable in your region")


def test_ensure_cdn_headers_populates_referer_and_origin():
    headers = _ensure_cdn_headers({}, "https://vimeo.com/123456")
    assert headers["Referer"] == "https://vimeo.com/"
    assert headers["Origin"] == "https://vimeo.com"
    assert "User-Agent" in headers
