from unittest import TestCase
from uuid import UUID

from src.domain.user.entity import User, UserRole
from src.infrastructure.database.user.mapper import UserMapper
from src.infrastructure.database.user.model import UserModel


class UserMapperTests(TestCase):
    def setUp(self):
        self.user_id = UUID("12345678-1234-5678-1234-567812345678")
        self.user_data = {
            "id": self.user_id,
            "username": "mapper-user",
            "email": "mapper@example.com",
            "password": "hashed-password",
            "role": UserRole.ADMIN,
            "is_active": True,
        }

    def test_to_entity_maps_model_attributes(self):
        model = UserModel(**self.user_data)

        user = UserMapper.to_entity(model)

        self.assertIsInstance(user, User)
        self.assertEqual(user.id, self.user_id)
        self.assertEqual(user.username, "mapper-user")
        self.assertEqual(user.email, "mapper@example.com")
        self.assertEqual(user.password, "hashed-password")
        self.assertIs(user.role, UserRole.ADMIN)
        self.assertTrue(user.is_active)

    def test_to_model_maps_entity_fields(self):
        user = User.model_validate(self.user_data)

        model = UserMapper.to_model(user)

        self.assertIsInstance(model, UserModel)
        self.assertEqual(model.id, self.user_id)
        self.assertEqual(model.username, "mapper-user")
        self.assertEqual(model.email, "mapper@example.com")
        self.assertEqual(model.password, "hashed-password")
        self.assertIs(model.role, UserRole.ADMIN)
        self.assertTrue(model.is_active)

    def test_round_trip_preserves_user_data(self):
        original_user = User.model_validate(self.user_data)

        model = UserMapper.to_model(original_user)
        converted_user = UserMapper.to_entity(model)

        self.assertEqual(converted_user, original_user)


if __name__ == "__main__":
    import unittest

    unittest.main()
