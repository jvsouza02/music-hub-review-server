from abc import abstractmethod, ABC
from src.domain.album.entity import Album
from uuid import UUID
from decimal import Decimal
from datetime import datetime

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
    async def get_by_mbids(self, albums_mbids: list[str]) -> list[Album]:
        ...

    @abstractmethod
    async def get_by_artist(self, artist_id: UUID) -> list[Album]:
        ...

    @abstractmethod
    async def get_all(self, limit: int, offset: int) -> list[Album]:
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
        metadata_updated_at: datetime,
    ) -> Album | None:
        ...
    
    @abstractmethod
    async def update_aggregation(self, album_id: UUID, *, average_score: Decimal | None, review_count: int) -> Album | None:
                ...

    @abstractmethod
    async def delete(self, album_id: UUID) -> bool:
        ...