from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from src.domain.album.entity import Album


class IAlbumRepository(ABC):
    @abstractmethod
    async def save(self, album: Album) -> Album:
        ...

    @abstractmethod
    async def get_by_id(self, album_id: UUID) -> Album | None:
        ...

    @abstractmethod
    async def get_by_mbid(self, mbid: str) -> Album | None:
        ...

    @abstractmethod
    async def get_by_mbids(
        self,
        albums_mbids: list[str],
    ) -> list[Album]:
        ...

    @abstractmethod
    async def get_by_release_mbid(
        self,
        release_mbid: str,
    ) -> Album | None:
        ...

    @abstractmethod
    async def get_by_release_mbids(
        self,
        release_mbids: list[str],
    ) -> list[Album]:
        ...

    @abstractmethod
    async def get_by_artist(
        self,
        artist_id: UUID,
    ) -> list[Album]:
        ...


    @abstractmethod
    async def search_local(
        self,
        query: str,
        limit: int = 25,
    ) -> list[tuple[Album, str, str]]:
        """Return albums with their artist name and MusicBrainz ID."""
        ...

    @abstractmethod
    async def get_all(
        self,
        limit: int,
        offset: int,
    ) -> list[Album]:
        ...

    @abstractmethod
    async def update_metadata(
        self,
        album_id: UUID,
        *,
        artist_id: UUID,
        title: str,
        release_date: str | None,
        total_tracks: int,
        release_mbid: str | None = None,
        metadata_updated_at: datetime,
    ) -> Album | None:
        ...

    @abstractmethod
    async def update_aggregation(
        self,
        album_id: UUID,
        *,
        average_score: Decimal | None,
        review_count: int,
    ) -> Album | None:
        ...

    @abstractmethod
    async def delete(self, album_id: UUID) -> bool:
        ...