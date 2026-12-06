from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


def test_sites_catalog_etag():
    with TestClient(app) as client:
        r1 = client.get("/api/v1/sites")
        assert r1.status_code == 200
        etag = r1.headers.get("etag")
        assert etag
        data = r1.json()
        assert len(data["sites"]) >= 30
        assert "Entertainment" in data["categories"]
        assert "18+" not in data["categories"]
        assert all(not s.get("is_adult") for s in data["sites"])

        r2 = client.get("/api/v1/sites", headers={"If-None-Match": etag})
        assert r2.status_code == 304

        r_music = client.get("/api/v1/sites?category=Music")
        assert r_music.status_code == 200
        assert all(s["category"] == "Music" for s in r_music.json()["sites"])


def test_sites_age_verification_gate():
    with TestClient(app) as client:
        # Unverified request for 18+ must be blocked
        r_blocked = client.get("/api/v1/sites?include_adult=true")
        assert r_blocked.status_code == 403

        # Underage verification must be rejected
        r_underage = client.post(
            "/api/v1/sites/verify-age",
            json={"birth_year": 2015, "confirm_18_plus": True},
        )
        assert r_underage.status_code == 403

        # Adult verification issues token
        r_adult = client.post(
            "/api/v1/sites/verify-age",
            json={"birth_year": 1998, "confirm_18_plus": True},
        )
        assert r_adult.status_code == 200
        token = r_adult.json()["age_verified_token"]

        # Valid token unlocks 18+ category
        r_unlocked = client.get(
            "/api/v1/sites?category=18+",
            headers={"X-Age-Verified-Token": token},
        )
        assert r_unlocked.status_code == 200
        sites = r_unlocked.json()["sites"]
        assert len(sites) >= 5
        assert all(s["is_adult"] for s in sites)


def test_discover_feed_cached():
    mock_items = [
        {
            "id": "vid1",
            "platform": "youtube",
            "title": "Trending Clip",
            "url": "https://www.youtube.com/watch?v=vid1",
            "duration_sec": 120,
            "view_count": 50000,
            "uploader": "Creator",
            "thumbnail": "https://i.ytimg.com/vi/vid1/hqdefault.jpg",
        }
    ]
    with TestClient(app) as client:
        with patch(
            "app.api.v1.browser.get_discover_feed_async",
            new=AsyncMock(return_value=mock_items),
        ) as mocked:
            r1 = client.get("/api/v1/discover?category=music&limit=5")
            assert r1.status_code == 200
            assert r1.json()["count"] == 1
            assert mocked.await_count == 1

            r2 = client.get("/api/v1/discover?category=music&limit=5")
            assert r2.status_code == 200
            assert mocked.await_count == 1


def test_search_suggest_mocked():
    with TestClient(app) as client:
        with patch(
            "app.api.v1.browser.get_search_suggestions_async",
            new=AsyncMock(return_value=["lofi beats", "lofi chill"]),
        ):
            resp = client.get("/api/v1/search/suggest?q=lofi")
            assert resp.status_code == 200
            assert resp.json()["suggestions"] == ["lofi beats", "lofi chill"]


def test_browser_inspect_rejects_ssrf():
    with TestClient(app) as client:
        resp = client.post("/api/v1/browser/inspect", json={"url": "http://127.0.0.1:8080/page"})
        assert resp.status_code == 400


def test_browser_inspect_mocked():
    mock_result = {
        "url": "https://example.com/watch",
        "title": "Sample Page",
        "thumbnail": "https://example.com/thumb.jpg",
        "streams": [
            {
                "url": "https://cdn.example.com/master.m3u8",
                "stream_type": "hls",
                "source": "script_regex",
            }
        ],
    }
    with TestClient(app) as client:
        with patch(
            "app.api.v1.browser.inspect_webpage_async",
            new=AsyncMock(return_value=mock_result),
        ):
            resp = client.post("/api/v1/browser/inspect", json={"url": "https://example.com/watch"})
            assert resp.status_code == 200
            data = resp.json()
            assert data["title"] == "Sample Page"
            assert data["streams"][0]["stream_type"] == "hls"
