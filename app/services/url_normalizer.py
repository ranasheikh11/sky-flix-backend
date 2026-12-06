import hashlib
import ipaddress
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "dclid",
    "igshid",
    "igsh",
    "si",
    "feature",
    "ref",
    "ref_src",
    "ref_url",
    "s",
    "t",  # optional timestamp share param on some links; keep if needed? Better strip share noise only
    "mc_cid",
    "mc_eid",
    "_hsenc",
    "_hsmi",
}
TRACKING_PARAMS.discard("t")  # preserve video timestamp param if present


def validate_public_http_url(raw_url: str) -> str:
    """Validate that the URL is a safe public http/https URL (prevents SSRF)."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only http and https URLs are supported.")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("Invalid URL: missing hostname.")

    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        raise ValueError("Localhost URLs are not allowed.")

    # Reject literal private/loopback/link-local IPs
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
        ):
            raise ValueError("Private or reserved IP addresses are not allowed.")
    except ValueError as exc:
        if "not allowed" in str(exc):
            raise

    return url


def normalize_url(raw_url: str) -> str:
    """Canonicalize URL and strip tracking query parameters for higher cache hit rates."""
    cleaned = validate_public_http_url(raw_url)
    parsed = urlparse(cleaned)

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]

    # Canonicalize youtu.be/<id> -> youtube.com/watch?v=<id>
    if netloc == "youtu.be" and parsed.path.strip("/"):
        video_id = parsed.path.strip("/").split("/")[0]
        query_items = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
        ]
        query_items.insert(0, ("v", video_id))
        return urlunparse(("https", "youtube.com", "/watch", "", urlencode(query_items), ""))

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    filtered_query.sort(key=lambda item: item[0])

    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    return urlunparse((scheme, netloc, path, "", urlencode(filtered_query), ""))


def url_cache_key(normalized_url: str, prefix: str = "extract") -> str:
    """Return deterministic Redis cache key for a normalized URL."""
    digest = hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"
