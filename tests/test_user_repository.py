from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.infrastructure.database.user.repository import UserRepository


class UserRepositoryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Mock()
        self.session.execute = AsyncMock()
        self.repository = UserRepository(self.session)

    async def test_get_by_ids_returns_only_requested_users(self):
        first_id = uuid4()
        second_id = uuid4()
        first_model = Mock()
        second_model = Mock()
        result = Mock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.user.repository.UserMapper.to_entity",
            side_effect=["first", "second"],
        ):
            users = await self.repository.get_by_ids([first_id, second_id])

        self.assertEqual(users, ["first", "second"])
        self.session.execute.assert_awaited_once()

        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)

        self.assertIn("users.id IN", sql)
        bound_user_ids = next(
            value
            for value in compiled.params.values()
            if isinstance(value, list)
        )
        self.assertEqual(bound_user_ids, [first_id, second_id])

    async def test_get_by_ids_skips_database_for_empty_input(self):
        users = await self.repository.get_by_ids([])

        self.assertEqual(users, [])
        self.session.execute.assert_not_awaited()


if __name__ == "__main__":
    import unittest

    unittest.main()
