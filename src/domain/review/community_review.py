from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CommunityReviewAuthor(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    username: str


class CommunityReviewTrack(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    mbid: str = Field(min_length=36, max_length=36)
    title: str
    album_title: str | None = None
    album_mbid: str | None = None
    artist_name: str | None = None
    artist_mbid: str | None = None


class CommunityReview(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    score: float = Field(ge=0.0, le=5.0)
    body: str | None = None
    created_at: datetime
    author: CommunityReviewAuthor | None = None
    track: CommunityReviewTrack
