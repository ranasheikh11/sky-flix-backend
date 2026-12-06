from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint():
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "ytdlp_version" in data


def test_rules_etag_and_304():
    with TestClient(app) as client:
        r1 = client.get("/api/v1/rules")
        assert r1.status_code == 200
        etag = r1.headers.get("etag")
        assert etag
        body = r1.json()
        assert "media_url_patterns" in body
        assert "ad_block_domains" in body
        assert "webview_js_hook" in body

        r2 = client.get("/api/v1/rules", headers={"If-None-Match": etag})
        assert r2.status_code == 304


def test_app_version_endpoint():
    with TestClient(app) as client:
        resp = client.get("/api/v1/app/version")
        assert resp.status_code == 200
        data = resp.json()
        assert data["latest_version_code"] >= 1


def test_extract_rejects_ssrf_url():
    with TestClient(app) as client:
        resp = client.post("/api/v1/extract", json={"url": "http://127.0.0.1:8000/secret"})
        assert resp.status_code == 400


def test_extract_caches_mocked_result():
    mock_payload = {
        "status": "ready",
        "id": "abc123",
        "platform": "youtube",
        "title": "Test Video",
        "uploader": "TestChannel",
        "duration_sec": 60,
        "thumbnail": "https://cdn.example.com/thumb.jpg",
        "webpage_url": "https://youtube.com/watch?v=abc123",
        "expires_at": 1999999999,
        "http_headers": {},
        "formats": [
            {
                "format_id": "18",
                "type": "progressive",
                "ext": "mp4",
                "resolution": "360p",
                "url": "https://cdn.example.com/v.mp4",
            }
        ],
    }

    with TestClient(app) as client:
        with patch(
            "app.api.v1.extract.extract_media_async",
            new=AsyncMock(return_value=mock_payload),
        ) as mocked:
            r1 = client.post("/api/v1/extract", json={"url": "https://youtu.be/abc123?si=track"})
            assert r1.status_code == 200
            assert r1.json()["title"] == "Test Video"
            assert mocked.await_count == 1

            # Second request with different tracking param should hit cache!
            r2 = client.post(
                "/api/v1/extract",
                json={"url": "https://youtube.com/watch?v=abc123&utm_source=share"},
            )
            assert r2.status_code == 200
            assert r2.json()["id"] == "abc123"
            assert mocked.await_count == 1
