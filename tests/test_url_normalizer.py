import pytest

from app.services.url_normalizer import normalize_url, url_cache_key, validate_public_http_url


def test_normalize_strips_tracking_params():
    url = "https://www.Example.com/watch/?v=123&utm_source=ig&fbclid=abc&si=xyz"
    assert normalize_url(url) == "https://example.com/watch?v=123"


def test_normalize_youtu_be_canonical():
    url = "https://youtu.be/dQw4w9WgXcQ?si=share123&t=42"
    assert normalize_url(url) == "https://youtube.com/watch?v=dQw4w9WgXcQ&t=42"


def test_ssrf_blocks_private_and_localhost():
    for bad in [
        "http://localhost:8000/test",
        "http://127.0.0.1/admin",
        "http://192.168.1.1/router",
        "file:///etc/passwd",
        "javascript:alert(1)",
    ]:
        with pytest.raises(ValueError):
            validate_public_http_url(bad)


def test_cache_key_deterministic():
    k1 = url_cache_key("https://example.com/v=1")
    k2 = url_cache_key("https://example.com/v=1")
    assert k1 == k2
    assert k1.startswith("extract:")
