from abc import ABC, abstractmethod
from typing import Any


class IMusicBrainzClient(ABC):
    @abstractmethod
    async def search(
        self,
        query: str,
        entity_type: str,
        limit: int = 25,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    async def get_artist(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def get_release_group(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def get_album(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def get_release(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def get_recording(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict[str, Any] | None:
        ...

    @abstractmethod
    async def browse_release_groups_by_artist(
        self,
        artist_mbid: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    async def browse_releases_by_release_group(
        self,
        release_group_mbid: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        ...

    @abstractmethod
    async def browse_recordings_by_artist(
        self,
        artist_mbid: str,
        limit: int = 25,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        ...