from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.application.track.services import TrackService
from src.domain.track.exceptions import TrackNotFoundException
from src.domain.track.repository import ITrackRepository


class TrackServiceEdgeCaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.repository = MagicMock()
        self.repository.get_by_id_with_album_mbid = AsyncMock(return_value=None)
        self.repository.get_by_mbids_with_album_mbids = AsyncMock(return_value=[])
        self.repository.search_local = AsyncMock(return_value=[])
        self.repository.get_by_album_with_album_mbid = AsyncMock(return_value=[])
        self.repository.get_all_with_album_mbids = AsyncMock(return_value=[])

        self.musicbrainz = MagicMock()
        self.musicbrainz.get_recording = AsyncMock(return_value=None)
        self.musicbrainz.search = AsyncMock(return_value=[])

        self.service = TrackService(
            cast(ITrackRepository, self.repository),
            cast(IMusicBrainzClient, self.musicbrainz),
        )

    async def test_get_track_by_id_raises_when_track_is_missing(self) -> None:
        with self.assertRaises(TrackNotFoundException):
            await self.service.get_track_by_id(uuid4())

    async def test_get_track_by_mbid_raises_when_musicbrainz_has_no_recording(
        self,
    ) -> None:
        with self.assertRaises(TrackNotFoundException):
            await self.service.get_track_by_mbid(str(uuid4()))

        self.repository.get_by_mbids_with_album_mbids.assert_not_awaited()

    async def test_get_track_by_mbid_extracts_artist_credit_and_track_position(
        self,
    ) -> None:
        track_mbid = str(uuid4())
        release_group_mbid = str(uuid4())
        self.musicbrainz.get_recording.return_value = {
            "id": track_mbid,
            "title": "Test Recording",
            "artist-credit": [
                {"artist": {"name": "Artist One"}, "joinphrase": " & "},
                {"name": "Artist Two"},
            ],
            "releases": [
                {
                    "title": "Test Album",
                    "release-group": {"id": release_group_mbid},
                    "media": [
                        {
                            "tracks": [
                                {
                                    "recording": {"id": track_mbid},
                                    "position": "3",
                                }
                            ]
                        }
                    ],
                }
            ],
            "length": 210000,
        }

        result = await self.service.get_track_by_mbid(track_mbid)

        self.assertEqual(result["artist_name"], "Artist One & Artist Two")
        self.assertEqual(result["position"], 3)
        self.assertEqual(result["album_title"], "Test Album")
        self.assertEqual(result["album_mbid"], release_group_mbid)
        self.assertEqual(result["duration_ms"], 210000)
        self.assertIsNone(result["id"])
        self.assertIsNone(result["album_id"])
        self.assertIsNone(result["average_score"])
        self.assertEqual(result["review_count"], 0)

    async def test_get_track_by_mbid_uses_track_list_and_number_fallback(self) -> None:
        track_mbid = str(uuid4())
        self.musicbrainz.get_recording.return_value = {
            "id": track_mbid,
            "title": "Recording",
            "releases": [
                {
                    "media": [
                        {
                            "track-list": [
                                {
                                    "recording": {"id": track_mbid},
                                    "position": None,
                                    "number": "7",
                                }
                            ]
                        }
                    ]
                }
            ],
        }

        result = await self.service.get_track_by_mbid(track_mbid)

        self.assertEqual(result["position"], 7)
        self.assertEqual(result["artist_name"], "Unknown Artist")

    async def test_get_track_by_mbid_ignores_unparseable_position(self) -> None:
        track_mbid = str(uuid4())
        self.musicbrainz.get_recording.return_value = {
            "id": track_mbid,
            "title": "Recording",
            "artist-credit": [],
            "releases": [
                {
                    "media": [
                        {
                            "tracks": [
                                {
                                    "recording": {"id": track_mbid},
                                    "position": "not-a-number",
                                }
                            ]
                        }
                    ]
                }
            ],
        }

        result = await self.service.get_track_by_mbid(track_mbid)

        self.assertIsNone(result["position"])

    async def test_search_local_tracks_returns_empty_for_blank_query(self) -> None:
        result = await self.service.search_local_tracks("   ")

        self.assertEqual(result, [])
        self.repository.search_local.assert_not_awaited()

    async def test_search_local_tracks_handles_missing_average_score(self) -> None:
        local_track = SimpleNamespace(
            mbid=str(uuid4()),
            title="Local Recording",
            average_score=None,
            review_count=0,
        )
        self.repository.search_local.return_value = [
            (local_track, None, None, "Local Artist")
        ]

        result = await self.service.search_local_tracks("  Local   Artist  ")

        self.repository.search_local.assert_awaited_once_with("Local Artist", limit=25)
        self.assertEqual(result[0]["artist_name"], "Local Artist")
        self.assertIsNone(result[0]["average_score"])
        self.assertEqual(result[0]["review_count"], 0)

    async def test_search_tracks_returns_empty_when_musicbrainz_has_no_results(
        self,
    ) -> None:
        result = await self.service.search_tracks("A Valid Query")

        self.assertEqual(result, [])
        self.repository.get_by_mbids_with_album_mbids.assert_not_awaited()

    async def test_search_tracks_keeps_results_when_no_exact_match_exists(self) -> None:
        first_mbid = str(uuid4())
        second_mbid = str(uuid4())
        self.musicbrainz.search.return_value = [
            {"id": first_mbid, "title": "Unrelated One", "artist-credit": []},
            {"id": second_mbid, "title": "Unrelated Two"},
        ]

        result = await self.service.search_tracks("No Matching Text")

        self.assertEqual([item["mbid"] for item in result], [first_mbid, second_mbid])
        self.assertEqual(result[0]["artist_name"], "Unknown Artist")
        self.assertEqual(result[0]["album_title"], "Single/Unknown")
        self.assertIsNone(result[0]["album_mbid"])
        self.assertIsNone(result[0]["average_score"])
        self.assertEqual(result[0]["review_count"], 0)

    async def test_search_tracks_uses_release_group_list_when_release_lacks_it(
        self,
    ) -> None:
        track_mbid = str(uuid4())
        release_group_mbid = str(uuid4())
        self.musicbrainz.search.return_value = [
            {
                "id": track_mbid,
                "title": "External Recording",
                "artist-credit": [{"name": "External Artist"}],
                "releases": [{"title": "External Release"}],
                "release-groups": [{"id": release_group_mbid}],
            }
        ]

        result = await self.service.search_tracks("External Recording")

        self.assertEqual(result[0]["album_mbid"], release_group_mbid)
        self.assertEqual(result[0]["album_title"], "External Release")

    def test_extract_release_group_mbid_skips_malformed_and_invalid_candidates(
        self,
    ) -> None:
        valid_mbid = str(uuid4())
        result = TrackService._extract_release_group_mbid(
            releases=[
                None,
                {"release-group": "not-an-object"},
                {"release-group": {"id": "invalid-mbid"}},
                {"release-group": {"id": valid_mbid}},
            ],
            release_groups=None,
        )

        self.assertEqual(result, valid_mbid)

    def test_extract_release_group_mbid_accepts_release_groups_fallback(self) -> None:
        valid_mbid = str(uuid4())
        result = TrackService._extract_release_group_mbid(
            releases=None,
            release_groups=[None, {"id": 123}, {"id": valid_mbid}],
        )

        self.assertEqual(result, valid_mbid)

    def test_extract_release_group_mbid_returns_none_without_valid_candidate(
        self,
    ) -> None:
        result = TrackService._extract_release_group_mbid(
            releases={"id": str(uuid4())},
            release_groups=({"id": str(uuid4())},),
        )

        self.assertIsNone(result)

    def test_extract_artist_name_uses_artist_fallback_and_join_phrases(self) -> None:
        result = TrackService._extract_artist_name(
            [
                None,
                "malformed-credit",
                {"artist": {"name": "Artist One"}, "joinphrase": " feat. "},
                {"name": "Artist Two"},
            ]
        )

        self.assertEqual(result, "Artist One feat. Artist Two")

    def test_extract_artist_name_returns_unknown_for_empty_or_invalid_credits(
        self,
    ) -> None:
        self.assertEqual(TrackService._extract_artist_name([]), "Unknown Artist")
        self.assertEqual(
            TrackService._extract_artist_name([None, "invalid", {}]),
            "Unknown Artist",
        )


if __name__ == "__main__":
    unittest.main()
