from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class AlbumTrack(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        str_strip_whitespace=True,
    )

    id: UUID = Field(default_factory=uuid4)

    album_id: UUID

    track_id: UUID

    position: int = Field(
        ge=1,
        description="Global position of the track in the album",
    )

    medium_position: int = Field(
        default=1,
        ge=1,
    )

    track_number: str | None = Field(
        default=None,
        max_length=20,
    )
