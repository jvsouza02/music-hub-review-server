from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.presentation.api.v1.user.deps import get_user_service
from src.presentation.api.v1.user.router import user_router


class PublicUsersRouterTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = FastAPI()
        self.app.include_router(user_router, prefix="/api/v1")

        self.user_service = Mock()
        self.user_service.get_public_users = AsyncMock(return_value=[])
        self.app.dependency_overrides[get_user_service] = lambda: self.user_service

        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.app.dependency_overrides.clear()

    async def test_returns_public_users_for_repeated_ids(self):
        first_id = uuid4()
        second_id = uuid4()
        self.user_service.get_public_users.return_value = [
            SimpleNamespace(id=first_id, username="MusicFan"),
            SimpleNamespace(id=second_id, username="AlbumLover"),
        ]

        response = await self.client.get(
            "/api/v1/users/public",
            params=[
                ("ids", str(first_id)),
                ("ids", str(first_id)),
                ("ids", str(second_id)),
            ],
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            [
                {"id": str(first_id), "username": "MusicFan"},
                {"id": str(second_id), "username": "AlbumLover"},
            ],
        )
        self.user_service.get_public_users.assert_awaited_once_with(
            [first_id, second_id],
        )

    async def test_rejects_missing_or_invalid_ids(self):
        missing = await self.client.get("/api/v1/users/public")
        invalid = await self.client.get(
            "/api/v1/users/public",
            params={"ids": "not-a-uuid"},
        )

        self.assertEqual(missing.status_code, 422)
        self.assertEqual(invalid.status_code, 422)
        self.user_service.get_public_users.assert_not_awaited()

    async def test_limits_batch_to_one_hundred_ids(self):
        params: list[tuple[str, str | float | None]] = [
            ("ids", str(uuid4())) for _ in range(101)
        ]

        response = await self.client.get(
            "/api/v1/users/public",
            params=params,
        )

        self.assertEqual(response.status_code, 422)
        self.user_service.get_public_users.assert_not_awaited()


if __name__ == "__main__":
    import unittest

    unittest.main()
