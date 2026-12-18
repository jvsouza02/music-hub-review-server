from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from src.domain.user.exceptions import EmailAlreadyInUseException
from src.infrastructure.database.user.repository import UserRepository


class UserRepositoryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Mock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.refresh = AsyncMock()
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
            value for value in compiled.params.values() if isinstance(value, list)
        )
        self.assertEqual(bound_user_ids, [first_id, second_id])

    async def test_get_by_ids_skips_database_for_empty_input(self):
        users = await self.repository.get_by_ids([])

        self.assertEqual(users, [])
        self.session.execute.assert_not_awaited()

    async def test_save_persists_and_returns_user(self):
        user = Mock()
        user_model = Mock()
        expected_user = Mock()

        with (
            patch(
                "src.infrastructure.database.user.repository.UserMapper.to_model",
                return_value=user_model,
            ) as to_model,
            patch(
                "src.infrastructure.database.user.repository.UserMapper.to_entity",
                return_value=expected_user,
            ) as to_entity,
        ):
            result = await self.repository.save(user)

        self.assertIs(result, expected_user)
        to_model.assert_called_once_with(user)
        self.session.add.assert_called_once_with(user_model)
        self.session.flush.assert_awaited_once_with()
        self.session.refresh.assert_awaited_once_with(user_model)
        to_entity.assert_called_once_with(user_model)

    async def test_save_translates_integrity_error(self):
        user = Mock()
        user_model = Mock()
        original_error = IntegrityError(
            "INSERT INTO users",
            {},
            Exception("duplicate email"),
        )
        self.session.flush.side_effect = original_error

        with (
            patch(
                "src.infrastructure.database.user.repository.UserMapper.to_model",
                return_value=user_model,
            ),
            self.assertRaises(EmailAlreadyInUseException) as context,
        ):
            await self.repository.save(user)

        self.assertIs(context.exception.__cause__, original_error)
        self.session.add.assert_called_once_with(user_model)
        self.session.refresh.assert_not_awaited()

    async def test_get_by_id_returns_mapped_user(self):
        user_id = uuid4()
        user_model = Mock()
        expected_user = Mock()
        result = Mock()
        result.scalar_one_or_none.return_value = user_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.user.repository.UserMapper.to_entity",
            return_value=expected_user,
        ) as to_entity:
            user = await self.repository.get_by_id(user_id)

        self.assertIs(user, expected_user)
        to_entity.assert_called_once_with(model=user_model)

        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        self.assertIn("users.id =", str(compiled))
        self.assertIn(user_id, compiled.params.values())

    async def test_get_by_id_returns_none_when_user_does_not_exist(self):
        result = Mock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        user = await self.repository.get_by_id(uuid4())

        self.assertIsNone(user)

    async def test_get_by_email_returns_mapped_user(self):
        user_model = Mock()
        expected_user = Mock()
        result = Mock()
        result.scalar_one_or_none.return_value = user_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.user.repository.UserMapper.to_entity",
            return_value=expected_user,
        ) as to_entity:
            user = await self.repository.get_by_email("user@example.com")

        self.assertIs(user, expected_user)
        to_entity.assert_called_once_with(model=user_model)

        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        self.assertIn("users.email =", str(compiled))
        self.assertIn("user@example.com", compiled.params.values())

    async def test_get_by_email_returns_none_when_user_does_not_exist(self):
        result = Mock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        user = await self.repository.get_by_email("missing@example.com")

        self.assertIsNone(user)

    async def test_get_all_returns_mapped_users(self):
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
        ) as to_entity:
            users = await self.repository.get_all()

        self.assertEqual(users, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)
        to_entity.assert_any_call(model=first_model)
        to_entity.assert_any_call(model=second_model)
        self.session.execute.assert_awaited_once()

    async def test_update_returns_none_for_empty_data(self):
        result = await self.repository.update(uuid4(), {})

        self.assertIsNone(result)
        self.session.execute.assert_not_awaited()

    async def test_update_returns_mapped_user(self):
        user_id = uuid4()
        updated_model = Mock()
        expected_user = Mock()
        result = Mock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.user.repository.UserMapper.to_entity",
            return_value=expected_user,
        ) as to_entity:
            user = await self.repository.update(
                user_id,
                {"username": "Updated"},
            )

        self.assertIs(user, expected_user)
        to_entity.assert_called_once_with(updated_model)

        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)

        self.assertIn("UPDATE users SET username=", sql)
        self.assertIn("WHERE users.id =", sql)
        self.assertEqual(compiled.params["username"], "Updated")
        self.assertIn(user_id, compiled.params.values())

    async def test_update_returns_none_when_user_does_not_exist(self):
        result = Mock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        user = await self.repository.update(
            uuid4(),
            {"username": "Updated"},
        )

        self.assertIsNone(user)

    async def test_update_translates_integrity_error(self):
        original_error = IntegrityError(
            "UPDATE users",
            {},
            Exception("duplicate email"),
        )
        self.session.execute.side_effect = original_error

        with self.assertRaises(EmailAlreadyInUseException) as context:
            await self.repository.update(
                uuid4(),
                {"email": "existing@example.com"},
            )

        self.assertIs(context.exception.__cause__, original_error)

    async def test_delete_returns_true_when_user_is_deleted(self):
        result = Mock()
        result.rowcount = 1
        self.session.execute.return_value = result
        user_id = uuid4()

        deleted = await self.repository.delete(user_id)

        self.assertTrue(deleted)
        self.session.execute.assert_awaited_once()

        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        self.assertIn("DELETE FROM users WHERE users.id =", str(compiled))
        self.assertIn(user_id, compiled.params.values())

    async def test_delete_returns_false_when_user_does_not_exist(self):
        result = Mock()
        result.rowcount = 0
        self.session.execute.return_value = result

        deleted = await self.repository.delete(uuid4())

        self.assertFalse(deleted)


if __name__ == "__main__":
    import unittest

    unittest.main()
