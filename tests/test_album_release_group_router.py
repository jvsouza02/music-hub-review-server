import unittest
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.presentation.api.v1.album.deps import get_album_service
from src.presentation.api.v1.album.router import album_router


class AlbumReleaseGroupRouterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = FastAPI()

        self.app.include_router(
            album_router,
            prefix="/api/v1",
        )

        self.release_group_mbid = uuid4()
        self.release_mbid = uuid4()
        self.album_id = uuid4()
        self.artist_id = uuid4()
        self.artist_mbid = uuid4()

        self.album_service = Mock()

        self.album_service.get_album_by_release_group_mbid = AsyncMock(
            return_value={
                "id": self.album_id,
                "mbid": str(self.release_mbid),
                "release_group_mbid": str(self.release_group_mbid),
                "artist_id": self.artist_id,
                "artist_mbid": self.artist_mbid,
                "artist_name": "Linkin Park",
                "title": "Hybrid Theory",
                "release_date": "2000-10-24",
                "total_tracks": 12,
                "average_score": None,
                "review_count": 0,
            }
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

    async def test_gets_album_details_using_release_group_mbid(self):
        response = await self.client.get(
            f"/api/v1/albums/release-group/{self.release_group_mbid}",
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(
            data["release_group_mbid"],
            str(self.release_group_mbid),
        )
        self.assertEqual(
            data["mbid"],
            str(self.release_mbid),
        )
        self.assertEqual(data["title"], "Hybrid Theory")
        self.assertEqual(data["artist_name"], "Linkin Park")

        self.album_service.get_album_by_release_group_mbid.assert_awaited_once_with(
            str(self.release_group_mbid)
        )

    async def test_rejects_invalid_release_group_mbid(self):
        response = await self.client.get(
            "/api/v1/albums/release-group/invalid-uuid",
        )

        self.assertEqual(response.status_code, 422)

        self.album_service.get_album_by_release_group_mbid.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()