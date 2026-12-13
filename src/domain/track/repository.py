from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from src.domain.track.entity import Track


class ITrackRepository(ABC):
    @abstractmethod
    async def save(self, track: Track) -> Track:
        ...

    @abstractmethod
    async def save_many(self, tracks: list[Track]) -> list[Track]:
        ...

    @abstractmethod
    async def get_by_id(self, track_id: UUID) -> Track | None:
        ...

    @abstractmethod
    async def get_by_id_with_album_mbid(
        self,
        track_id: UUID,
    ) -> tuple[Track, str] | None:
        ...

    @abstractmethod
    async def get_by_mbid(self, mbid: str) -> Track | None:
        ...

    @abstractmethod
    async def get_by_mbids(
        self,
        mbids: list[str],
    ) -> list[Track]:
        ...

    @abstractmethod
    async def get_by_mbids_with_album_mbids(
        self,
        mbids: list[str],
    ) -> list[tuple[Track, str]]:
        ...

    @abstractmethod
    async def get_by_album(
        self,
        album_id: UUID,
    ) -> list[Track]:
        ...

    @abstractmethod
    async def get_by_album_with_album_mbid(
        self,
        album_id: UUID,
    ) -> list[tuple[Track, str]]:
        ...

    @abstractmethod
    async def sync_album_tracks(
        self,
        album_id: UUID,
        tracks: list[Track],
    ) -> None:
        ...


    @abstractmethod
    async def search_local(
        self,
        query: str,
        limit: int = 25,
    ) -> list[tuple[Track, str | None, str | None, str]]:
        """Return locally known tracks with optional album and artist context."""
        ...

    @abstractmethod
    async def get_all(
        self,
        limit: int,
        offset: int,
    ) -> list[Track]:
        ...

    @abstractmethod
    async def get_all_with_album_mbids(
        self,
        limit: int,
        offset: int,
    ) -> list[tuple[Track, str]]:
        ...

    @abstractmethod
    async def update_metadata(
        self,
        track_id: UUID,
        *,
        title: str,
        duration_ms: int | None,
        metadata_updated_at: datetime,
    ) -> Track | None:
        ...

    @abstractmethod
    async def update_aggregation(
        self,
        track_id: UUID,
        *,
        average_score: Decimal | None,
        review_count: int,
    ) -> Track | None:
        ...

    @abstractmethod
    async def delete(self, track_id: UUID) -> bool:
        ...