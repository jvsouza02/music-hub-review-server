from datetime import UTC, datetime
from decimal import Decimal
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, call, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.infrastructure.database.album.repository import AlbumRepository


class AlbumRepositoryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.refresh = AsyncMock()

        self.repository = AlbumRepository(self.session)

        self.album_id = uuid4()
        self.second_album_id = uuid4()
        self.artist_id = uuid4()
        self.second_artist_id = uuid4()

        self.mbid = "a" * 36
        self.second_mbid = "b" * 36
        self.release_mbid = "c" * 36

        self.now = datetime(2026, 12, 18, tzinfo=UTC)

    def compile_statement(self):
        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        return str(compiled), compiled.params

    async def test_save_persists_and_returns_album(self):
        album = MagicMock()
        album_model = MagicMock()
        expected_album = MagicMock()

        with (
            patch(
                "src.infrastructure.database.album.repository.AlbumMapper.to_model",
                return_value=album_model,
            ) as to_model,
            patch(
                "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
                return_value=expected_album,
            ) as to_entity,
        ):
            result = await self.repository.save(album)

        self.assertIs(result, expected_album)
        to_model.assert_called_once_with(album)
        self.session.add.assert_called_once_with(album_model)
        self.session.flush.assert_awaited_once_with()
        self.session.refresh.assert_awaited_once_with(album_model)
        to_entity.assert_called_once_with(album_model)

    async def test_get_by_id_returns_mapped_album(self):
        model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            return_value=expected_album,
        ) as to_entity:
            album = await self.repository.get_by_id(self.album_id)

        self.assertIs(album, expected_album)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("FROM albums", sql)
        self.assertIn("WHERE albums.id =", sql)
        self.assertIn(self.album_id, params.values())

    async def test_get_by_id_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        album = await self.repository.get_by_id(self.album_id)

        self.assertIsNone(album)

    async def test_get_by_ids_returns_empty_without_database_access(self):
        albums = await self.repository.get_by_ids([])

        self.assertEqual(albums, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_ids_returns_requested_albums_in_sorted_order(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            albums = await self.repository.get_by_ids(
                [self.album_id, self.second_album_id]
            )

        self.assertEqual(albums, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("albums.id IN", sql)
        self.assertIn("ORDER BY albums.id ASC", sql)

        bound_ids = next(value for value in params.values() if isinstance(value, list))
        self.assertEqual(
            set(bound_ids),
            {self.album_id, self.second_album_id},
        )

    async def test_get_by_artist_ids_returns_empty_without_database_access(self):
        albums = await self.repository.get_by_artist_ids([])

        self.assertEqual(albums, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_artist_ids_filters_and_orders_albums(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            albums = await self.repository.get_by_artist_ids(
                [self.artist_id, self.second_artist_id]
            )

        self.assertEqual(albums, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("albums.artist_id IN", sql)
        self.assertIn("albums.release_date DESC NULLS LAST", sql)
        self.assertIn("albums.id ASC", sql)

        bound_ids = next(value for value in params.values() if isinstance(value, list))
        self.assertEqual(
            set(bound_ids),
            {self.artist_id, self.second_artist_id},
        )

    async def test_lock_by_ids_does_not_execute_for_empty_input(self):
        await self.repository.lock_by_ids([])

        self.session.execute.assert_not_awaited()

    async def test_lock_by_ids_executes_for_update_query(self):
        await self.repository.lock_by_ids([self.album_id, self.second_album_id])

        self.session.execute.assert_awaited_once()

        sql, params = self.compile_statement()
        self.assertIn("SELECT albums.id", sql)
        self.assertIn("albums.id IN", sql)
        self.assertIn("ORDER BY albums.id ASC", sql)
        self.assertIn("FOR UPDATE", sql)

        bound_ids = next(value for value in params.values() if isinstance(value, list))
        self.assertEqual(
            set(bound_ids),
            {self.album_id, self.second_album_id},
        )

    async def test_get_by_mbid_returns_mapped_album(self):
        model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            return_value=expected_album,
        ) as to_entity:
            album = await self.repository.get_by_mbid(self.mbid)

        self.assertIs(album, expected_album)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("albums.mbid =", sql)
        self.assertIn(self.mbid, params.values())

    async def test_get_by_mbid_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        album = await self.repository.get_by_mbid(self.mbid)

        self.assertIsNone(album)

    async def test_get_by_mbids_returns_empty_without_database_access(self):
        albums = await self.repository.get_by_mbids([])

        self.assertEqual(albums, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_mbids_returns_matching_albums(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            albums = await self.repository.get_by_mbids([self.mbid, self.second_mbid])

        self.assertEqual(albums, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("albums.mbid IN", sql)

        bound_mbids = next(
            value for value in params.values() if isinstance(value, list)
        )
        self.assertEqual(
            set(bound_mbids),
            {self.mbid, self.second_mbid},
        )

    async def test_get_by_release_mbid_returns_mapped_album(self):
        model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            return_value=expected_album,
        ) as to_entity:
            album = await self.repository.get_by_release_mbid(self.release_mbid)

        self.assertIs(album, expected_album)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("albums.release_mbid =", sql)
        self.assertIn(self.release_mbid, params.values())

    async def test_get_by_release_mbid_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        album = await self.repository.get_by_release_mbid(self.release_mbid)

        self.assertIsNone(album)

    async def test_get_by_release_mbids_returns_empty_without_database_access(self):
        albums = await self.repository.get_by_release_mbids([])

        self.assertEqual(albums, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_release_mbids_returns_matching_albums(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            albums = await self.repository.get_by_release_mbids(
                [self.release_mbid, self.second_mbid]
            )

        self.assertEqual(albums, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("albums.release_mbid IN", sql)

        bound_mbids = next(
            value for value in params.values() if isinstance(value, list)
        )
        self.assertEqual(
            set(bound_mbids),
            {self.release_mbid, self.second_mbid},
        )

    async def test_get_by_artist_returns_albums_ordered_by_release_date(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            albums = await self.repository.get_by_artist(self.artist_id)

        self.assertEqual(albums, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("WHERE albums.artist_id =", sql)
        self.assertIn("ORDER BY albums.release_date DESC", sql)
        self.assertIn(self.artist_id, params.values())

    async def test_search_local_returns_empty_for_blank_query(self):
        albums = await self.repository.search_local("  \t\n  ")

        self.assertEqual(albums, [])
        self.session.execute.assert_not_awaited()

    async def test_search_local_normalizes_query_and_returns_joined_results(self):
        album_model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.all.return_value = [
            (album_model, "Linkin Park", "artist-mbid"),
        ]
        self.session.execute.return_value = result

        with (
            patch(
                "src.infrastructure.database.album.repository.escape_like_query",
                side_effect=["Straße deluxe", "strasse deluxe"],
            ) as escape_query,
            patch(
                "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
                return_value=expected_album,
            ) as to_entity,
        ):
            albums = await self.repository.search_local(
                "  Straße   deluxe  ",
                limit=7,
            )

        self.assertEqual(
            albums,
            [(expected_album, "Linkin Park", "artist-mbid")],
        )
        self.assertEqual(
            escape_query.call_args_list,
            [
                call("Straße deluxe"),
                call("strasse deluxe"),
            ],
        )
        to_entity.assert_called_once_with(album_model)

        sql, params = self.compile_statement()

        self.assertIn("JOIN artists", sql)
        self.assertIn("albums.title ILIKE", sql)
        self.assertIn("artists.name ILIKE", sql)
        self.assertIn("ORDER BY", sql)

        self.assertIn("%Straße deluxe%", params.values())
        self.assertIn("strasse deluxe%", params.values())
        self.assertIn("straße deluxe", params.values())
        self.assertIn(7, params.values())

    async def test_get_all_returns_albums_with_pagination(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            albums = await self.repository.get_all(limit=7, offset=14)

        self.assertEqual(albums, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("albums.average_score DESC NULLS LAST", sql)
        self.assertIn("albums.review_count DESC", sql)
        self.assertIn("albums.title ASC", sql)
        self.assertIn(7, params.values())
        self.assertIn(14, params.values())

    async def test_update_metadata_without_release_mbid(self):
        updated_model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            return_value=expected_album,
        ) as to_entity:
            album = await self.repository.update_metadata(
                self.album_id,
                artist_id=self.artist_id,
                title="Updated album",
                release_date="2026",
                total_tracks=12,
                metadata_updated_at=self.now,
            )

        self.assertIs(album, expected_album)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()
        update_clause = sql.split("WHERE")[0]

        self.assertIn("UPDATE albums", update_clause)
        self.assertIn("artist_id", update_clause)
        self.assertIn("title", update_clause)
        self.assertIn("release_date", update_clause)
        self.assertIn("total_tracks", update_clause)
        self.assertIn("metadata_updated_at", update_clause)
        self.assertNotIn("release_mbid", update_clause)

        self.assertEqual(params["title"], "Updated album")
        self.assertEqual(params["total_tracks"], 12)
        self.assertIn(self.album_id, params.values())

    async def test_update_metadata_with_release_mbid(self):
        updated_model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            return_value=expected_album,
        ) as to_entity:
            album = await self.repository.update_metadata(
                self.album_id,
                artist_id=self.artist_id,
                title="Updated album",
                release_date="2026-12-18",
                total_tracks=10,
                metadata_updated_at=self.now,
                release_mbid=self.release_mbid,
            )

        self.assertIs(album, expected_album)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()
        self.assertIn("release_mbid", sql)
        self.assertEqual(params["release_mbid"], self.release_mbid)

    async def test_update_metadata_returns_none_when_album_is_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        album = await self.repository.update_metadata(
            self.album_id,
            artist_id=self.artist_id,
            title="Updated album",
            release_date=None,
            total_tracks=0,
            metadata_updated_at=self.now,
        )

        self.assertIsNone(album)

    async def test_update_aggregation_returns_updated_album(self):
        updated_model = MagicMock()
        expected_album = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.album.repository.AlbumMapper.to_entity",
            return_value=expected_album,
        ) as to_entity:
            album = await self.repository.update_aggregation(
                self.album_id,
                average_score=Decimal("4.5"),
                review_count=20,
            )

        self.assertIs(album, expected_album)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()
        self.assertIn("UPDATE albums", sql)
        self.assertIn("average_score", sql)
        self.assertIn("review_count", sql)
        self.assertEqual(params["average_score"], Decimal("4.5"))
        self.assertEqual(params["review_count"], 20)
        self.assertIn(self.album_id, params.values())

    async def test_update_aggregation_returns_none_when_album_is_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        album = await self.repository.update_aggregation(
            self.album_id,
            average_score=None,
            review_count=0,
        )

        self.assertIsNone(album)

    async def test_delete_returns_true_when_album_exists(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = self.album_id
        self.session.execute.return_value = result

        deleted = await self.repository.delete(self.album_id)

        self.assertTrue(deleted)

        sql, params = self.compile_statement()
        self.assertIn("DELETE FROM albums", sql)
        self.assertIn("RETURNING albums.id", sql)
        self.assertIn(self.album_id, params.values())

    async def test_delete_returns_false_when_album_does_not_exist(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        deleted = await self.repository.delete(self.album_id)

        self.assertFalse(deleted)


if __name__ == "__main__":
    import unittest

    unittest.main()
