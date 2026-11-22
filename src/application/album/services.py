from typing import Any
from uuid import UUID

from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.album.entity import Album
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.album.repository import IAlbumRepository
from src.domain.artist.exceptions import ArtistNotFoundException


class AlbumService:
    def __init__(
        self,
        album_repository: IAlbumRepository,
        musicbrainz_client: IMusicBrainzClient,
        artist_service: ArtistService,
    ):
        self._album_repository = album_repository
        self._musicbrainz_client = musicbrainz_client
        self._artist_service = artist_service

    async def get_album_by_id(self, album_id: UUID) -> Album:
        album = await self._album_repository.get_by_id(album_id)

        if album is None:
            raise AlbumNotFoundException()

        return album

    async def get_album_by_mbid(
        self,
        album_mbid: str,
    ) -> dict[str, Any]:
        album = await self._album_repository.get_by_mbid(album_mbid)

        if album is not None and not album.is_stale():
            return await self._build_album_details(album)
        
        release_data = await self._musicbrainz_client.get_release(
            album_mbid,
            inc="artist-credits media",
        )

        if (
            not release_data
            or not isinstance(release_data.get("id"), str)
            or release_data["id"].casefold() != album_mbid.casefold()
            or not isinstance(release_data.get("title"), str)
            or not release_data["title"].strip()
        ):
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumNotFoundException()

        _, artist_mbid = self._extract_artist_credit(
            release_data.get("artist-credit") or []
        )

        if not artist_mbid:
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumMetadataUnavailableException(
                "The release does not contain a valid artist credit."
            )

        try:
            artist = await self._artist_service.get_artist_by_mbid(
                artist_mbid
            )
        except ArtistNotFoundException as error:
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumMetadataUnavailableException(
                "The artist associated with this release could not be resolved."
            ) from error

        release_date = release_data.get("date") or None

        if not isinstance(release_date, str):
            release_date = None

        total_tracks = self._extract_total_tracks(
            release_data.get("media") or []
        )

        if album is None:
            new_album = Album(
                mbid=release_data["id"],
                artist_id=artist.id,
                title=release_data["title"],
                release_date=release_date,
                total_tracks=total_tracks,
            )

            saved_album = await self._album_repository.save(new_album)

            return self._serialize_album_details(
                saved_album,
                artist,
            )

        refreshed_album = album.refresh_metadata(
            artist_id=artist.id,
            title=release_data["title"],
            release_date=release_date,
            total_tracks=total_tracks,
        )

        updated_album = await self._album_repository.update_metadata(
            album.id,
            artist_id=refreshed_album.artist_id,
            title=refreshed_album.title,
            release_date=refreshed_album.release_date,
            total_tracks=refreshed_album.total_tracks,
            metadata_updated_at=refreshed_album.metadata_updated_at,
        )

        return self._serialize_album_details(
            updated_album or refreshed_album,
            artist,
        )

    async def _build_album_details(
        self,
        album: Album,
    ) -> dict[str, Any]:
        artist = await self._artist_service.get_artist_by_id(
            album.artist_id
        )

        return self._serialize_album_details(album, artist)

    @staticmethod
    def _serialize_album_details(
        album: Album,
        artist,
    ) -> dict[str, Any]:
        return {
            **album.model_dump(),
            "artist_mbid": artist.mbid,
            "artist_name": artist.name,
        }

    @staticmethod
    def _extract_artist_credit(
        artist_credit: list,
    ) -> tuple[str | None, str | None]:
        artist_name_parts = []
        artist_mbid = None

        for credit in artist_credit:
            if not isinstance(credit, dict):
                continue

            artist_data = credit.get("artist") or {}

            name = credit.get("name") or artist_data.get("name")

            if name:
                artist_name_parts.append(
                    f"{name}{credit.get('joinphrase', '')}"
                )

            if (
                artist_mbid is None
                and isinstance(artist_data.get("id"), str)
            ):
                artist_mbid = artist_data["id"]

        artist_name = "".join(artist_name_parts).strip() or None

        return artist_name, artist_mbid

    @staticmethod
    def _extract_total_tracks(media: list) -> int:
        total_tracks = 0

        for medium in media:
            if not isinstance(medium, dict):
                continue

            track_count = medium.get("track-count")

            if (
                isinstance(track_count, int)
                and not isinstance(track_count, bool)
                and track_count >= 0
            ):
                total_tracks += track_count
                continue

            tracks = (
                medium.get("tracks")
                or medium.get("track-list")
                or []
            )

            if isinstance(tracks, list):
                total_tracks += len(tracks)

        return total_tracks

    async def search_albums(self, query: str) -> list[dict]:
        normalized_query = query.strip()

        if not normalized_query:
            return []

        mbz_results = await self._musicbrainz_client.search(
            query=normalized_query,
            entity_type="release",
            limit=25,
        )

        if not mbz_results:
            return []

        mbids = [
            item["id"]
            for item in mbz_results
            if item.get("id")
        ]

        if not mbids:
            return []

        local_albums = await self._album_repository.get_by_mbids(mbids)

        local_albums_map = {
            album.mbid.lower(): album
            for album in local_albums
        }

        results = []

        for item in mbz_results:
            mbid = item.get("id")
            title = item.get("title")

            if not mbid or not title:
                continue

            local_album = local_albums_map.get(mbid.lower())

            artist_name, artist_mbid = self._extract_artist_credit(
                item.get("artist-credit") or []
            )

            results.append({
                "mbid": mbid,
                "title": title,
                "artist_name": artist_name,
                "artist_mbid": artist_mbid,
                "release_date": item.get("date"),
                "total_tracks": item.get("track-count"),
                "average_score": (
                    float(local_album.average_score)
                    if local_album and local_album.average_score is not None
                    else None
                ),
                "review_count": (
                    local_album.review_count
                    if local_album
                    else 0
                ),
            })

        return results

    async def get_albums_by_artist(
        self,
        artist_id: UUID,
    ) -> list[Album]:
        return await self._album_repository.get_by_artist(artist_id)

    async def get_all_albums(
        self,
        limit: int,
        offset: int,
    ) -> list[Album]:
        return await self._album_repository.get_all(limit, offset)