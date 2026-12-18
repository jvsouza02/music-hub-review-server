import os
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.domain.user.entity import User
from src.presentation.api.v1.auth.deps import get_current_user
from src.presentation.api.v1.rate_limiter import RateLimiter
from src.presentation.api.v1.review.deps import get_review_service
from src.presentation.api.v1.review.router import review_router

os.environ.setdefault("PROJECT_NAME", "Music Hub Review Tests")
os.environ.setdefault("VERSION", "0.1.0")
os.environ.setdefault("DEBUG", "false")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key")
os.environ.setdefault("ADMIN_EMAIL", "test@example.com")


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
        self.current_user = User(
            id=self.user_id,
            username="MusicFan",
            email="musicfan@example.com",
            password="not-a-real-password",
        )

        self.review_service.get_review_by_album = AsyncMock(return_value=[])
        self.review_service.get_recent_reviews = AsyncMock(return_value=[])
        self.review_service.create_review = AsyncMock()
        self.review_service.update_review = AsyncMock()
        self.review_service.delete_review = AsyncMock()

        self.app.dependency_overrides[get_review_service] = lambda: self.review_service
        self.app.dependency_overrides[get_current_user] = lambda: self.current_user

        # Bypass Redis rate limiting in isolated router tests.
        for route in review_router.routes:
            dependant = getattr(route, "dependant", None)
            if dependant is None:
                continue
            for dependency in dependant.dependencies:
                if isinstance(dependency.call, RateLimiter):
                    self.app.dependency_overrides[dependency.call] = lambda: None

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

        self.review_service.get_review_by_album.return_value = expected_reviews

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

    async def test_gets_current_users_review_for_track(self):
        expected_review = self.create_review_response()
        self.review_service.get_review_by_user_and_track = AsyncMock(
            return_value=expected_review
        )

        response = await self.client.get(
            f"/api/v1/reviews/track/{self.track_id}/mine",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected_review)
        self.review_service.get_review_by_user_and_track.assert_awaited_once_with(
            user_id=self.user_id,
            track_id=self.track_id,
        )

    async def test_returns_null_when_current_user_has_not_reviewed_track(self):
        self.review_service.get_review_by_user_and_track = AsyncMock(return_value=None)

        response = await self.client.get(
            f"/api/v1/reviews/track/{self.track_id}/mine",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json())

    async def test_update_route_preserves_explicit_null_comment(self):
        expected_review = self.create_review_response()
        expected_review["body"] = None
        self.review_service.update_review = AsyncMock(
            return_value=(expected_review, 4.5)
        )

        response = await self.client.put(
            f"/api/v1/reviews/id/{self.review_id}",
            json={"new_body": None},
        )

        self.assertEqual(response.status_code, 200)
        self.review_service.update_review.assert_awaited_once_with(
            review_id=self.review_id,
            current_user_id=self.user_id,
            new_score_value=None,
            new_body=None,
            update_body=True,
        )

    async def test_rejects_empty_review_update_payload(self):
        response = await self.client.put(
            f"/api/v1/reviews/id/{self.review_id}",
            json={},
        )

        self.assertEqual(response.status_code, 422)
        self.review_service.update_review.assert_not_awaited()

    async def test_rejects_null_score_in_review_update_payload(self):
        response = await self.client.put(
            f"/api/v1/reviews/id/{self.review_id}",
            json={"new_score_value": None},
        )

        self.assertEqual(response.status_code, 422)
        self.review_service.update_review.assert_not_awaited()

    async def test_creates_review_through_http_route(self):
        expected_review = self.create_review_response()
        self.review_service.create_review = AsyncMock(return_value=expected_review)

        response = await self.client.post(
            "/api/v1/reviews/",
            json={
                "track_mbid": str(uuid4()),
                "score": 4.5,
                "body": "Created through the HTTP endpoint.",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), expected_review)
        self.review_service.create_review.assert_awaited_once()
        await_args = self.review_service.create_review.await_args
        self.assertIsNotNone(await_args)
        assert await_args is not None

        self.assertEqual(
            await_args.kwargs["user_id"],
            self.user_id,
        )

    async def test_deletes_review_through_http_route(self):
        self.review_service.delete_review = AsyncMock(return_value=None)

        response = await self.client.delete(
            f"/api/v1/reviews/id/{self.review_id}",
        )

        self.assertEqual(response.status_code, 204)
        self.review_service.delete_review.assert_awaited_once_with(
            review_id=self.review_id,
            current_user_id=self.user_id,
        )

    async def test_gets_review_by_id_through_http_route(self):
        expected_review = self.create_review_response()
        self.review_service.get_review_by_id = AsyncMock(return_value=expected_review)

        response = await self.client.get(f"/api/v1/reviews/id/{self.review_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected_review)
        self.review_service.get_review_by_id.assert_awaited_once_with(
            review_id=self.review_id
        )

    async def test_lists_reviews_by_user_through_http_route(self):
        expected_reviews = [self.create_review_response()]
        self.review_service.get_review_by_user = AsyncMock(
            return_value=expected_reviews
        )

        response = await self.client.get(
            f"/api/v1/reviews/user/{self.user_id}",
            params={"limit": 7, "offset": 2},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected_reviews)
        self.review_service.get_review_by_user.assert_awaited_once_with(
            user_id=self.user_id,
            limit=7,
            offset=2,
        )

    async def test_lists_reviews_by_track_through_http_route(self):
        expected_reviews = [self.create_review_response()]
        self.review_service.get_review_by_track = AsyncMock(
            return_value=expected_reviews
        )

        response = await self.client.get(
            f"/api/v1/reviews/track/{self.track_id}",
            params={"limit": 9, "offset": 3},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected_reviews)
        self.review_service.get_review_by_track.assert_awaited_once_with(
            track_id=self.track_id,
            limit=9,
            offset=3,
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
