from datetime import UTC, datetime
from decimal import Decimal
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.domain.track.entity import Track
from src.infrastructure.database.track.repository import TrackRepository


class TrackRepositoryCoverageTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.refresh = AsyncMock()
        self.session.add_all = MagicMock()

        self.repository = TrackRepository(self.session)

        self.track_id = uuid4()
        self.album_id = uuid4()
        self.second_album_id = uuid4()

        self.mbid = str(uuid4())
        self.second_mbid = str(uuid4())
        self.album_mbid = str(uuid4())

        self.now = datetime(2026, 12, 18, tzinfo=UTC)

    def make_track(
        self,
        *,
        mbid=None,
        album_id=None,
        position=None,
        title="Faint",
    ):
        return Track(
            mbid=mbid or str(uuid4()),
            title=title,
            album_id=album_id,
            position=position,
            duration_ms=180000,
        )

    def compile_statement(self, call_index=-1):
        statement = self.session.execute.await_args_list[call_index].args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        return str(compiled), compiled.params

    async def test_save_without_album_association(self):
        track = self.make_track()
        base_track = self.make_track()

        result = MagicMock()
        result.scalar_one.return_value = MagicMock()
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=base_track,
        ) as to_entity:
            saved_track = await self.repository.save(track)

        self.assertIs(saved_track, base_track)
        to_entity.assert_called_once()

        self.session.execute.assert_awaited_once()

        sql, params = self.compile_statement()
        self.assertIn("INSERT INTO tracks", sql)
        self.assertIn("ON CONFLICT (mbid) DO UPDATE", sql)
        self.assertIn("RETURNING tracks.id", sql)
        self.assertIn(track.mbid, params.values())

    async def test_save_with_album_association(self):
        track = self.make_track(
            album_id=self.album_id,
            position=3,
        )
        base_track = self.make_track()

        track_result = MagicMock()
        track_result.scalar_one.return_value = MagicMock()
        self.session.execute.side_effect = [
            track_result,
            MagicMock(),
        ]

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=base_track,
        ):
            saved_track = await self.repository.save(track)

        self.assertEqual(saved_track.album_id, self.album_id)
        self.assertEqual(saved_track.position, 3)

        self.assertEqual(self.session.execute.await_count, 2)

        association_sql, association_params = self.compile_statement(1)
        self.assertIn("INSERT INTO album_tracks", association_sql)
        self.assertIn("ON CONFLICT (album_id, position) DO NOTHING", association_sql)
        self.assertIn(self.album_id, association_params.values())
        self.assertIn(3, association_params.values())

    async def test_save_does_not_create_association_without_position(self):
        track = self.make_track(album_id=self.album_id)
        base_track = self.make_track()

        result = MagicMock()
        result.scalar_one.return_value = MagicMock()
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=base_track,
        ):
            saved_track = await self.repository.save(track)

        self.assertIs(saved_track, base_track)
        self.session.execute.assert_awaited_once()

    async def test_save_does_not_create_association_without_album(self):
        track = self.make_track(position=3)
        base_track = self.make_track()

        result = MagicMock()
        result.scalar_one.return_value = MagicMock()
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=base_track,
        ):
            saved_track = await self.repository.save(track)

        self.assertIs(saved_track, base_track)
        self.session.execute.assert_awaited_once()

    async def test_lock_by_id_for_update_returns_true_when_track_exists(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = self.track_id
        self.session.execute.return_value = result

        locked = await self.repository.lock_by_id_for_update(self.track_id)

        self.assertTrue(locked)

        sql, params = self.compile_statement()
        self.assertIn("SELECT tracks.id", sql)
        self.assertIn("WHERE tracks.id =", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertIn(self.track_id, params.values())

    async def test_lock_by_id_for_update_returns_false_when_track_is_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        locked = await self.repository.lock_by_id_for_update(self.track_id)

        self.assertFalse(locked)

    async def test_get_by_id_returns_mapped_track(self):
        model = MagicMock()
        expected_track = self.make_track()

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=expected_track,
        ) as to_entity:
            track = await self.repository.get_by_id(self.track_id)

        self.assertIs(track, expected_track)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("FROM tracks", sql)
        self.assertIn("WHERE tracks.id =", sql)
        self.assertIn(self.track_id, params.values())

    async def test_get_by_id_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        track = await self.repository.get_by_id(self.track_id)

        self.assertIsNone(track)

    async def test_get_by_id_with_album_mbid_returns_contextualized_track(self):
        model = MagicMock()
        base_track = self.make_track()

        result = MagicMock()
        result.first.return_value = (
            model,
            self.album_id,
            4,
            self.album_mbid,
        )
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=base_track,
        ) as to_entity:
            response = await self.repository.get_by_id_with_album_mbid(self.track_id)

        if response is None:
            raise AssertionError("Expected an album association for the track.")

        track, album_mbid = response

        self.assertEqual(track.album_id, self.album_id)
        self.assertEqual(track.position, 4)
        self.assertEqual(album_mbid, self.album_mbid)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("JOIN album_tracks", sql)
        self.assertIn("JOIN albums", sql)
        self.assertIn("albums.release_date ASC NULLS LAST", sql)
        self.assertIn("LIMIT", sql.upper())
        self.assertIn(self.track_id, params.values())

    async def test_get_by_id_with_album_mbid_returns_none_when_missing(self):
        result = MagicMock()
        result.first.return_value = None
        self.session.execute.return_value = result

        response = await self.repository.get_by_id_with_album_mbid(self.track_id)

        self.assertIsNone(response)

    async def test_get_by_mbid_returns_mapped_track(self):
        model = MagicMock()
        expected_track = self.make_track(mbid=self.mbid)

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=expected_track,
        ) as to_entity:
            track = await self.repository.get_by_mbid(self.mbid)

        self.assertIs(track, expected_track)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("WHERE tracks.mbid =", sql)
        self.assertIn(self.mbid, params.values())

    async def test_get_by_mbid_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        track = await self.repository.get_by_mbid(self.mbid)

        self.assertIsNone(track)

    async def test_get_by_mbids_returns_empty_without_database_access(self):
        tracks = await self.repository.get_by_mbids([])

        self.assertEqual(tracks, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_mbids_returns_matching_tracks(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            tracks = await self.repository.get_by_mbids([self.mbid, self.second_mbid])

        self.assertEqual(tracks, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("tracks.mbid IN", sql)

        bound_mbids = next(
            value for value in params.values() if isinstance(value, list)
        )
        self.assertEqual(
            set(bound_mbids),
            {self.mbid, self.second_mbid},
        )

    async def test_get_by_mbids_with_album_mbids_returns_empty_for_empty_input(self):
        tracks = await self.repository.get_by_mbids_with_album_mbids([])

        self.assertEqual(tracks, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_mbids_with_album_mbids_preserves_order(
        self,
    ):
        mbid_a = self.mbid
        mbid_b = self.second_mbid
        missing_mbid = str(uuid4())

        model_a = MagicMock(mbid=mbid_a)
        model_b = MagicMock(mbid=mbid_b)

        base_track_a = self.make_track(mbid=mbid_a)
        base_track_b = self.make_track(mbid=mbid_b)

        first_album_id = self.album_id
        second_album_id = self.second_album_id
        third_album_id = uuid4()

        first_album_mbid = str(uuid4())
        second_album_mbid = str(uuid4())
        third_album_mbid = str(uuid4())

        result = MagicMock()
        result.all.return_value = [
            (model_a, first_album_id, 3, first_album_mbid),
            (model_a, second_album_id, 7, second_album_mbid),
            (model_b, third_album_id, 1, third_album_mbid),
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            side_effect=[base_track_a, base_track_b],
        ) as to_entity:
            tracks = await self.repository.get_by_mbids_with_album_mbids(
                [mbid_b, missing_mbid, mbid_a]
            )

        self.assertEqual(len(tracks), 2)
        self.assertEqual(
            [track.mbid for track, _ in tracks],
            [mbid_b, mbid_a],
        )

        returned_b, returned_b_album = tracks[0]
        returned_a, returned_a_album = tracks[1]

        self.assertEqual(returned_b.album_id, third_album_id)
        self.assertEqual(returned_b.position, 1)
        self.assertEqual(returned_b_album, third_album_mbid)

        self.assertEqual(returned_a.album_id, first_album_id)
        self.assertEqual(returned_a.position, 3)
        self.assertEqual(returned_a_album, first_album_mbid)

        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("JOIN album_tracks", sql)
        self.assertIn("JOIN albums", sql)
        self.assertIn("albums.release_date ASC NULLS LAST", sql)
        self.assertIn("album_tracks.position ASC", sql)

        bound_mbids = next(
            value for value in params.values() if isinstance(value, list)
        )
        self.assertEqual(
            set(bound_mbids),
            {mbid_a, mbid_b, missing_mbid},
        )

    async def test_get_by_album_with_album_mbid_returns_contextualized_tracks(self):
        model = MagicMock()
        base_track = self.make_track()

        result = MagicMock()
        result.all.return_value = [
            (model, self.album_id, 5, self.album_mbid),
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=base_track,
        ) as to_entity:
            tracks = await self.repository.get_by_album_with_album_mbid(self.album_id)

        self.assertEqual(len(tracks), 1)

        track, album_mbid = tracks[0]

        self.assertEqual(track.album_id, self.album_id)
        self.assertEqual(track.position, 5)
        self.assertEqual(album_mbid, self.album_mbid)

        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("JOIN album_tracks", sql)
        self.assertIn("JOIN albums", sql)
        self.assertIn("WHERE album_tracks.album_id =", sql)
        self.assertIn("ORDER BY album_tracks.position ASC", sql)
        self.assertIn(self.album_id, params.values())

    async def test_sync_rejects_missing_track_position(self):
        track = self.make_track(
            album_id=self.album_id,
            position=None,
        )

        with self.assertRaisesRegex(ValueError, "positive position"):
            await self.repository.sync_album_tracks(
                self.album_id,
                [track],
            )

        self.session.execute.assert_not_awaited()
        self.session.add_all.assert_not_called()
        self.session.flush.assert_not_awaited()

    async def test_sync_rejects_zero_track_position(self):
        track = self.make_track(
            album_id=self.album_id,
            position=1,
        ).model_copy(update={"position": 0})

        with self.assertRaisesRegex(ValueError, "positive position"):
            await self.repository.sync_album_tracks(
                self.album_id,
                [track],
            )

        self.session.execute.assert_not_awaited()
        self.session.add_all.assert_not_called()
        self.session.flush.assert_not_awaited()

    async def test_get_all_returns_tracks_with_pagination(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            tracks = await self.repository.get_all(limit=8, offset=16)

        self.assertEqual(tracks, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("tracks.average_score DESC NULLS LAST", sql)
        self.assertIn("tracks.review_count DESC", sql)
        self.assertIn("tracks.title ASC", sql)
        self.assertIn(8, params.values())
        self.assertIn(16, params.values())

    async def test_update_metadata_returns_updated_track(self):
        updated_model = MagicMock()
        expected_track = self.make_track()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=expected_track,
        ) as to_entity:
            track = await self.repository.update_metadata(
                self.track_id,
                title="Updated title",
                duration_ms=240000,
                metadata_updated_at=self.now,
            )

        self.assertIs(track, expected_track)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()
        self.assertIn("UPDATE tracks", sql)
        self.assertIn("WHERE tracks.id =", sql)
        self.assertIn("RETURNING tracks.id", sql)

        self.assertEqual(params["title"], "Updated title")
        self.assertEqual(params["duration_ms"], 240000)
        self.assertEqual(params["metadata_updated_at"], self.now)
        self.assertIn(self.track_id, params.values())

    async def test_update_metadata_returns_none_when_track_is_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        track = await self.repository.update_metadata(
            self.track_id,
            title="Updated title",
            duration_ms=None,
            metadata_updated_at=self.now,
        )

        self.assertIsNone(track)

    async def test_update_aggregation_returns_updated_track(self):
        updated_model = MagicMock()
        expected_track = self.make_track()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.track.repository.TrackMapper.to_entity",
            return_value=expected_track,
        ) as to_entity:
            track = await self.repository.update_aggregation(
                self.track_id,
                average_score=Decimal("4.5"),
                review_count=12,
            )

        self.assertIs(track, expected_track)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()
        self.assertIn("UPDATE tracks", sql)
        self.assertIn("average_score", sql)
        self.assertIn("review_count", sql)
        self.assertEqual(params["average_score"], Decimal("4.5"))
        self.assertEqual(params["review_count"], 12)
        self.assertIn(self.track_id, params.values())

    async def test_delete_returns_true_when_track_exists(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = self.track_id
        self.session.execute.return_value = result

        deleted = await self.repository.delete(self.track_id)

        self.assertTrue(deleted)

        sql, params = self.compile_statement()
        self.assertIn("DELETE FROM tracks", sql)
        self.assertIn("RETURNING tracks.id", sql)
        self.assertIn(self.track_id, params.values())

    async def test_delete_returns_false_when_track_does_not_exist(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        deleted = await self.repository.delete(self.track_id)

        self.assertFalse(deleted)


if __name__ == "__main__":
    import unittest

    unittest.main()
