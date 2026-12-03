from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.infrastructure.database.review.model import ReviewModel
from src.infrastructure.database.review.repository import ReviewRepository


class ReviewRepositoryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Mock()
        self.session.execute = AsyncMock()
        self.session.commit = AsyncMock()

        self.repository = ReviewRepository(self.session)
        self.review_id = uuid4()

    def test_review_uses_partial_unique_index(self):
        index = next(
            (
                item
                for item in ReviewModel.__table__.indexes
                if item.name == "uq_review_user_track_active"
            ),
            None,
        )

        self.assertIsNotNone(index)
        self.assertTrue(index.unique)

        column_names = [column.name for column in index.columns]

        self.assertEqual(
            column_names,
            ["user_id", "track_id"],
        )

        condition = index.dialect_options["postgresql"]["where"]

        self.assertEqual(
            str(condition),
            "is_active IS TRUE",
        )

    async def test_delete_uses_correct_id_and_only_active_reviews(self):
        self.session.execute.return_value = SimpleNamespace(rowcount=1)

        result = await self.repository.delete(self.review_id)

        self.assertTrue(result)

        statement = self.session.execute.await_args.args[0]

        compiled = str(
            statement.compile(
                dialect=postgresql.dialect(),
            )
        )

        self.assertIn("reviews.id =", compiled)
        self.assertIn("reviews.is_active IS true", compiled)

        self.session.commit.assert_awaited_once()

    async def test_delete_returns_false_when_review_is_not_active(self):
        self.session.execute.return_value = SimpleNamespace(rowcount=0)

        result = await self.repository.delete(self.review_id)

        self.assertFalse(result)

    async def test_update_only_targets_active_reviews(self):
        result = Mock()
        result.scalar_one_or_none.return_value = None

        self.session.execute.return_value = result

        updated = await self.repository.update(
            self.review_id,
            {"score": 4.5},
        )

        self.assertIsNone(updated)

        statement = self.session.execute.await_args.args[0]

        compiled = str(
            statement.compile(
                dialect=postgresql.dialect(),
            )
        )

        self.assertIn("reviews.id =", compiled)
        self.assertIn("reviews.is_active IS true", compiled)

        self.session.commit.assert_awaited_once()