import unittest
from types import SimpleNamespace
from typing import cast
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
from src.domain.track.repository import ITrackRepository


class AlbumServiceEdgeCaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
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

    async def test_get_album_by_id_returns_repository_result(self):
        album = Album(
            mbid=str(uuid4()),
            artist_id=uuid4(),
            title="Test Album",
            total_tracks=8,
        )
        self.album_repository.get_by_id.return_value = album

        result = await self.service.get_album_by_id(album.id)

        self.assertIs(result, album)
        self.album_repository.get_by_id.assert_awaited_once_with(album.id)

    async def test_get_album_by_id_raises_when_album_is_missing(self):
        album_id = uuid4()
        self.album_repository.get_by_id.return_value = None

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_id(album_id)

        self.album_repository.get_by_id.assert_awaited_once_with(album_id)

    async def test_get_album_by_release_group_mbid_rejects_invalid_identifier(self):
        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_release_group_mbid("invalid-mbid")

        self.album_repository.get_by_mbid.assert_not_awaited()
        self.musicbrainz.get_release_group.assert_not_awaited()

    async def test_get_album_by_mbid_rejects_invalid_identifier(self):
        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_mbid("invalid-mbid")

        self.album_repository.get_by_release_mbid.assert_not_awaited()
        self.musicbrainz.get_release.assert_not_awaited()

    async def test_sync_album_tracks_skips_persistence_when_metadata_has_no_recordings(
        self,
    ):
        await self.service._sync_album_tracks(uuid4(), [], total_tracks=12)

        self.track_repository.save_many.assert_not_awaited()
        self.album_track_repository.replace_for_album.assert_not_awaited()

    async def test_sync_album_tracks_raises_when_recording_was_not_persisted(self):
        album_id = uuid4()
        recording_mbid = str(uuid4())
        self.track_repository.save_many.return_value = []
        media = [
            {
                "tracks": [
                    {
                        "title": "Track without persisted row",
                        "recording": {
                            "id": recording_mbid,
                            "title": "Track without persisted row",
                        },
                    }
                ]
            }
        ]

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service._sync_album_tracks(album_id, media, total_tracks=1)

        self.track_repository.save_many.assert_awaited_once()
        self.album_track_repository.replace_for_album.assert_not_awaited()

    def test_select_representative_release_ignores_malformed_candidates(self):
        release_mbid = str(uuid4())
        result = self.service._select_representative_release(
            [
                None,
                {"id": "invalid-mbid", "status": "Official"},
                {
                    "id": release_mbid,
                    "status": "Official",
                    "date": "2000-10-24",
                    "media": "invalid",
                },
            ],
            first_release_date="2000-10-24",
            preferred_release_mbid="invalid-preferred-mbid",
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["id"], release_mbid)
        self.assertFalse(result["matches_preferred_release"])
        self.assertFalse(result["has_track_data"])
        self.assertTrue(result["matches_first_release"])

    def test_extract_artist_credit_joins_names_and_keeps_first_valid_mbid(self):
        first_artist_mbid = str(uuid4())
        second_artist_mbid = str(uuid4())
        credits = [
            None,
            {
                "name": "Linkin Park",
                "joinphrase": " & ",
                "artist": {"id": first_artist_mbid, "name": "Linkin Park"},
            },
            {
                "joinphrase": "",
                "artist": {"id": second_artist_mbid, "name": "Mike Shinoda"},
            },
            {"name": 123, "artist": []},
        ]

        result = self.service._extract_artist_credit(credits)

        self.assertEqual(result, ("Linkin Park & Mike Shinoda", first_artist_mbid))

    def test_extract_total_tracks_uses_valid_counts_and_list_fallbacks(self):
        media = [
            None,
            {"track-count": True, "tracks": [{}, {}]},
            {"track-count": -1, "track-list": [{}]},
            {"track-count": 2, "tracks": [{}, {}, {}]},
            {"track-count": 0, "tracks": [{}]},
            {"track-count": "4", "tracks": "invalid"},
        ]

        self.assertEqual(self.service._extract_total_tracks(media), 5)

    def test_extract_tracks_normalizes_invalid_media_and_preserves_occurrences(self):
        first_mbid = str(uuid4())
        second_mbid = str(uuid4())
        media = [
            None,
            {"position": True, "tracks": "not-a-list"},
            {
                "position": 0,
                "tracks": [],
                "track-list": [
                    None,
                    {"title": "Missing recording", "recording": None},
                    {"title": "Invalid MBID", "recording": {"id": "invalid"}},
                    {
                        "number": None,
                        "position": "3",
                        "title": "Fallback title",
                        "length": 123,
                        "recording": {
                            "id": first_mbid,
                            "title": "   ",
                            "length": None,
                        },
                    },
                    {
                        "number": "123456789012345678901",
                        "position": 4,
                        "title": "Repeated occurrence",
                        "recording": {
                            "id": first_mbid,
                            "title": "Repeated recording title",
                            "length": False,
                        },
                    },
                ],
            },
            {
                "position": 2,
                "tracks": [
                    {
                        "number": 1,
                        "title": "Third track",
                        "recording": {
                            "id": second_mbid,
                            "title": "Third track",
                            "length": 0,
                        },
                    }
                ],
            },
        ]

        tracks, occurrences = self.service._extract_tracks(media)

        self.assertEqual([track.mbid for track in tracks], [first_mbid, second_mbid])
        self.assertEqual(tracks[0].title, "Fallback title")
        self.assertEqual(tracks[0].duration_ms, 123)
        self.assertEqual(tracks[1].duration_ms, 0)
        self.assertEqual(
            [item.recording_mbid for item in occurrences],
            [first_mbid, first_mbid, second_mbid],
        )
        self.assertEqual([item.position for item in occurrences], [3, 4, 5])
        self.assertEqual([item.medium_position for item in occurrences], [3, 3, 2])
        self.assertEqual([item.track_number for item in occurrences], ["3", None, "1"])

    async def test_search_local_albums_returns_empty_for_blank_query(self):
        result = await self.service.search_local_albums("  \n  ")

        self.assertEqual(result, [])
        self.album_repository.search_local.assert_not_awaited()

    async def test_search_local_albums_normalizes_query_and_handles_missing_score(self):
        album = SimpleNamespace(
            mbid=str(uuid4()),
            title="Test Album",
            release_date=None,
            total_tracks=0,
            average_score=None,
            review_count=0,
        )
        self.album_repository.search_local.return_value = [(album, "Test Artist", None)]

        result = await self.service.search_local_albums("  Test   Album  ")

        self.album_repository.search_local.assert_awaited_once_with(
            "Test Album",
            limit=25,
        )
        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]["average_score"])
        self.assertEqual(result[0]["artist_name"], "Test Artist")

    async def test_search_albums_returns_empty_when_musicbrainz_has_no_results(self):
        self.musicbrainz.search.return_value = []

        result = await self.service.search_albums("No Results")

        self.assertEqual(result, [])
        self.album_repository.get_by_mbids.assert_not_awaited()

    async def test_search_albums_skips_repository_lookup_when_no_album_groups_exist(
        self,
    ):
        self.musicbrainz.search.return_value = [
            {"id": str(uuid4()), "title": "A Single", "primary-type": "Single"},
            {"id": str(uuid4()), "title": "An EP", "primary-type": "EP"},
        ]

        result = await self.service.search_albums("A Single")

        self.assertEqual(result, [])
        self.album_repository.get_by_mbids.assert_not_awaited()

    async def test_search_albums_ignores_non_dict_and_invalid_mbid_results(self):
        self.musicbrainz.search.return_value = [
            None,
            {"id": "not-a-uuid", "title": "Invalid Album", "primary-type": "Album"},
        ]
        self.album_repository.get_by_mbids.return_value = []

        result = await self.service.search_albums("Invalid Album")

        self.assertEqual(result, [])
        self.album_repository.get_by_mbids.assert_awaited_once_with(["not-a-uuid"])

    async def test_get_albums_by_artist_forwards_artist_identifier(self):
        artist_id = uuid4()
        expected = [SimpleNamespace(id=uuid4())]
        self.album_repository.get_by_artist.return_value = expected

        result = await self.service.get_albums_by_artist(artist_id)

        self.assertIs(result, expected)
        self.album_repository.get_by_artist.assert_awaited_once_with(artist_id)

    async def test_get_all_albums_forwards_pagination(self):
        expected = [SimpleNamespace(id=uuid4())]
        self.album_repository.get_all.return_value = expected

        result = await self.service.get_all_albums(limit=17, offset=34)

        self.assertIs(result, expected)
        self.album_repository.get_all.assert_awaited_once_with(17, 34)


if __name__ == "__main__":
    unittest.main()
