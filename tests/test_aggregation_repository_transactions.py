import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.infrastructure.database.album.repository import AlbumRepository
from src.infrastructure.database.artist.repository import ArtistRepository
from src.infrastructure.database.track.repository import TrackRepository


class AggregationRepositoryTransactionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.commit = AsyncMock()
        self.session.rollback = AsyncMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = None

        self.session.execute.return_value = result

    async def test_track_aggregation_does_not_commit_or_rollback(self):
        repository = TrackRepository(self.session)

        result = await repository.update_aggregation(
            uuid4(),
            average_score=Decimal("4.5"),
            review_count=3,
        )

        self.assertIsNone(result)
        self.session.execute.assert_awaited_once()
        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_album_aggregation_does_not_commit_or_rollback(self):
        repository = AlbumRepository(self.session)

        result = await repository.update_aggregation(
            uuid4(),
            average_score=Decimal("4.5"),
            review_count=3,
        )

        self.assertIsNone(result)
        self.session.execute.assert_awaited_once()
        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_artist_aggregation_does_not_commit_or_rollback(self):
        repository = ArtistRepository(self.session)

        result = await repository.update_aggregation(
            uuid4(),
            average_score=Decimal("4.5"),
            review_count=2,
        )

        self.assertIsNone(result)
        self.session.execute.assert_awaited_once()
        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
