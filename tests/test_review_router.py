from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.presentation.api.v1.review.deps import get_review_service
from src.presentation.api.v1.review.router import review_router


class ReviewRouterTests(IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.app = FastAPI()

        self.app.include_router(
            review_router,
            prefix="/api/v1",
        )

        self.album_id = uuid4()
        self.track_id = uuid4()
        self.user_id = uuid4()
        self.review_id = uuid4()

        self.review_service = Mock()

        self.review_service.get_review_by_album = AsyncMock(
            return_value=[]
        )
        self.review_service.get_recent_reviews = AsyncMock(return_value=[])

        self.app.dependency_overrides[get_review_service] = (
            lambda: self.review_service
        )

        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.app.dependency_overrides.clear()

    def create_review_response(self):
        return {
            "id": str(self.review_id),
            "user_id": str(self.user_id),
            "track_id": str(self.track_id),
            "score": 4.5,
            "body": "Excellent track!",
            "created_at": "2026-12-04T12:00:00Z",
            "updated_at": "2026-12-04T12:00:00Z",
        }

    async def test_lists_recent_community_reviews(self):
        created_at = "2026-12-13T12:00:00Z"
        expected_reviews = [
            {
                "id": str(self.review_id),
                "score": 4.5,
                "body": "Excellent track!",
                "created_at": created_at,
                "author": {
                    "id": str(self.user_id),
                    "username": "MusicFan",
                },
                "track": {
                    "id": str(self.track_id),
                    "mbid": str(uuid4()),
                    "title": "Numb",
                    "album_title": "Meteora",
                    "album_mbid": str(uuid4()),
                    "artist_name": "Linkin Park",
                    "artist_mbid": str(uuid4()),
                },
            },
        ]
        self.review_service.get_recent_reviews.return_value = expected_reviews

        response = await self.client.get(
            "/api/v1/reviews/recent",
            params={"limit": 6, "offset": 12},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected_reviews)
        self.review_service.get_recent_reviews.assert_awaited_once_with(
            limit=6,
            offset=12,
        )

    async def test_rejects_invalid_recent_review_pagination(self):
        for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}):
            with self.subTest(params=params):
                response = await self.client.get(
                    "/api/v1/reviews/recent",
                    params=params,
                )
                self.assertEqual(response.status_code, 422)

        self.review_service.get_recent_reviews.assert_not_awaited()

    async def test_lists_album_reviews(self):
        expected_reviews = [
            self.create_review_response(),
        ]

        self.review_service.get_review_by_album.return_value = (
            expected_reviews
        )

        response = await self.client.get(
            f"/api/v1/reviews/album/{self.album_id}",
            params={
                "limit": 25,
                "offset": 10,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected_reviews)

        self.review_service.get_review_by_album.assert_awaited_once_with(
            self.album_id,
            25,
            10,
        )

    async def test_uses_default_pagination(self):
        response = await self.client.get(
            f"/api/v1/reviews/album/{self.album_id}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

        self.review_service.get_review_by_album.assert_awaited_once_with(
            self.album_id,
            20,
            0,
        )

    async def test_rejects_invalid_album_id(self):
        response = await self.client.get(
            "/api/v1/reviews/album/invalid-uuid",
        )

        self.assertEqual(response.status_code, 422)

        self.review_service.get_review_by_album.assert_not_awaited()

    async def test_rejects_invalid_limit(self):
        invalid_limits = [0, 101, -1]

        for limit in invalid_limits:
            with self.subTest(limit=limit):
                response = await self.client.get(
                    f"/api/v1/reviews/album/{self.album_id}",
                    params={
                        "limit": limit,
                    },
                )

                self.assertEqual(response.status_code, 422)

        self.review_service.get_review_by_album.assert_not_awaited()

    async def test_rejects_negative_offset(self):
        response = await self.client.get(
            f"/api/v1/reviews/album/{self.album_id}",
            params={
                "offset": -1,
            },
        )

        self.assertEqual(response.status_code, 422)

        self.review_service.get_review_by_album.assert_not_awaited()


if __name__ == "__main__":
    import unittest

    unittest.main()