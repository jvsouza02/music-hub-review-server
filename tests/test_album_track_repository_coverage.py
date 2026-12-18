import unittest
from typing import cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.domain.album_track.entity import AlbumTrack
from src.infrastructure.database.album_track.repository import (
    AlbumTrackRepository,
)


class AlbumTrackRepositoryCoverageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.add_all = MagicMock()
        self.repository = AlbumTrackRepository(self.session)
        self.album_id = uuid4()

    def make_association(self, *, album_id=None, position=1, track_id=None):
        return AlbumTrack(
            album_id=album_id or self.album_id,
            track_id=track_id or uuid4(),
            position=position,
            medium_position=1,
            track_number=str(position),
        )

    @staticmethod
    def make_result(models):
        result = MagicMock()
        result.scalars.return_value.all.return_value = models
        return result

    async def test_get_by_albums_returns_empty_without_querying_database(self):
        result = await self.repository.get_by_albums([])

        self.assertEqual(result, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_albums_queries_and_maps_associations(self):
        album_ids = [self.album_id, uuid4()]
        first = self.make_association(album_id=album_ids[0], position=1)
        second = self.make_association(album_id=album_ids[1], position=2)
        self.session.execute.return_value = self.make_result([first, second])

        result = await self.repository.get_by_albums(album_ids)

        self.assertEqual(result, [first, second])
        self.session.execute.assert_awaited_once()
        statement = self.session.execute.await_args.args[0]
        sql = str(statement)
        self.assertIn("album_tracks.album_id IN", sql)
        self.assertIn(
            "ORDER BY album_tracks.album_id ASC, album_tracks.position ASC",
            sql,
        )

    async def test_replace_rejects_non_positive_track_position_before_query(self):
        invalid_association = cast(
            AlbumTrack,
            MagicMock(
                album_id=self.album_id,
                position=0,
                medium_position=1,
            ),
        )

        with self.assertRaisesRegex(ValueError, "positions must be positive"):
            await self.repository.replace_for_album(
                self.album_id,
                [invalid_association],
            )

        self.session.execute.assert_not_awaited()
        self.session.add_all.assert_not_called()
        self.session.flush.assert_not_awaited()

    async def test_replace_raises_when_album_does_not_exist(self):
        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = lock_result

        with self.assertRaisesRegex(ValueError, "does not exist"):
            await self.repository.replace_for_album(self.album_id, [])

        self.session.execute.assert_awaited_once()
        statement = self.session.execute.await_args.args[0]
        self.assertIn("FOR UPDATE", str(statement))
        self.session.add_all.assert_not_called()
        self.session.flush.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
