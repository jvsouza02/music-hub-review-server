from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AlbumResponse(BaseModel):
    id: UUID
    mbid: str = Field(
        description="MusicBrainz Release Group MBID identifying the album.",
    )
    release_mbid: str | None = Field(
        default=None,
        description="MusicBrainz Release MBID identifying a specific edition.",
    )
    artist_id: UUID
    title: str
    release_date: str | None = None
    total_tracks: int
    average_score: float | None = None
    review_count: int

    model_config = ConfigDict(from_attributes=True)


class AlbumDetailsResponse(AlbumResponse):
    artist_mbid: UUID
    artist_name: str


class AlbumReleaseGroupDetailsResponse(AlbumDetailsResponse):
    release_group_mbid: UUID


class AlbumSearchResult(BaseModel):
    mbid: UUID = Field(
        description="MusicBrainz Release Group MBID identifying the album.",
    )
    title: str
    artist_name: str | None = None
    artist_mbid: UUID | None = None
    release_date: str | None = None
    total_tracks: int | None = None
    average_score: float | None = None
    review_count: int = 0


class AlbumDiscographyItem(BaseModel):
    release_group_mbid: UUID
    title: str
    first_release_date: str | None = None
    primary_type: str
    secondary_types: list[str] = Field(default_factory=list)


class AlbumFiltersParams(BaseModel):
    limit: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Quantidade de itens",
    )

    offset: int = Field(
        default=0,
        ge=0,
        description="Pular X itens",
    )
