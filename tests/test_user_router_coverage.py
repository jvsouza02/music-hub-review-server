import unittest
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from src.domain.user.entity import User
from src.presentation.api.v1.user.router import (
    create_user,
    delete_user,
    get_me,
    get_user,
    get_users,
    update_user,
)
from src.presentation.api.v1.user.schema import UserCreateSchema, UserUpdateSchema


class UserRouterCoverageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user_id = uuid4()
        self.user = User(
            id=self.user_id,
            username="MusicFan",
            email="musicfan@example.com",
            password="not-a-real-password",
        )
        self.user_service = Mock()

    async def test_get_users_maps_service_results_to_response_schemas(self):
        self.user_service.get_users = AsyncMock(return_value=[self.user])

        result = await get_users(self.user_service)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, self.user_id)
        self.assertEqual(result[0].username, "MusicFan")
        self.user_service.get_users.assert_awaited_once_with()

    async def test_get_me_maps_current_user_to_response_schema(self):
        result = await get_me(self.user)

        self.assertEqual(result.id, self.user_id)
        self.assertEqual(result.username, "MusicFan")
        self.assertEqual(result.email, "musicfan@example.com")

    async def test_get_user_delegates_id_and_maps_public_response(self):
        self.user_service.get_user = AsyncMock(return_value=self.user)

        result = await get_user(self.user_id, self.user_service)

        self.assertEqual(result.id, self.user_id)
        self.assertEqual(result.username, "MusicFan")
        self.user_service.get_user.assert_awaited_once_with(self.user_id)

    async def test_create_user_forwards_schema_fields_and_maps_response(self):
        self.user_service.create_user = AsyncMock(return_value=self.user)
        data = UserCreateSchema(
            username="MusicFan",
            email="musicfan@example.com",
            password="not-a-real-password",
        )

        result = await create_user(data, self.user_service)

        self.assertEqual(result.id, self.user_id)
        self.assertEqual(result.username, "MusicFan")
        self.user_service.create_user.assert_awaited_once_with(**data.model_dump())

    async def test_update_user_forwards_only_explicit_fields(self):
        self.user_service.edit_user = AsyncMock(return_value=self.user)
        data = UserUpdateSchema(username="UpdatedFan")

        result = await update_user(self.user_id, data, self.user_service)

        self.assertEqual(result.id, self.user_id)
        self.user_service.edit_user.assert_awaited_once_with(
            self.user_id,
            username="UpdatedFan",
        )

    async def test_delete_user_delegates_user_id(self):
        self.user_service.delete_user = AsyncMock(return_value=None)

        result = await delete_user(self.user_id, self.user_service)

        self.assertIsNone(result)
        self.user_service.delete_user.assert_awaited_once_with(self.user_id)


if __name__ == "__main__":
    unittest.main()
