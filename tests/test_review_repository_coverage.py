from datetime import UTC, datetime
from decimal import Decimal
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.infrastructure.database.review.repository import ReviewRepository


class ReviewRepositoryCoverageTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Mock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.repository = ReviewRepository(self.session)

        self.review_id = uuid4()
        self.user_id = uuid4()
        self.track_id = uuid4()
        self.second_track_id = uuid4()

    def compile_statement(self):
        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        return str(compiled), compiled.params

    async def test_get_score_summaries_returns_empty_for_empty_input(self):
        result = await self.repository.get_score_summaries_by_track_ids([])

        self.assertEqual(result, {})
        self.session.execute.assert_not_awaited()

    async def test_get_score_summaries_returns_aggregated_values(self):
        result = Mock()
        result.all.return_value = [
            (self.track_id, Decimal("8.5"), 2),
            (self.second_track_id, Decimal("12.0"), 3),
        ]
        self.session.execute.return_value = result

        summaries = await self.repository.get_score_summaries_by_track_ids(
            [self.track_id, self.second_track_id]
        )

        self.assertEqual(
            summaries,
            {
                self.track_id: (Decimal("8.5"), 2),
                self.second_track_id: (Decimal("12.0"), 3),
            },
        )

        sql, params = self.compile_statement()
        self.assertIn("sum(reviews.score)", sql)
        self.assertIn("count(reviews.id)", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn("GROUP BY reviews.track_id", sql)

        bound_ids = next(value for value in params.values() if isinstance(value, list))
        self.assertEqual(
            set(bound_ids),
            {self.track_id, self.second_track_id},
        )

    async def test_get_recent_handles_review_without_author(self):
        created_at = datetime.now(UTC)

        row = {
            "review_id": self.review_id,
            "review_score": Decimal("4.5"),
            "review_body": "Great track.",
            "review_created_at": created_at,
            "author_id": None,
            "author_username": None,
            "track_id": self.track_id,
            "track_mbid": str(uuid4()),
            "track_title": "Numb",
            "album_title": None,
            "album_mbid": None,
            "artist_name": None,
            "artist_mbid": None,
        }

        result = Mock()
        result.mappings.return_value.all.return_value = [row]
        self.session.execute.return_value = result

        reviews = await self.repository.get_recent(limit=10, offset=5)

        self.assertEqual(len(reviews), 1)
        self.assertIsNone(reviews[0].author)
        self.assertEqual(reviews[0].score, 4.5)
        self.assertEqual(reviews[0].track.title, "Numb")
        self.assertIsNone(reviews[0].track.album_title)

        sql, params = self.compile_statement()
        self.assertIn("LEFT OUTER JOIN", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn(10, params.values())
        self.assertIn(5, params.values())

    async def test_get_by_id_returns_mapped_review(self):
        model = Mock()
        expected = Mock()

        result = Mock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity",
            return_value=expected,
        ) as to_entity:
            review = await self.repository.get_by_id(self.review_id)

        self.assertIs(review, expected)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("reviews.id =", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn(self.review_id, params.values())

    async def test_get_by_id_returns_none_when_missing(self):
        result = Mock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity"
        ) as to_entity:
            review = await self.repository.get_by_id(self.review_id)

        self.assertIsNone(review)
        to_entity.assert_not_called()

    async def test_get_by_user_returns_mapped_reviews(self):
        first_model = Mock()
        second_model = Mock()

        result = Mock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            reviews = await self.repository.get_by_user(
                self.user_id,
                limit=10,
                offset=20,
            )

        self.assertEqual(reviews, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("reviews.user_id =", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn("ORDER BY reviews.created_at DESC", sql)
        self.assertIn(self.user_id, params.values())
        self.assertIn(10, params.values())
        self.assertIn(20, params.values())

    async def test_get_by_track_returns_mapped_reviews(self):
        first_model = Mock()
        second_model = Mock()

        result = Mock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            reviews = await self.repository.get_by_track(
                self.track_id,
                limit=15,
                offset=30,
            )

        self.assertEqual(reviews, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("reviews.track_id =", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn("ORDER BY reviews.created_at DESC", sql)
        self.assertIn(self.track_id, params.values())
        self.assertIn(15, params.values())
        self.assertIn(30, params.values())

    async def test_get_by_user_and_track_returns_mapped_review(self):
        model = Mock()
        expected = Mock()

        result = Mock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity",
            return_value=expected,
        ) as to_entity:
            review = await self.repository.get_by_user_and_track(
                self.user_id,
                self.track_id,
            )

        self.assertIs(review, expected)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("reviews.user_id =", sql)
        self.assertIn("reviews.track_id =", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn(self.user_id, params.values())
        self.assertIn(self.track_id, params.values())

    async def test_get_by_user_and_track_returns_none_when_missing(self):
        result = Mock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity"
        ) as to_entity:
            review = await self.repository.get_by_user_and_track(
                self.user_id,
                self.track_id,
            )

        self.assertIsNone(review)
        to_entity.assert_not_called()

    async def test_update_returns_none_for_empty_data(self):
        review = await self.repository.update(self.review_id, {})

        self.assertIsNone(review)
        self.session.execute.assert_not_awaited()

    async def test_update_returns_mapped_review(self):
        updated_model = Mock()
        expected = Mock()

        result = Mock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.review.repository.ReviewMapper.to_entity",
            return_value=expected,
        ) as to_entity:
            review = await self.repository.update(
                self.review_id,
                {"body": "Updated review body"},
            )

        self.assertIs(review, expected)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()
        self.assertIn("UPDATE reviews", sql)
        self.assertIn("reviews.id =", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn("RETURNING reviews.id", sql)
        self.assertEqual(params["body"], "Updated review body")
        self.assertIn(self.review_id, params.values())


if __name__ == "__main__":
    import unittest

    unittest.main()
