from typing import Any
from uuid import UUID

from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.album.entity import Album
from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository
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
        track_repository: ITrackRepository
    ):
        self._album_repository = album_repository
        self._musicbrainz_client = musicbrainz_client
        self._artist_service = artist_service
        self._track_repository = track_repository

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
            local_tracks = await self._track_repository.get_by_album(
                album.id
            )

            if local_tracks or album.total_tracks == 0:
                return await self._build_album_details(album)

        release_data = await self._musicbrainz_client.get_release(
            album_mbid,
            inc="artist-credits media recordings",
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

        media = release_data.get("media") or []

        total_tracks = self._extract_total_tracks(media)

        if album is None:
            new_album = Album(
                mbid=release_data["id"],
                artist_id=artist.id,
                title=release_data["title"],
                release_date=release_date,
                total_tracks=total_tracks,
            )

            saved_album = await self._album_repository.save(new_album)

            tracks = self._extract_tracks(
                media,
                saved_album.id,
            )

            await self._track_repository.sync_album_tracks(
                saved_album.id,
                tracks,
            )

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

        tracks = self._extract_tracks(
            media,
            album.id,
        )

        await self._track_repository.sync_album_tracks(
            album.id,
            tracks,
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


    @staticmethod
    def _extract_tracks(
        media: list,
        album_id: UUID,
    ) -> list[Track]:
        extracted_tracks = []
        seen_mbids = set()
        position = 0

        for medium in media:
            if not isinstance(medium, dict):
                continue

            medium_tracks = (
                medium.get("tracks")
                or medium.get("track-list")
                or []
            )

            if not isinstance(medium_tracks, list):
                continue

            for release_track in medium_tracks:
                if not isinstance(release_track, dict):
                    continue

                position += 1

                recording = release_track.get("recording") or {}

                if not isinstance(recording, dict):
                    continue

                raw_mbid = recording.get("id")

                if not isinstance(raw_mbid, str):
                    continue

                try:
                    recording_mbid = str(UUID(raw_mbid))
                except ValueError:
                    continue

                if recording_mbid in seen_mbids:
                    continue

                title = (
                    recording.get("title")
                    or release_track.get("title")
                )

                if not isinstance(title, str) or not title.strip():
                    continue

                duration_ms = recording.get("length")

                if duration_ms is None:
                    duration_ms = release_track.get("length")

                if (
                    isinstance(duration_ms, bool)
                    or not isinstance(duration_ms, int)
                    or duration_ms < 0
                ):
                    duration_ms = None

                extracted_tracks.append(
                    Track(
                        mbid=recording_mbid,
                        album_id=album_id,
                        title=title.strip(),
                        position=position,
                        duration_ms=duration_ms,
                    )
                )

                seen_mbids.add(recording_mbid)

        return extracted_tracks
    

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