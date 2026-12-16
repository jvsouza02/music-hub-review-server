import logging
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.application.musicbrainz_search import build_fielded_phrase_query
from src.domain.album.entity import Album
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.album.repository import IAlbumRepository
from src.domain.album_track.entity import AlbumTrack
from src.domain.album_track.repository import IAlbumTrackRepository
from src.domain.artist.exceptions import ArtistNotFoundException
from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _TrackOccurrence:
    recording_mbid: str
    position: int
    medium_position: int
    track_number: str | None


class AlbumService:
    def __init__(
        self,
        album_repository: IAlbumRepository,
        musicbrainz_client: IMusicBrainzClient,
        artist_service: ArtistService,
        track_repository: ITrackRepository,
        album_track_repository: IAlbumTrackRepository,
    ):
        self._album_repository = album_repository
        self._musicbrainz_client = musicbrainz_client
        self._artist_service = artist_service
        self._track_repository = track_repository
        self._album_track_repository = album_track_repository

    async def get_album_by_id(self, album_id: UUID) -> Album:
        album = await self._album_repository.get_by_id(album_id)

        if album is None:
            raise AlbumNotFoundException()

        return album

    async def get_artist_discography(
        self,
        artist_mbid: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        release_groups = (
            await self._musicbrainz_client.browse_release_groups_by_artist(
                artist_mbid,
                limit=limit,
                offset=offset,
            )
        )

        if not isinstance(release_groups, list):
            return []

        discography = []
        seen_mbids = set()

        for release_group in release_groups:
            if not isinstance(release_group, dict):
                continue

            raw_mbid = release_group.get("id")
            title = release_group.get("title")
            primary_type = release_group.get("primary-type")

            if (
                not isinstance(raw_mbid, str)
                or not isinstance(title, str)
                or not title.strip()
                or not isinstance(primary_type, str)
                or primary_type.casefold() != "album"
            ):
                continue

            try:
                release_group_mbid = str(UUID(raw_mbid))
            except ValueError:
                continue

            if release_group_mbid in seen_mbids:
                continue

            first_release_date = release_group.get(
                "first-release-date"
            )

            if (
                not isinstance(first_release_date, str)
                or not first_release_date.strip()
            ):
                first_release_date = None

            secondary_types = release_group.get("secondary-types")

            if not isinstance(secondary_types, list):
                secondary_types = []

            normalized_secondary_types = [
                secondary_type.strip()
                for secondary_type in secondary_types
                if (
                    isinstance(secondary_type, str)
                    and secondary_type.strip()
                )
            ]

            discography.append({
                "release_group_mbid": release_group_mbid,
                "title": title.strip(),
                "first_release_date": first_release_date,
                "primary_type": primary_type,
                "secondary_types": normalized_secondary_types,
            })

            seen_mbids.add(release_group_mbid)

        return discography

    async def get_album_by_release_group_mbid(
        self,
        release_group_mbid: str,
    ) -> dict[str, Any]:
        try:
            normalized_group_mbid = str(UUID(release_group_mbid))
        except ValueError as error:
            raise AlbumNotFoundException() from error

        local_album = await self._album_repository.get_by_mbid(
            normalized_group_mbid
        )

        if (
            local_album is not None
            and not local_album.is_stale()
            and local_album.release_mbid is not None
        ):
            local_tracks = await self._track_repository.get_by_album(
                local_album.id
            )

            if local_tracks:
                local_details = await self._build_album_details(
                    local_album
                )

                return {
                    **local_details,
                    "release_group_mbid": normalized_group_mbid,
                }

        release_group = await self._musicbrainz_client.get_release_group(
            normalized_group_mbid
        )

        if not isinstance(release_group, dict):
            raise AlbumNotFoundException()

        raw_group_mbid = release_group.get("id")

        try:
            returned_group_mbid = str(UUID(raw_group_mbid))
        except (ValueError, TypeError):
            raise AlbumNotFoundException()

        if (
            returned_group_mbid != normalized_group_mbid
            or str(release_group.get("primary-type", "")).casefold()
            != "album"
        ):
            raise AlbumNotFoundException()

        first_release_date = release_group.get("first-release-date")

        if not isinstance(first_release_date, str):
            first_release_date = None

        releases = (
            await self._musicbrainz_client.browse_releases_by_release_group(
                normalized_group_mbid,
                limit=100,
                offset=0,
            )
        )

        if not isinstance(releases, list):
            releases = []

        selected_release = self._select_representative_release(
            releases,
            first_release_date,
            preferred_release_mbid=(
                local_album.release_mbid
                if local_album is not None
                else None
            ),
            local_album=local_album,
        )

        if selected_release is None:
            if local_album is not None:
                local_details = await self._build_album_details(local_album)

                return {
                    **local_details,
                    "release_group_mbid": normalized_group_mbid,
                }

            raise AlbumMetadataUnavailableException(
                "No official release with a valid identifier was found "
                "for this release group."
            )

        release_details = await self.get_album_by_mbid(
            selected_release["id"]
        )

        return {
            **release_details,
            "release_group_mbid": normalized_group_mbid,
        }

    @classmethod
    def _select_representative_release(
        cls,
        releases: list,
        first_release_date: str | None,
        preferred_release_mbid: str | None = None,
        local_album: Album | None = None,
    ) -> dict | None:
        candidates = []

        normalized_preferred_mbid = None

        if preferred_release_mbid:
            try:
                normalized_preferred_mbid = str(
                    UUID(preferred_release_mbid)
                )
            except ValueError:
                normalized_preferred_mbid = None

        for release in releases:
            if not isinstance(release, dict):
                continue

            raw_release_mbid = release.get("id")

            if not isinstance(raw_release_mbid, str):
                continue

            try:
                release_mbid = str(UUID(raw_release_mbid))
            except ValueError:
                continue

            status = release.get("status")

            if (
                isinstance(status, str)
                and status.casefold() != "official"
            ):
                continue

            release_date = release.get("date")

            if not isinstance(release_date, str):
                release_date = None

            media = release.get("media")

            if not isinstance(media, list):
                media = []

            api_track_count = cls._extract_total_tracks(media)

            matches_preferred_release = (
                normalized_preferred_mbid is not None
                and release_mbid == normalized_preferred_mbid
            )

            has_track_data = (
                api_track_count > 0
                or (
                    matches_preferred_release
                    and local_album is not None
                    and local_album.total_tracks > 0
                )
            )

            matches_first_release = (
                first_release_date is not None
                and release_date == first_release_date
            )

            candidates.append({
                "id": release_mbid,
                "matches_preferred_release": matches_preferred_release,
                "has_track_data": has_track_data,
                "matches_first_release": matches_first_release,
                "release_date": release_date or "9999",
            })

        if not candidates:
            return None

        candidates.sort(
            key=lambda candidate: (
                not candidate["matches_preferred_release"],
                not candidate["has_track_data"],
                not candidate["matches_first_release"],
                candidate["release_date"],
                candidate["id"],
            )
        )

        return candidates[0]

    async def get_album_by_mbid(
        self,
        album_mbid: str,
    ) -> dict[str, Any]:
        try:
            release_mbid = str(UUID(album_mbid))
        except ValueError as error:
            raise AlbumNotFoundException() from error

        album = await self._album_repository.get_by_release_mbid(
            release_mbid
        )

        if album is not None and not album.is_stale():
            local_tracks = await self._track_repository.get_by_album(
                album.id
            )

            if local_tracks:
                return await self._build_album_details(album)

        release_data = await self._musicbrainz_client.get_release(
            release_mbid,
            inc="artist-credits media recordings release-groups",
        )

        if (
            not isinstance(release_data, dict)
            or not isinstance(release_data.get("id"), str)
        ):
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumNotFoundException()

        try:
            returned_release_mbid = str(UUID(release_data["id"]))
        except ValueError:
            returned_release_mbid = None

        if (
            returned_release_mbid != release_mbid
            or not isinstance(release_data.get("title"), str)
            or not release_data["title"].strip()
        ):
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumNotFoundException()

        release_group_data = release_data.get("release-group")

        if not isinstance(release_group_data, dict):
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumMetadataUnavailableException(
                "The release does not contain its Release Group identifier."
            )

        raw_release_group_mbid = release_group_data.get("id")

        try:
            release_group_mbid = str(UUID(raw_release_group_mbid))
        except (ValueError, TypeError) as error:
            if album is not None:
                return await self._build_album_details(album)

            raise AlbumMetadataUnavailableException(
                "The release contains an invalid Release Group identifier."
            ) from error

        if (
            album is not None
            and album.mbid != release_group_mbid
        ):
            raise AlbumMetadataUnavailableException(
                "The stored Release Group does not match the requested release."
            )

        if album is None:
            album = await self._album_repository.get_by_mbid(
                release_group_mbid
            )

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

        release_date = release_data.get("date")

        if not isinstance(release_date, str):
            release_date = None

        media = release_data.get("media")

        if not isinstance(media, list):
            media = []

        total_tracks = self._extract_total_tracks(media)

        if album is None:
            album = Album(
                mbid=release_group_mbid,
                release_mbid=release_mbid,
                artist_id=artist.id,
                title=release_data["title"].strip(),
                release_date=release_date,
                total_tracks=total_tracks,
            )

            saved_album = await self._album_repository.save(album)
            album = saved_album

        else:
            refreshed_album = album.refresh_metadata(
                artist_id=artist.id,
                title=release_data["title"].strip(),
                release_date=release_date,
                total_tracks=total_tracks,
                release_mbid=release_mbid,
            )

            updated_album = await self._album_repository.update_metadata(
                album.id,
                artist_id=refreshed_album.artist_id,
                title=refreshed_album.title,
                release_date=refreshed_album.release_date,
                total_tracks=refreshed_album.total_tracks,
                release_mbid=refreshed_album.release_mbid,
                metadata_updated_at=refreshed_album.metadata_updated_at,
            )

            album = updated_album or refreshed_album

        await self._sync_album_tracks(
            album.id,
            media,
            total_tracks,
        )

        return self._serialize_album_details(album, artist)

    async def _sync_album_tracks(
        self,
        album_id: UUID,
        media: list,
        total_tracks: int,
    ) -> None:
        tracks, occurrences = self._extract_tracks(media)

        if not occurrences and total_tracks > 0:
            return

        saved_tracks = await self._track_repository.save_many(tracks)

        track_ids_by_mbid = {
            track.mbid: track.id
            for track in saved_tracks
        }

        associations = []

        for occurrence in occurrences:
            track_id = track_ids_by_mbid.get(
                occurrence.recording_mbid
            )

            if track_id is None:
                raise AlbumMetadataUnavailableException(
                    "A recording could not be persisted locally."
                )

            associations.append(
                AlbumTrack(
                    album_id=album_id,
                    track_id=track_id,
                    position=occurrence.position,
                    medium_position=occurrence.medium_position,
                    track_number=occurrence.track_number,
                )
            )

        await self._album_track_repository.replace_for_album(
            album_id,
            associations,
        )

    @staticmethod
    def _extract_tracks(
        media: list,
    ) -> tuple[list[Track], list[_TrackOccurrence]]:
        tracks_by_mbid: dict[str, Track] = {}
        occurrences: list[_TrackOccurrence] = []

        global_position = 0

        for medium_index, medium in enumerate(media, start=1):
            if not isinstance(medium, dict):
                continue

            raw_medium_position = medium.get("position")

            if (
                isinstance(raw_medium_position, int)
                and not isinstance(raw_medium_position, bool)
                and raw_medium_position > 0
            ):
                medium_position = raw_medium_position
            else:
                medium_position = medium_index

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

                global_position += 1

                recording = release_track.get("recording")

                if not isinstance(recording, dict):
                    continue

                raw_recording_mbid = recording.get("id")

                if not isinstance(raw_recording_mbid, str):
                    continue

                try:
                    recording_mbid = str(UUID(raw_recording_mbid))
                except ValueError:
                    continue

                title = recording.get("title")

                if not isinstance(title, str) or not title.strip():
                    title = release_track.get("title")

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

                if recording_mbid not in tracks_by_mbid:
                    tracks_by_mbid[recording_mbid] = Track(
                        mbid=recording_mbid,
                        title=title.strip(),
                        duration_ms=duration_ms,
                    )

                raw_track_number = release_track.get("number")

                if raw_track_number is None:
                    raw_track_number = release_track.get("position")

                if (
                    isinstance(raw_track_number, int)
                    and not isinstance(raw_track_number, bool)
                ):
                    track_number = str(raw_track_number)
                elif isinstance(raw_track_number, str):
                    track_number = raw_track_number.strip() or None
                else:
                    track_number = None

                if track_number is not None and len(track_number) > 20:
                    track_number = None

                occurrences.append(
                    _TrackOccurrence(
                        recording_mbid=recording_mbid,
                        position=global_position,
                        medium_position=medium_position,
                        track_number=track_number,
                    )
                )

        return list(tracks_by_mbid.values()), occurrences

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

            if not isinstance(artist_data, dict):
                artist_data = {}

            name = credit.get("name") or artist_data.get("name")

            if isinstance(name, str):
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

    async def search_local_albums(self, query: str) -> list[dict]:
        started_at = time.perf_counter()
        normalized_query = " ".join(query.split())
        if not normalized_query:
            return []

        local_albums = await self._album_repository.search_local(
            normalized_query,
            limit=25,
        )

        logger.info(
            "Catalog local search completed entity=release-group result_count=%d total_ms=%.1f",
            len(local_albums),
            (time.perf_counter() - started_at) * 1_000,
        )

        return [
            {
                "mbid": album.mbid,
                "title": album.title,
                "artist_name": artist_name,
                "artist_mbid": artist_mbid,
                "release_date": album.release_date,
                "total_tracks": album.total_tracks,
                "average_score": (
                    float(album.average_score)
                    if album.average_score is not None
                    else None
                ),
                "review_count": album.review_count,
            }
            for album, artist_name, artist_mbid in local_albums
        ]


    async def search_albums(self, query: str) -> list[dict]:
        normalized_query = " ".join(query.split())

        if not normalized_query:
            return []

        fielded_query = build_fielded_phrase_query(
            normalized_query,
            fields=("releasegroup", "artist", "artistname"),
        )
        search_query = (
            f"primarytype:album AND status:official AND ({fielded_query})"
        )

        started_at = time.perf_counter()
        mbz_results = await self._musicbrainz_client.search(
            query=search_query,
            entity_type="release-group",
            limit=25,
        )

        if not mbz_results:
            logger.info(
                "Catalog search completed entity=release-group result_count=0 total_ms=%.1f",
                (time.perf_counter() - started_at) * 1_000,
            )
            return []

        mbids = [
            item["id"]
            for item in mbz_results
            if (
                isinstance(item, dict)
                and item.get("id")
                and isinstance(item.get("primary-type"), str)
                and item["primary-type"].casefold() == "album"
            )
        ]

        if not mbids:
            logger.info(
                "Catalog search completed entity=release-group result_count=0 total_ms=%.1f",
                (time.perf_counter() - started_at) * 1_000,
            )
            return []

        local_albums = await self._album_repository.get_by_mbids(mbids)

        local_albums_map = {
            album.mbid.casefold(): album
            for album in local_albums
        }

        results = []

        for item in mbz_results:
            if not isinstance(item, dict):
                continue

            mbid = item.get("id")
            title = item.get("title")
            primary_type = item.get("primary-type")

            if (
                not isinstance(mbid, str)
                or not isinstance(title, str)
                or not isinstance(primary_type, str)
                or primary_type.casefold() != "album"
            ):
                continue

            try:
                mbid = str(UUID(mbid))
            except ValueError:
                continue

            local_album = local_albums_map.get(mbid.casefold())

            artist_name, artist_mbid = self._extract_artist_credit(
                item.get("artist-credit") or []
            )

            first_release_date = item.get("first-release-date")

            if not isinstance(first_release_date, str):
                first_release_date = None

            raw_track_count = item.get("track-count")

            if (
                isinstance(raw_track_count, int)
                and not isinstance(raw_track_count, bool)
                and raw_track_count >= 0
            ):
                total_tracks = raw_track_count
            else:
                total_tracks = (
                    local_album.total_tracks
                    if local_album is not None
                    else None
                )

            results.append({
                "mbid": mbid,
                "title": title,
                "artist_name": artist_name,
                "artist_mbid": artist_mbid,
                "release_date": first_release_date,
                "total_tracks": total_tracks,
                "average_score": (
                    float(local_album.average_score)
                    if (
                        local_album is not None
                        and local_album.average_score is not None
                    )
                    else None
                ),
                "review_count": (
                    local_album.review_count
                    if local_album is not None
                    else 0
                ),
            })

        exact_matches = [
            result
            for result in results
            if (
                normalized_query.casefold() in result["title"].casefold()
                or normalized_query.casefold()
                in (result["artist_name"] or "").casefold()
            )
        ]
        if exact_matches:
            results = exact_matches

        logger.info(
            "Catalog search completed entity=release-group result_count=%d "
            "total_ms=%.1f exact_match_filter=%s",
            len(results),
            (time.perf_counter() - started_at) * 1_000,
            bool(exact_matches),
        )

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