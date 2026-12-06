from app.services.format_filter import filter_and_normalize_formats


def test_filter_groups_and_pairs_audio():
    raw = [
        {
            "format_id": "18",
            "ext": "mp4",
            "height": 360,
            "vcodec": "avc1",
            "acodec": "mp4a",
            "tbr": 500,
            "url": "https://cdn.example.com/360.mp4",
        },
        {
            "format_id": "137",
            "ext": "mp4",
            "height": 1080,
            "vcodec": "avc1",
            "acodec": "none",
            "tbr": 3000,
            "url": "https://cdn.example.com/1080.mp4",
        },
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a",
            "abr": 128,
            "url": "https://cdn.example.com/audio.m4a",
        },
        {
            "format_id": "251",
            "ext": "webm",
            "vcodec": "none",
            "acodec": "opus",
            "abr": 160,
            "url": "https://cdn.example.com/audio.webm",
        },
        {
            "format_id": "sb0",
            "ext": "mhtml",
            "vcodec": "none",
            "acodec": "none",
            "url": "https://cdn.example.com/storyboard.mhtml",
        },
    ]

    formats = filter_and_normalize_formats(raw, duration_sec=100)
    assert len(formats) == 4  # mhtml skipped

    prog = [f for f in formats if f["type"] == "progressive"]
    vid = [f for f in formats if f["type"] == "video_only"]
    aud = [f for f in formats if f["type"] == "audio_only"]

    assert len(prog) == 1
    assert prog[0]["resolution"] == "360p"
    assert len(vid) == 1
    assert vid[0]["resolution"] == "1080p"
    # Should prefer m4a (format_id 140) for Media3 Transformer compatibility
    assert vid[0]["pair_audio_format_id"] == "140"
    assert len(aud) == 2
    assert aud[0]["ext"] == "m4a"
