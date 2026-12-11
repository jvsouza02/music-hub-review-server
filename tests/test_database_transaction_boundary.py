import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from src.infrastructure.database import connection


class DatabaseTransactionBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def make_session_context(self):
        session = MagicMock()
        session.commit = AsyncMock()
        session.rollback = AsyncMock()

        context_manager = MagicMock()
        context_manager.__aenter__ = AsyncMock(return_value=session)
        context_manager.__aexit__ = AsyncMock(return_value=False)
        return session, context_manager

    async def test_commits_after_dependency_finishes_successfully(self):
        session, context_manager = self.make_session_context()

        with patch.object(
            connection,
            "AsyncSessionLocal",
            return_value=context_manager,
        ):
            dependency = connection.get_db()
            yielded_session = await anext(dependency)
            self.assertIs(yielded_session, session)

            with self.assertRaises(StopAsyncIteration):
                await anext(dependency)

        session.commit.assert_awaited_once()
        session.rollback.assert_not_awaited()
        context_manager.__aenter__.assert_awaited_once()
        context_manager.__aexit__.assert_awaited_once_with(None, None, None)

    async def test_rolls_back_and_reraises_when_dependency_consumer_fails(self):
        session, context_manager = self.make_session_context()

        with patch.object(
            connection,
            "AsyncSessionLocal",
            return_value=context_manager,
        ):
            dependency = connection.get_db()
            yielded_session = await anext(dependency)
            self.assertIs(yielded_session, session)

            with self.assertRaisesRegex(RuntimeError, "route failed"):
                await dependency.athrow(RuntimeError("route failed"))

        session.commit.assert_not_awaited()
        session.rollback.assert_awaited_once()
        context_manager.__aexit__.assert_awaited_once()
        exit_args = context_manager.__aexit__.await_args.args
        self.assertIs(exit_args[0], RuntimeError)
        self.assertIsInstance(exit_args[1], RuntimeError)


if __name__ == "__main__":
    unittest.main()
