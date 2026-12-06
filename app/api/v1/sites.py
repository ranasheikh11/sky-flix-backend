import datetime
import hashlib
import hmac
import time
from pathlib import Path
from typing import Optional

import orjson
from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from fastapi.responses import ORJSONResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings

SITES_FILE = Path(__file__).resolve().parents[2] / "rules" / "sites_catalog.json"
router = APIRouter(prefix="/sites", tags=["Sites Catalog"])

AGE_TOKEN_TTL_SECONDS = 30 * 24 * 3600  # 30 days


class AgeVerifyRequest(BaseModel):
    birth_year: int = Field(..., ge=1900, le=2026)
    confirm_18_plus: bool = Field(..., description="User explicitly confirms they are 18+")


class AgeVerifyResponse(BaseModel):
    verified: bool
    age_verified_token: str
    expires_at: int


def _signing_secret() -> bytes:
    settings = get_settings()
    return f"{settings.app_name}:{settings.app_env}:age-gate".encode("utf-8")


def _create_age_token(expires_at: int) -> str:
    payload = str(expires_at).encode("utf-8")
    sig = hmac.new(_signing_secret(), payload, hashlib.sha256).hexdigest()[:24]
    return f"{expires_at}.{sig}"


def _verify_age_token(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    exp_str, sig = token.split(".", 1)
    if not exp_str.isdigit():
        return False
    expires_at = int(exp_str)
    if time.time() > expires_at:
        return False
    expected_sig = hmac.new(_signing_secret(), exp_str.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return hmac.compare_digest(sig, expected_sig)


@router.post("/verify-age", response_model=AgeVerifyResponse)
async def verify_age(payload: AgeVerifyRequest):
    """Verify user is 18+ and issue a signed token required to unlock 18+ sites."""
    current_year = datetime.datetime.now(datetime.timezone.utc).year
    age = current_year - payload.birth_year
    if not payload.confirm_18_plus or age < 18:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must be at least 18 years old and confirm consent to access 18+ sites.",
        )

    expires_at = int(time.time()) + AGE_TOKEN_TTL_SECONDS
    token = _create_age_token(expires_at)
    return AgeVerifyResponse(verified=True, age_verified_token=token, expires_at=expires_at)


@router.get("")
async def get_sites_catalog(
    if_none_match: str | None = Header(default=None),
    x_age_verified_token: str | None = Header(default=None),
    category: Optional[str] = Query(default=None, description="Filter sites by category"),
    featured_only: bool = Query(default=False, description="Return only featured home-grid sites"),
    include_adult: bool = Query(default=False, description="Include 18+ sites (requires valid age token)"),
):
    """Serve categorized quick-access sites. 18+ sites are hidden by default and age-gated."""
    wants_adult = include_adult or (
        category is not None and category.strip().lower() in {"18+", "18", "adult"}
    )
    if wants_adult and not _verify_age_token(x_age_verified_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Age verification (18+) required. Call POST /api/v1/sites/verify-age first.",
        )

    raw_bytes = SITES_FILE.read_bytes()
    filter_suffix = f":{category or 'all'}:{featured_only}:{wants_adult}"
    etag = f'"{hashlib.sha256(raw_bytes + filter_suffix.encode()).hexdigest()[:16]}"'

    if if_none_match and if_none_match.strip() == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})

    data = orjson.loads(raw_bytes)
    sites = data.get("sites", [])

    if not wants_adult:
        sites = [s for s in sites if not s.get("is_adult", False)]
        data["categories"] = [c for c in data.get("categories", []) if c != "18+"]

    if category and category.lower() != "all":
        norm_cat = "18+" if category.strip().lower() in {"18+", "18", "adult"} else category.strip()
        sites = [s for s in sites if s.get("category", "").lower() == norm_cat.lower()]
    if featured_only:
        sites = [s for s in sites if s.get("featured")]

    data["sites"] = sites
    return ORJSONResponse(
        content=data,
        headers={
            "ETag": etag,
            "Cache-Control": "private, max-age=300" if wants_adult else "public, max-age=600",
        },
    )
