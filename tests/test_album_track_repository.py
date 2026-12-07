import unittest
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from src.domain.album_track.entity import AlbumTrack
from src.infrastructure.database.album_track.repository import (
    AlbumTrackRepository,
)


class AlbumTrackRepositoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.commit = AsyncMock()
        self.session.rollback = AsyncMock()
        self.session.add_all = MagicMock()

        self.repository = AlbumTrackRepository(self.session)

        self.album_id = uuid4()
        self.track_id = uuid4()

    def make_association(
        self,
        *,
        album_id=None,
        track_id=None,
        position=1,
        medium_position=1,
        track_number=None,
    ) -> AlbumTrack:
        return AlbumTrack(
            album_id=album_id or self.album_id,
            track_id=track_id or self.track_id,
            position=position,
            medium_position=medium_position,
            track_number=track_number or str(position),
        )

    def make_result(self, models):
        result = MagicMock()
        result.scalars.return_value.all.return_value = models
        return result

    async def test_get_by_album_returns_associations(self):
        first = self.make_association(position=1)
        second = self.make_association(
            position=2,
            track_id=uuid4(),
        )

        result = self.make_result([first, second])
        self.session.execute.return_value = result

        associations = await self.repository.get_by_album(
            self.album_id
        )

        self.assertEqual(len(associations), 2)
        self.assertEqual(associations[0].position, 1)
        self.assertEqual(associations[1].position, 2)

        statement = self.session.execute.await_args.args[0]
        self.assertIn(
            "ORDER BY album_tracks.position ASC",
            str(statement),
        )

    async def test_get_by_track_returns_all_album_associations(self):
        first_album_id = self.album_id
        second_album_id = uuid4()

        first = self.make_association(
            album_id=first_album_id,
            position=3,
        )
        second = self.make_association(
            album_id=second_album_id,
            position=7,
        )

        result = self.make_result([first, second])
        self.session.execute.return_value = result

        associations = await self.repository.get_by_track(
            self.track_id
        )

        self.assertEqual(len(associations), 2)
        self.assertEqual(
            {item.album_id for item in associations},
            {first_album_id, second_album_id},
        )

        statement = self.session.execute.await_args.args[0]
        self.assertIn(
            "ORDER BY album_tracks.album_id ASC, "
            "album_tracks.position ASC",
            str(statement),
        )

    async def test_replace_for_album_allows_same_track_at_different_positions(
        self,
    ):
        association_one = self.make_association(
            position=1,
            track_number="1",
        )
        association_two = self.make_association(
            position=2,
            track_number="2",
        )

        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = self.album_id

        self.session.execute.side_effect = [
            lock_result,
            MagicMock(),
        ]

        await self.repository.replace_for_album(
            self.album_id,
            [association_one, association_two],
        )

        self.assertEqual(
            self.session.execute.await_count,
            2,
        )

        self.session.add_all.assert_called_once()

        inserted_models = self.session.add_all.call_args.args[0]

        self.assertEqual(len(inserted_models), 2)
        self.assertEqual(
            inserted_models[0].track_id,
            inserted_models[1].track_id,
        )
        self.assertNotEqual(
            inserted_models[0].position,
            inserted_models[1].position,
        )

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_replace_for_album_with_empty_list_removes_associations(
        self,
    ):
        lock_result = MagicMock()
        lock_result.scalar_one_or_none.return_value = self.album_id

        self.session.execute.side_effect = [
            lock_result,
            MagicMock(),
        ]

        await self.repository.replace_for_album(
            self.album_id,
            [],
        )

        self.session.execute.assert_awaited()
        self.session.add_all.assert_not_called()
        self.session.commit.assert_awaited_once()

    async def test_replace_rejects_association_from_another_album(self):
        association = self.make_association(
            album_id=uuid4(),
        )

        with self.assertRaises(ValueError):
            await self.repository.replace_for_album(
                self.album_id,
                [association],
            )

        self.session.execute.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_replace_rejects_duplicate_positions(self):
        first = self.make_association(
            position=1,
        )
        second = self.make_association(
            position=1,
            track_id=uuid4(),
        )

        with self.assertRaises(ValueError):
            await self.repository.replace_for_album(
                self.album_id,
                [first, second],
            )

        self.session.execute.assert_not_awaited()
        self.session.commit.assert_not_awaited()

    async def test_replace_rolls_back_when_database_operation_fails(self):
        self.session.execute.side_effect = RuntimeError(
            "Database failure"
        )

        with self.assertRaises(RuntimeError):
            await self.repository.replace_for_album(
                self.album_id,
                [self.make_association()],
            )

        self.session.rollback.assert_awaited_once()
        self.session.commit.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()