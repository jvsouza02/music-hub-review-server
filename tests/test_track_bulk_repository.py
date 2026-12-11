import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.domain.track.entity import Track
from src.infrastructure.database.track.model import TrackModel
from src.infrastructure.database.track.repository import TrackRepository


class TrackBulkRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.commit = AsyncMock()
        self.session.rollback = AsyncMock()
        self.session.add_all = MagicMock()
        self.repository = TrackRepository(self.session)

    def make_track(self, *, mbid=None, title="Faint") -> Track:
        return Track(
            mbid=mbid or str(uuid4()),
            title=title,
            duration_ms=180000,
            average_score=Decimal("4.5"),
            review_count=10,
        )

    def make_track_model(self, track: Track) -> TrackModel:
        return TrackModel(
            id=uuid4(),
            mbid=track.mbid,
            title=track.title,
            duration_ms=track.duration_ms,
            average_score=track.average_score,
            review_count=track.review_count,
            album_id=None,
            position=None,
            metadata_updated_at=datetime.now(timezone.utc),
        )

    def make_upsert_result(self, models):
        result = MagicMock()
        result.scalars.return_value.all.return_value = models
        return result

    async def test_saves_unique_recordings_in_one_bulk_operation(self):
        first = self.make_track()
        second = self.make_track()
        first_model = self.make_track_model(first)
        second_model = self.make_track_model(second)
        self.session.execute.return_value = self.make_upsert_result(
            [first_model, second_model]
        )

        saved_tracks = await self.repository.save_many([first, second])

        self.assertEqual(len(saved_tracks), 2)
        self.assertEqual(
            [track.mbid for track in saved_tracks],
            [first.mbid, second.mbid],
        )
        self.session.execute.assert_awaited_once()
        statement = self.session.execute.await_args.args[0]
        self.assertEqual(statement.table.name, "tracks")
        self.session.add_all.assert_not_called()
        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_deduplicates_recordings_by_mbid_before_upsert(self):
        mbid = str(uuid4())
        first = self.make_track(mbid=mbid, title="Original title")
        duplicate = self.make_track(mbid=mbid, title="Duplicate title")
        saved_model = self.make_track_model(first)
        self.session.execute.return_value = self.make_upsert_result([saved_model])

        saved_tracks = await self.repository.save_many([first, duplicate])

        self.assertEqual(len(saved_tracks), 1)
        self.assertEqual(saved_tracks[0].mbid, mbid)
        self.session.execute.assert_awaited_once()
        self.session.commit.assert_not_awaited()

    async def test_empty_list_does_not_execute_database_operations(self):
        saved_tracks = await self.repository.save_many([])

        self.assertEqual(saved_tracks, [])
        self.session.execute.assert_not_awaited()
        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_raises_when_upsert_does_not_return_every_recording(self):
        track = self.make_track()
        self.session.execute.return_value = self.make_upsert_result([])

        with self.assertRaisesRegex(RuntimeError, "did not return all requested"):
            await self.repository.save_many([track])

        self.session.execute.assert_awaited_once()
        self.session.rollback.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_propagates_database_failure_without_rolling_back(self):
        self.session.execute.side_effect = RuntimeError("Database failure")

        with self.assertRaisesRegex(RuntimeError, "Database failure"):
            await self.repository.save_many([self.make_track()])

        self.session.rollback.assert_not_awaited()
        self.session.commit.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
