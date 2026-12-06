from typing import Any, Optional


def _estimate_filesize(fmt: dict[str, Any], duration_sec: Optional[float]) -> Optional[int]:
    """Return exact or bitrate-estimated file size in bytes."""
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if size:
        return int(size)
    tbr = fmt.get("tbr")  # kbps
    if tbr and duration_sec:
        return int((float(tbr) * 1000 / 8) * float(duration_sec))
    return None


def _resolution_label(fmt: dict[str, Any]) -> str:
    height = fmt.get("height")
    if height:
        return f"{int(height)}p"
    fmt_note = fmt.get("format_note")
    if fmt_note:
        return str(fmt_note)
    return "unknown"


def _pick_best_audio(audio_formats: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Prefer M4A (AAC) for native Media3 Transformer compatibility, fallback to Opus/best."""
    if not audio_formats:
        return None
    m4a = [f for f in audio_formats if f.get("ext") == "m4a"]
    pool = m4a if m4a else audio_formats
    return max(pool, key=lambda f: float(f.get("abr") or f.get("tbr") or 0))


def filter_and_normalize_formats(
    raw_formats: list[dict[str, Any]],
    duration_sec: Optional[float] = None,
) -> list[dict[str, Any]]:
    """
    Filter raw yt-dlp formats into a compact, client-ready list:
      - progressive: combined video + audio (ready to play/download)
      - video_only: adaptive HD/4K video (paired with best audio for on-device Media3 muxing)
      - audio_only: native M4A/Opus audio streams
    """
    progressive: list[dict[str, Any]] = []
    video_only: list[dict[str, Any]] = []
    audio_only: list[dict[str, Any]] = []

    for fmt in raw_formats:
        url = fmt.get("url")
        if not url:
            continue

        ext = (fmt.get("ext") or "").lower()
        if ext in {"mhtml", "none"}:
            continue

        vcodec = fmt.get("vcodec") or "none"
        acodec = fmt.get("acodec") or "none"
        has_video = vcodec != "none"
        has_audio = acodec != "none"

        if has_video and has_audio:
            progressive.append(fmt)
        elif has_video and not has_audio:
            video_only.append(fmt)
        elif has_audio and not has_video:
            audio_only.append(fmt)

    best_audio = _pick_best_audio(audio_only)
    best_audio_id = str(best_audio.get("format_id")) if best_audio else None

    results: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    def add_item(fmt: dict[str, Any], stream_type: str, pair_audio: Optional[str] = None) -> None:
        res = "audio" if stream_type == "audio_only" else _resolution_label(fmt)
        ext = (fmt.get("ext") or "mp4").lower()
        dedup_key = (stream_type, res, ext)
        if dedup_key in seen_keys:
            return
        seen_keys.add(dedup_key)

        results.append(
            {
                "format_id": str(fmt.get("format_id", "")),
                "type": stream_type,
                "ext": ext,
                "resolution": res,
                "height": fmt.get("height"),
                "fps": fmt.get("fps"),
                "vcodec": fmt.get("vcodec") if fmt.get("vcodec") != "none" else None,
                "acodec": fmt.get("acodec") if fmt.get("acodec") != "none" else None,
                "abr_kbps": int(fmt["abr"]) if fmt.get("abr") else None,
                "filesize_bytes": _estimate_filesize(fmt, duration_sec),
                "pair_audio_format_id": pair_audio,
                "url": fmt["url"],
            }
        )

    # Sort progressive & video_only highest resolution first, preferring mp4/avc1
    progressive_sorted = sorted(
        progressive,
        key=lambda f: (int(f.get("height") or 0), 1 if f.get("ext") == "mp4" else 0, float(f.get("tbr") or 0)),
        reverse=True,
    )
    for fmt in progressive_sorted:
        add_item(fmt, "progressive")

    video_sorted = sorted(
        video_only,
        key=lambda f: (int(f.get("height") or 0), 1 if f.get("ext") == "mp4" else 0, float(f.get("tbr") or 0)),
        reverse=True,
    )
    for fmt in video_sorted:
        add_item(fmt, "video_only", pair_audio=best_audio_id)

    audio_sorted = sorted(
        audio_only,
        key=lambda f: (1 if f.get("ext") == "m4a" else 0, float(f.get("abr") or f.get("tbr") or 0)),
        reverse=True,
    )
    for fmt in audio_sorted:
        add_item(fmt, "audio_only")

    return results
