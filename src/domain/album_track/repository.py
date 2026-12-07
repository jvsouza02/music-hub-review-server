from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.album_track.entity import AlbumTrack


class IAlbumTrackRepository(ABC):
    @abstractmethod
    async def get_by_album(
        self,
        album_id: UUID,
    ) -> list[AlbumTrack]:
        ...

    @abstractmethod
    async def get_by_track(
        self,
        track_id: UUID,
    ) -> list[AlbumTrack]:
        ...

    @abstractmethod
    async def replace_for_album(
        self,
        album_id: UUID,
        associations: list[AlbumTrack],
    ) -> None:
        ...