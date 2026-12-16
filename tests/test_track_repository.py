import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.domain.track.entity import Track
from src.infrastructure.database.track.model import TrackModel
from src.infrastructure.database.track.repository import TrackRepository


class TrackRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.commit = AsyncMock()
        self.session.rollback = AsyncMock()
        self.session.add_all = MagicMock()
        self.repository = TrackRepository(self.session)
        self.album_id = uuid4()

    def make_track(self, *, mbid=None, position=1):
        return Track(
            mbid=mbid or str(uuid4()),
            title="Faint",
            album_id=self.album_id,
            position=position,
            duration_ms=180000,
        )

    def make_track_model(self):
        return TrackModel(
            id=uuid4(),
            mbid=str(uuid4()),
            title="Faint",
            position=None,
            duration_ms=180000,
            average_score=None,
            review_count=0,
            album_id=None,
            metadata_updated_at=datetime.now(timezone.utc),
        )

    async def test_get_all_with_album_mbids_paginates_unique_tracks(self):
        first_track_model = self.make_track_model()
        second_track_model = self.make_track_model()
        first_album_id = uuid4()
        second_album_id = uuid4()
        first_album_mbid = str(uuid4())
        second_album_mbid = str(uuid4())

        result = MagicMock()
        result.all.return_value = [
            (first_track_model, first_album_id, 2, first_album_mbid),
            (second_track_model, second_album_id, 5, second_album_mbid),
        ]
        self.session.execute.return_value = result

        tracks = await self.repository.get_all_with_album_mbids(
            limit=10,
            offset=5,
        )

        self.assertEqual(len(tracks), 2)
        self.assertEqual(
            [track.id for track, _ in tracks],
            [first_track_model.id, second_track_model.id],
        )
        self.assertEqual(tracks[0][0].album_id, first_album_id)
        self.assertEqual(tracks[0][0].position, 2)
        self.assertEqual(tracks[0][1], first_album_mbid)
        self.assertEqual(tracks[1][0].album_id, second_album_id)
        self.assertEqual(tracks[1][0].position, 5)
        self.assertEqual(tracks[1][1], second_album_mbid)

        statement = self.session.execute.await_args.args[0]
        statement_sql = str(statement)

        self.assertIn(
            "row_number() OVER (PARTITION BY album_tracks.track_id",
            statement_sql,
        )
        self.assertIn("albums.release_date ASC NULLS LAST", statement_sql)
        self.assertIn("albums.mbid ASC", statement_sql)
        self.assertIn("album_tracks.position ASC", statement_sql)
        self.assertIn("association_rank =", statement_sql)
        self.assertIn("LIMIT", statement_sql.upper())
        self.assertIn("OFFSET", statement_sql.upper())

    async def test_get_all_with_album_mbids_returns_empty_page(self):
        result = MagicMock()
        result.all.return_value = []
        self.session.execute.return_value = result

        tracks = await self.repository.get_all_with_album_mbids(
            limit=20,
            offset=100,
        )

        self.assertEqual(tracks, [])
        self.session.execute.assert_awaited_once()

    async def test_get_by_album_uses_association_position(self):
        track_model = self.make_track_model()
        result = MagicMock()
        result.all.return_value = [(track_model, self.album_id, 4)]
        self.session.execute.return_value = result

        tracks = await self.repository.get_by_album(self.album_id)

        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].id, track_model.id)
        self.assertEqual(tracks[0].album_id, self.album_id)
        self.assertEqual(tracks[0].position, 4)
        statement = self.session.execute.await_args.args[0]
        self.assertIn("JOIN album_tracks", str(statement))

    async def test_sync_allows_same_recording_at_multiple_positions(self):
        mbid = str(uuid4())
        first_track = self.make_track(mbid=mbid, position=1)
        second_track = first_track.model_copy(update={"position": 2})

        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = self.album_id
        upsert_result = MagicMock()
        upsert_result.all.return_value = [(first_track.id, mbid)]
        self.session.execute.side_effect = [
            lock_result,
            upsert_result,
            MagicMock(),
        ]

        await self.repository.sync_album_tracks(
            self.album_id,
            [first_track, second_track],
        )

        self.assertEqual(self.session.execute.await_count, 3)
        self.session.add_all.assert_called_once()
        associations = self.session.add_all.call_args.args[0]
        self.assertEqual(len(associations), 2)
        self.assertEqual(associations[0].track_id, associations[1].track_id)
        self.assertEqual(
            {association.position for association in associations},
            {1, 2},
        )
        self.session.flush.assert_awaited_once()
        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_not_awaited()

    async def test_sync_with_empty_list_clears_associations(self):
        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = self.album_id
        self.session.execute.side_effect = [lock_result, MagicMock()]

        await self.repository.sync_album_tracks(self.album_id, [])

        self.assertEqual(self.session.execute.await_count, 2)
        self.session.add_all.assert_not_called()
        self.session.flush.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_sync_rejects_duplicate_positions(self):
        first = self.make_track(position=1)
        second = self.make_track(position=1)

        with self.assertRaises(ValueError):
            await self.repository.sync_album_tracks(self.album_id, [first, second])

        self.session.execute.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_sync_rejects_track_from_another_album(self):
        track = self.make_track().model_copy(update={"album_id": uuid4()})

        with self.assertRaises(ValueError):
            await self.repository.sync_album_tracks(self.album_id, [track])

        self.session.execute.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_sync_raises_when_album_does_not_exist(self):
        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = lock_result

        with self.assertRaises(ValueError):
            await self.repository.sync_album_tracks(self.album_id, [])

        self.session.rollback.assert_not_awaited()
        self.session.commit.assert_not_awaited()
        self.session.add_all.assert_not_called()

    async def test_sync_raises_when_upsert_does_not_return_all_recordings(self):
        track = self.make_track()
        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = self.album_id
        upsert_result = MagicMock()
        upsert_result.all.return_value = []
        self.session.execute.side_effect = [lock_result, upsert_result]

        with self.assertRaisesRegex(RuntimeError, "did not return all recordings"):
            await self.repository.sync_album_tracks(self.album_id, [track])

        self.session.add_all.assert_not_called()
        self.session.flush.assert_not_awaited()
        self.session.rollback.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
