import hashlib
from pathlib import Path

import orjson
from fastapi import APIRouter, Header, Response, status
from fastapi.responses import ORJSONResponse

RULES_FILE = Path(__file__).resolve().parents[2] / "rules" / "client_rules.json"
router = APIRouter(prefix="/rules", tags=["Remote Rules"])


@router.get("")
async def get_client_rules(if_none_match: str | None = Header(default=None)):
    """Serve hot-updatable WebView sniffer & ad-block rules with ETag caching."""
    raw_bytes = RULES_FILE.read_bytes()
    etag = f'"{hashlib.sha256(raw_bytes).hexdigest()[:16]}"'

    if if_none_match and if_none_match.strip() == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})

    data = orjson.loads(raw_bytes)
    return ORJSONResponse(
        content=data,
        headers={
            "ETag": etag,
            "Cache-Control": "public, max-age=300",
        },
    )
