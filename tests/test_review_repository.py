from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from sqlalchemy import Table
from sqlalchemy.dialects import postgresql

from src.domain.review.community_review import CommunityReview
from src.infrastructure.database.review.model import ReviewModel
from src.infrastructure.database.review.repository import ReviewRepository


class ReviewRepositoryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = Mock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.commit = AsyncMock()
        self.session.rollback = AsyncMock()

        self.repository = ReviewRepository(self.session)
        self.review_id = uuid4()

    def test_review_uses_partial_unique_index(self):
        table = cast(Table, ReviewModel.__table__)

        index = next(
            (
                item
                for item in table.indexes
                if item.name == "uq_review_user_track_active"
            ),
            None,
        )

        self.assertIsNotNone(index)
        assert index is not None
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

    async def test_save_flushes_without_committing(self):
        review = Mock()
        review_model = Mock()
        expected_entity = Mock()

        with (
            patch(
                "src.infrastructure.database.review.repository.ReviewMapper.to_model",
                return_value=review_model,
            ),
            patch(
                "src.infrastructure.database.review.repository.ReviewMapper.to_entity",
                return_value=expected_entity,
            ),
        ):
            result = await self.repository.save(review)

        self.assertIs(result, expected_entity)

        self.session.add.assert_called_once_with(review_model)
        self.session.flush.assert_awaited_once()

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_delete_uses_correct_id_and_only_active_reviews(self):
        self.session.execute.return_value = SimpleNamespace(
            rowcount=1,
        )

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

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_delete_returns_false_when_review_is_not_active(self):
        self.session.execute.return_value = SimpleNamespace(
            rowcount=0,
        )

        result = await self.repository.delete(self.review_id)

        self.assertFalse(result)

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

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

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_get_recent_returns_review_author_and_track_in_one_query(self):
        review_id = uuid4()
        user_id = uuid4()
        track_id = uuid4()
        track_mbid = str(uuid4())
        album_mbid = str(uuid4())
        artist_mbid = str(uuid4())
        created_at = datetime.now(UTC)

        row = {
            "review_id": review_id,
            "review_score": 4.5,
            "review_body": "Great track.",
            "review_created_at": created_at,
            "author_id": user_id,
            "author_username": "MusicFan",
            "track_id": track_id,
            "track_mbid": track_mbid,
            "track_title": "Numb",
            "album_title": "Meteora",
            "album_mbid": album_mbid,
            "artist_name": "Linkin Park",
            "artist_mbid": artist_mbid,
        }

        result = Mock()
        result.mappings.return_value.all.return_value = [row]
        self.session.execute.return_value = result

        reviews = await self.repository.get_recent(limit=6, offset=0)

        self.assertEqual(len(reviews), 1)
        self.assertIsInstance(reviews[0], CommunityReview)
        author = reviews[0].author
        self.assertIsNotNone(author)
        assert author is not None
        self.assertEqual(author.username, "MusicFan")
        self.assertEqual(reviews[0].track.title, "Numb")
        self.assertEqual(reviews[0].track.artist_name, "Linkin Park")
        self.assertEqual(reviews[0].track.album_title, "Meteora")

        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)

        self.assertIn("JOIN users", sql)
        self.assertIn("JOIN tracks", sql)
        self.assertIn("album_tracks", sql)
        self.assertIn("DISTINCT ON (album_tracks.track_id)", sql)
        self.assertIn("reviews.is_active IS true", sql)
        self.assertIn("ORDER BY reviews.created_at DESC, reviews.id DESC", sql)
        self.assertIn(6, compiled.params.values())

    async def test_get_by_album_uses_album_track_associations(self):
        album_id = uuid4()
        limit = 25
        offset = 50

        result = Mock()
        result.scalars.return_value.all.return_value = []

        self.session.execute.return_value = result

        reviews = await self.repository.get_by_album(
            album_id=album_id,
            limit=limit,
            offset=offset,
        )

        self.assertEqual(reviews, [])

        self.session.execute.assert_awaited_once()

        statement = self.session.execute.await_args.args[0]

        compiled_statement = statement.compile(
            dialect=postgresql.dialect(),
        )

        sql = str(compiled_statement)
        params = compiled_statement.params

        self.assertIn("album_tracks.track_id", sql)
        self.assertIn("album_tracks.album_id =", sql)
        self.assertIn("reviews.track_id IN (SELECT", sql)
        self.assertIn("reviews.is_active IS true", sql)

        self.assertIn(
            "ORDER BY reviews.created_at DESC, reviews.id DESC",
            sql,
        )

        self.assertIn("LIMIT", sql)
        self.assertIn("OFFSET", sql)

        self.assertIn(album_id, params.values())
        self.assertIn(limit, params.values())
        self.assertIn(offset, params.values())

        self.assertNotIn("FROM tracks", sql)
        self.assertNotIn("JOIN tracks ON", sql)

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()


if __name__ == "__main__":
    import unittest

    unittest.main()
