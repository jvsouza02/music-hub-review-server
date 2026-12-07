from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class Album(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        str_strip_whitespace=True,
    )

    id: UUID = Field(default_factory=uuid4)

    mbid: str = Field(
        min_length=36,
        max_length=36,
        description="MusicBrainz Release Group MBID",
    )

    release_mbid: str | None = Field(
        default=None,
        min_length=36,
        max_length=36,
        description="MBID of the selected MusicBrainz Release",
    )

    artist_id: UUID

    title: str = Field(
        min_length=1,
        max_length=255,
        examples=["Meteora", "The Death of Peace of Mind"],
    )

    release_date: str | None = Field(
        default=None,
        description="Formato ISO YYYY-MM-DD ou YYYY",
    )

    total_tracks: int = Field(ge=0)

    average_score: Decimal | None = Field(
        default=None,
        ge=0.0,
        le=5.0,
    )

    review_count: int = Field(
        default=0,
        ge=0,
    )

    metadata_updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def is_stale(self, ttl_days: int = 30) -> bool:
        expiration_date = self.metadata_updated_at + timedelta(
            days=ttl_days
        )

        return datetime.now(timezone.utc) > expiration_date

    def refresh_metadata(
        self,
        *,
        artist_id: UUID,
        title: str,
        release_date: str | None,
        total_tracks: int,
        release_mbid: str | None = None,
    ) -> "Album":
        now = datetime.now(timezone.utc)

        return self.model_copy(
            update={
                "artist_id": artist_id,
                "title": title,
                "release_date": release_date,
                "total_tracks": total_tracks,
                "release_mbid": (
                    release_mbid
                    if release_mbid is not None
                    else self.release_mbid
                ),
                "metadata_updated_at": now,
            },
            deep=True,
        )