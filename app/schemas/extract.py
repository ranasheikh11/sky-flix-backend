from typing import Literal, Optional
from pydantic import BaseModel, Field


class ExtractRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048, description="Public media URL to extract")


class FormatItem(BaseModel):
    format_id: str
    type: Literal["progressive", "video_only", "audio_only"]
    ext: str
    resolution: str
    height: Optional[int] = None
    fps: Optional[float] = None
    vcodec: Optional[str] = None
    acodec: Optional[str] = None
    abr_kbps: Optional[int] = None
    filesize_bytes: Optional[int] = None
    pair_audio_format_id: Optional[str] = None
    url: str


class ExtractResponse(BaseModel):
    status: Literal["ready", "pending", "failed"] = "ready"
    id: str = ""
    platform: str = "generic"
    title: str = ""
    uploader: Optional[str] = None
    duration_sec: Optional[int] = None
    thumbnail: Optional[str] = None
    webpage_url: Optional[str] = None
    expires_at: Optional[int] = None
    http_headers: dict[str, str] = Field(default_factory=dict)
    formats: list[FormatItem] = Field(default_factory=list)
    requires_webview: bool = False
    task_id: Optional[str] = None
    error: Optional[str] = None


class PlaylistRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048)
    max_items: int = Field(default=30, ge=1, le=100)


class PlaylistEntryItem(BaseModel):
    id: str
    title: str
    url: str
    duration_sec: Optional[int] = None
    thumbnail: Optional[str] = None
    uploader: Optional[str] = None


class PlaylistResponse(BaseModel):
    id: str
    platform: str
    title: str
    item_count: int
    items: list[PlaylistEntryItem]
