from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID
from typing import Annotated
from fastapi import Query

class TrackResponse(BaseModel):
    id: UUID
    mbid: str
    album_id: UUID
    album_mbid: UUID = Field(
        description="MusicBrainz Release Group MBID associated with the track.",
    )
    title: str
    position: int
    duration_ms: int | None
    average_score: float | None
    review_count: int

    model_config = ConfigDict(from_attributes=True)

class TrackSearchResult(BaseModel):
    mbid: UUID
    title: str
    artist_name: str
    album_title: str | None
    album_mbid: UUID | None = Field(
        description="MusicBrainz Release Group MBID associated with the track, when known.",
    )
    average_score: float | None
    review_count: int | None

class TrackDetailsResponse(BaseModel):
    id: UUID | None = None
    mbid: UUID
    album_id: UUID | None = None
    title: str
    artist_name: str
    album_title: str | None = None
    album_mbid: UUID | None = Field(
        description="MusicBrainz Release Group MBID associated with the track, when known.",
    )
    position: int | None = None
    duration_ms: int | None = None
    average_score: float | None = None
    review_count: int = 0

class TrackFiltersParams(BaseModel):
    limit: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Quantidade de itens"
    )

    offset: int = Field(
        default=0,
        ge=0,
        description="Pular X itens"
    )