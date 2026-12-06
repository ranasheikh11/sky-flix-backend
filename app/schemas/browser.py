from typing import Optional
from pydantic import BaseModel, Field

from app.schemas.search import SearchResultItem


class DiscoverResponse(BaseModel):
    category: str
    count: int
    items: list[SearchResultItem]


class SearchSuggestResponse(BaseModel):
    query: str
    suggestions: list[str]


class BrowserInspectRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048)


class DetectedStreamItem(BaseModel):
    url: str
    stream_type: str  # hls | dash | mp4 | audio | unknown
    source: str       # og_video | html_tag | script_regex


class BrowserInspectResponse(BaseModel):
    url: str
    title: Optional[str] = None
    thumbnail: Optional[str] = None
    streams: list[DetectedStreamItem] = Field(default_factory=list)
