from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from .entity import Artist


class IArtistRepository(ABC):
    @abstractmethod
    async def save(self, artist: Artist) -> Artist: ...

    @abstractmethod
    async def get_by_id(self, artist_id: UUID) -> Artist | None: ...

    @abstractmethod
    async def get_by_mbid(self, artist_mbid: str) -> Artist | None: ...

    @abstractmethod
    async def get_by_mbids(self, artist_mbids: list[str]) -> list[Artist]: ...

    @abstractmethod
    async def search_local(
        self,
        query: str,
        limit: int = 25,
    ) -> list[Artist]: ...

    @abstractmethod
    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Artist]: ...

    @abstractmethod
    async def update_metadata(
        self,
        artist_id: UUID,
        *,
        name: str,
        disambiguation: str | None,
        country: str | None,
        metadata_updated_at: datetime,
    ) -> Artist | None: ...

    @abstractmethod
    async def update_aggregation(
        self, artist_id: UUID, *, average_score: Decimal | None, review_count: int
    ) -> Artist | None: ...

    @abstractmethod
    async def delete(self, artist_id: UUID) -> bool: ...
