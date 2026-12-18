import unittest
from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import uuid4

from src.application.album.services import AlbumService
from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.album.entity import Album
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.album.repository import IAlbumRepository
from src.domain.album_track.repository import IAlbumTrackRepository
from src.domain.artist.entity import Artist
from src.domain.artist.exceptions import ArtistNotFoundException
from src.domain.track.repository import ITrackRepository


class AlbumServiceRemainingEdgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.release_group_mbid = str(uuid4())
        self.release_mbid = str(uuid4())
        self.artist_mbid = str(uuid4())
        self.artist = Artist(
            mbid=self.artist_mbid,
            name="Test Artist",
            country="US",
        )

        self.album_repository = AsyncMock()
        self.musicbrainz = AsyncMock()
        self.artist_service = AsyncMock(spec=ArtistService)
        self.track_repository = AsyncMock()
        self.album_track_repository = AsyncMock()

        self.service = AlbumService(
            album_repository=cast(IAlbumRepository, self.album_repository),
            musicbrainz_client=cast(IMusicBrainzClient, self.musicbrainz),
            artist_service=cast(ArtistService, self.artist_service),
            track_repository=cast(ITrackRepository, self.track_repository),
            album_track_repository=cast(
                IAlbumTrackRepository, self.album_track_repository
            ),
        )

    def make_local_album(self, *, mbid: str | None = None) -> Album:
        return Album(
            mbid=mbid or self.release_group_mbid,
            release_mbid=self.release_mbid,
            artist_id=self.artist.id,
            title="Cached Album",
            release_date="2000-01-01",
            total_tracks=10,
            metadata_updated_at=datetime.now(UTC),
        )

    def make_release_payload(self, **overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.release_mbid,
            "release-group": {"id": self.release_group_mbid},
            "title": "Fresh Album",
            "date": "2001-01-01",
            "artist-credit": [
                {"artist": {"id": self.artist_mbid, "name": "Test Artist"}}
            ],
            "media": [],
        }
        payload.update(overrides)
        return payload

    async def test_discography_skips_non_dict_release_group_entries(self):
        self.musicbrainz.browse_release_groups_by_artist.return_value = [None]

        result = await self.service.get_artist_discography(self.artist_mbid)

        self.assertEqual(result, [])

    async def test_release_group_falls_back_to_local_album_without_external_tracks(
        self,
    ):
        local_album = self.make_local_album()
        self.album_repository.get_by_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release_group.return_value = {
            "id": self.release_group_mbid,
            "primary-type": "Album",
            "first-release-date": 2000,
        }
        self.musicbrainz.browse_releases_by_release_group.return_value = {
            "releases": []
        }
        self.artist_service.get_artist_by_id.return_value = self.artist

        result = await self.service.get_album_by_release_group_mbid(
            self.release_group_mbid
        )

        self.assertEqual(result["id"], local_album.id)
        self.assertEqual(result["release_group_mbid"], self.release_group_mbid)
        self.assertEqual(result["title"], "Cached Album")
        self.musicbrainz.get_release.assert_not_awaited()

    async def test_release_group_rejects_non_uuid_returned_identifier(self):
        self.album_repository.get_by_mbid.return_value = None
        self.musicbrainz.get_release_group.return_value = {
            "id": None,
            "primary-type": "Album",
        }

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_release_group_mbid(self.release_group_mbid)

        self.musicbrainz.browse_releases_by_release_group.assert_not_awaited()

    def test_representative_release_skips_non_string_id_and_normalizes_date(self):
        valid_release_mbid = str(uuid4())

        result = self.service._select_representative_release(
            [
                {"id": None, "status": "Official"},
                {"id": valid_release_mbid, "status": "Official", "date": 2000},
            ],
            first_release_date="2000-01-01",
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["id"], valid_release_mbid)
        self.assertEqual(result["release_date"], "9999")
        self.assertFalse(result["matches_first_release"])

    async def test_invalid_returned_release_uuid_is_rejected(self):
        self.album_repository.get_by_release_mbid.return_value = None
        self.musicbrainz.get_release.return_value = {
            "id": "not-a-uuid",
            "title": "Malformed Release",
        }

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_mbid(self.release_mbid)

    async def test_mismatched_release_response_falls_back_to_local_album(self):
        local_album = self.make_local_album()
        self.album_repository.get_by_release_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            id=str(uuid4())
        )
        self.artist_service.get_artist_by_id.return_value = self.artist

        result = await self.service.get_album_by_mbid(self.release_mbid)

        self.assertEqual(result["id"], local_album.id)
        self.assertEqual(result["title"], "Cached Album")
        self.artist_service.get_artist_by_id.assert_awaited_once_with(self.artist.id)

    async def test_missing_release_group_falls_back_to_local_album(self):
        local_album = self.make_local_album()
        self.album_repository.get_by_release_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            **{"release-group": None}
        )
        self.artist_service.get_artist_by_id.return_value = self.artist

        result = await self.service.get_album_by_mbid(self.release_mbid)

        self.assertEqual(result["id"], local_album.id)
        self.assertEqual(result["title"], "Cached Album")

    async def test_missing_release_group_without_local_album_raises_metadata_error(
        self,
    ):
        self.album_repository.get_by_release_mbid.return_value = None
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            **{"release-group": None}
        )

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_mbid(self.release_mbid)

    async def test_invalid_release_group_uuid_without_local_album_raises_metadata_error(
        self,
    ):
        self.album_repository.get_by_release_mbid.return_value = None
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            **{"release-group": {"id": None}}
        )

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_mbid(self.release_mbid)

    async def test_invalid_release_group_uuid_falls_back_to_local_album(self):
        local_album = self.make_local_album()
        self.album_repository.get_by_release_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            **{"release-group": {"id": None}}
        )
        self.artist_service.get_artist_by_id.return_value = self.artist

        result = await self.service.get_album_by_mbid(self.release_mbid)

        self.assertEqual(result["id"], local_album.id)
        self.assertEqual(result["title"], "Cached Album")

    async def test_release_group_mismatch_with_local_album_is_rejected(self):
        local_album = self.make_local_album()
        self.album_repository.get_by_release_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            **{"release-group": {"id": str(uuid4())}}
        )

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_mbid(self.release_mbid)

    async def test_missing_artist_credit_falls_back_to_local_album(self):
        local_album = self.make_local_album()
        self.album_repository.get_by_release_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            **{"artist-credit": []}
        )
        self.artist_service.get_artist_by_id.return_value = self.artist

        result = await self.service.get_album_by_mbid(self.release_mbid)

        self.assertEqual(result["id"], local_album.id)
        self.assertEqual(result["title"], "Cached Album")
        self.artist_service.get_artist_by_mbid.assert_not_awaited()

    async def test_unresolvable_artist_without_local_album_raises_metadata_error(self):
        self.album_repository.get_by_release_mbid.return_value = None
        self.album_repository.get_by_mbid.return_value = None
        self.musicbrainz.get_release.return_value = self.make_release_payload()
        self.artist_service.get_artist_by_mbid.side_effect = ArtistNotFoundException()

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_mbid(self.release_mbid)

    async def test_unresolvable_artist_falls_back_to_existing_local_album(self):
        local_album = self.make_local_album()
        self.album_repository.get_by_release_mbid.return_value = local_album
        self.track_repository.get_by_album.return_value = []
        self.musicbrainz.get_release.return_value = self.make_release_payload()
        self.artist_service.get_artist_by_mbid.side_effect = ArtistNotFoundException()
        self.artist_service.get_artist_by_id.return_value = self.artist

        result = await self.service.get_album_by_mbid(self.release_mbid)

        self.assertEqual(result["id"], local_album.id)
        self.assertEqual(result["title"], "Cached Album")

    async def test_release_metadata_normalizes_invalid_date_and_media(self):
        self.album_repository.get_by_release_mbid.return_value = None
        self.album_repository.get_by_mbid.return_value = None
        self.album_repository.save.side_effect = lambda album: album
        self.musicbrainz.get_release.return_value = self.make_release_payload(
            date=2001,
            media={"not": "a list"},
        )
        self.artist_service.get_artist_by_mbid.return_value = self.artist
        self.track_repository.save_many.return_value = []

        result = await self.service.get_album_by_mbid(self.release_mbid)

        self.assertIsNone(result["release_date"])
        self.assertEqual(result["total_tracks"], 0)
        self.album_repository.save.assert_awaited_once()
        self.track_repository.save_many.assert_awaited_once_with([])
        self.album_track_repository.replace_for_album.assert_awaited_once()

    def test_track_extraction_skips_non_string_recording_ids_and_missing_titles(self):
        valid_mbid = str(uuid4())

        tracks, occurrences = self.service._extract_tracks(
            [
                {
                    "tracks": [
                        {
                            "title": "Numeric ID",
                            "recording": {"id": 123, "title": "Numeric ID"},
                        },
                        {
                            "title": None,
                            "recording": {"id": valid_mbid, "title": "  "},
                        },
                    ]
                }
            ]
        )

        self.assertEqual(tracks, [])
        self.assertEqual(occurrences, [])


if __name__ == "__main__":
    unittest.main()
