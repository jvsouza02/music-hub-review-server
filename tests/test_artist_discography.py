import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.application.album.services import AlbumService
from src.presentation.api.v1.album.deps import get_album_service
from src.presentation.api.v1.artist.deps import get_artist_service
from src.presentation.api.v1.artist.router import artist_router


class AlbumDiscographyServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.artist_mbid = str(uuid4())

        self.musicbrainz = AsyncMock()
        self.album_repository = AsyncMock()
        self.artist_service = AsyncMock()
        self.track_repository = AsyncMock()
        self.album_track_repository = AsyncMock()

        self.service = AlbumService(
            album_repository=self.album_repository,
            musicbrainz_client=self.musicbrainz,
            artist_service=self.artist_service,
            track_repository=self.track_repository,
            album_track_repository=self.album_track_repository,
        )

    async def test_returns_valid_album_release_groups(self):
        release_group_mbid = str(uuid4())
        single_mbid = str(uuid4())
        invalid_mbid = "invalid-mbid"

        self.musicbrainz.browse_release_groups_by_artist.return_value = [
            {
                "id": release_group_mbid,
                "title": "Hybrid Theory",
                "first-release-date": "2000-10-24",
                "primary-type": "Album",
                "secondary-types": [],
            },
            {
                "id": single_mbid,
                "title": "In the End",
                "first-release-date": "2001-10-09",
                "primary-type": "Single",
                "secondary-types": [],
            },
            {
                "id": invalid_mbid,
                "title": "Invalid Release Group",
                "first-release-date": "2000",
                "primary-type": "Album",
                "secondary-types": [],
            },
            {
                "id": str(uuid4()),
                "title": "   ",
                "first-release-date": "2000",
                "primary-type": "Album",
                "secondary-types": [],
            },
        ]

        result = await self.service.get_artist_discography(
            artist_mbid=self.artist_mbid,
            limit=20,
            offset=0,
        )

        self.assertEqual(
            result,
            [
                {
                    "release_group_mbid": release_group_mbid,
                    "title": "Hybrid Theory",
                    "first_release_date": "2000-10-24",
                    "primary_type": "Album",
                    "secondary_types": [],
                },
            ],
        )

        self.musicbrainz.browse_release_groups_by_artist.assert_awaited_once_with(
            self.artist_mbid,
            limit=20,
            offset=0,
        )

    async def test_preserves_secondary_types_for_live_albums(self):
        release_group_mbid = str(uuid4())

        self.musicbrainz.browse_release_groups_by_artist.return_value = [
            {
                "id": release_group_mbid,
                "title": "Live in Texas",
                "first-release-date": "2003-11-18",
                "primary-type": "Album",
                "secondary-types": ["Live"],
            },
        ]

        result = await self.service.get_artist_discography(
            artist_mbid=self.artist_mbid,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(
            result[0]["secondary_types"],
            ["Live"],
        )

    async def test_normalizes_missing_optional_metadata(self):
        release_group_mbid = str(uuid4())

        self.musicbrainz.browse_release_groups_by_artist.return_value = [
            {
                "id": release_group_mbid,
                "title": "Unknown Release Date",
                "primary-type": "Album",
                "secondary-types": None,
            },
        ]

        result = await self.service.get_artist_discography(
            artist_mbid=self.artist_mbid,
        )

        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]["first_release_date"])
        self.assertEqual(result[0]["secondary_types"], [])

    async def test_removes_duplicate_release_group_ids(self):
        release_group_mbid = str(uuid4())

        self.musicbrainz.browse_release_groups_by_artist.return_value = [
            {
                "id": release_group_mbid,
                "title": "Hybrid Theory",
                "primary-type": "Album",
            },
            {
                "id": release_group_mbid.upper(),
                "title": "Hybrid Theory Duplicate",
                "primary-type": "Album",
            },
        ]

        result = await self.service.get_artist_discography(
            artist_mbid=self.artist_mbid,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "Hybrid Theory")

    async def test_returns_empty_list_when_musicbrainz_returns_invalid_data(self):
        self.musicbrainz.browse_release_groups_by_artist.return_value = None

        result = await self.service.get_artist_discography(
            artist_mbid=self.artist_mbid,
        )

        self.assertEqual(result, [])


class ArtistDiscographyRouterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = FastAPI()

        self.app.include_router(
            artist_router,
            prefix="/api/v1",
        )

        self.artist_id = uuid4()
        self.artist_mbid = str(uuid4())
        self.release_group_mbid = str(uuid4())

        self.artist_service = Mock()
        self.artist_service.get_artist_by_id = AsyncMock(
            return_value=SimpleNamespace(
                id=self.artist_id,
                mbid=self.artist_mbid,
            )
        )

        self.album_service = Mock()
        self.album_service.get_artist_discography = AsyncMock(
            return_value=[
                {
                    "release_group_mbid": self.release_group_mbid,
                    "title": "Hybrid Theory",
                    "first_release_date": "2000-10-24",
                    "primary_type": "Album",
                    "secondary_types": [],
                },
            ]
        )

        self.app.dependency_overrides[get_artist_service] = (
            lambda: self.artist_service
        )

        self.app.dependency_overrides[get_album_service] = (
            lambda: self.album_service
        )

        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.app.dependency_overrides.clear()

    async def test_lists_artist_discography(self):
        response = await self.client.get(
            f"/api/v1/artists/{self.artist_id}/discography",
            params={
                "limit": 25,
                "offset": 10,
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json(),
            [
                {
                    "release_group_mbid": self.release_group_mbid,
                    "title": "Hybrid Theory",
                    "first_release_date": "2000-10-24",
                    "primary_type": "Album",
                    "secondary_types": [],
                },
            ],
        )

        self.artist_service.get_artist_by_id.assert_awaited_once_with(
            self.artist_id
        )

        self.album_service.get_artist_discography.assert_awaited_once_with(
            artist_mbid=self.artist_mbid,
            limit=25,
            offset=10,
        )

    async def test_uses_default_pagination(self):
        response = await self.client.get(
            f"/api/v1/artists/{self.artist_id}/discography",
        )

        self.assertEqual(response.status_code, 200)

        self.album_service.get_artist_discography.assert_awaited_once_with(
            artist_mbid=self.artist_mbid,
            limit=20,
            offset=0,
        )

    async def test_rejects_invalid_limit(self):
        for limit in (0, 101, -1):
            with self.subTest(limit=limit):
                response = await self.client.get(
                    f"/api/v1/artists/{self.artist_id}/discography",
                    params={"limit": limit},
                )

                self.assertEqual(response.status_code, 422)

        self.album_service.get_artist_discography.assert_not_awaited()

    async def test_rejects_negative_offset(self):
        response = await self.client.get(
            f"/api/v1/artists/{self.artist_id}/discography",
            params={"offset": -1},
        )

        self.assertEqual(response.status_code, 422)

        self.album_service.get_artist_discography.assert_not_awaited()

    async def test_rejects_invalid_artist_id(self):
        response = await self.client.get(
            "/api/v1/artists/invalid-uuid/discography",
        )

        self.assertEqual(response.status_code, 422)

        self.artist_service.get_artist_by_id.assert_not_awaited()
        self.album_service.get_artist_discography.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()