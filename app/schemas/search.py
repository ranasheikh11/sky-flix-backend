from typing import Optional
from pydantic import BaseModel


class SearchResultItem(BaseModel):
    id: str
    platform: str
    title: str
    url: str
    duration_sec: Optional[int] = None
    view_count: Optional[int] = None
    uploader: Optional[str] = None
    thumbnail: Optional[str] = None


class SearchResponse(BaseModel):
    query: str
    source: str
    count: int
    results: list[SearchResultItem]
