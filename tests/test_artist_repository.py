from datetime import UTC, datetime
from decimal import Decimal
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, call, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.infrastructure.database.artist.repository import ArtistRepository


class ArtistRepositoryTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.session.flush = AsyncMock()
        self.session.refresh = AsyncMock()

        self.repository = ArtistRepository(self.session)

        self.artist_id = uuid4()
        self.second_artist_id = uuid4()

        self.mbid = "a" * 36
        self.second_mbid = "b" * 36

        self.now = datetime(2026, 12, 18, tzinfo=UTC)

    def compile_statement(self):
        statement = self.session.execute.await_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        return str(compiled), compiled.params

    async def test_save_persists_and_returns_artist(self):
        artist = MagicMock()
        artist_model = MagicMock()
        expected_artist = MagicMock()

        with (
            patch(
                "src.infrastructure.database.artist.repository.ArtistMapper.to_model",
                return_value=artist_model,
            ) as to_model,
            patch(
                "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
                return_value=expected_artist,
            ) as to_entity,
        ):
            result = await self.repository.save(artist)

        self.assertIs(result, expected_artist)
        to_model.assert_called_once_with(artist)
        self.session.add.assert_called_once_with(artist_model)
        self.session.flush.assert_awaited_once_with()
        self.session.refresh.assert_awaited_once_with(artist_model)
        to_entity.assert_called_once_with(artist_model)

    async def test_get_by_id_returns_mapped_artist(self):
        model = MagicMock()
        expected_artist = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            return_value=expected_artist,
        ) as to_entity:
            artist = await self.repository.get_by_id(self.artist_id)

        self.assertIs(artist, expected_artist)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("FROM artists", sql)
        self.assertIn("WHERE artists.id =", sql)
        self.assertIn(self.artist_id, params.values())

    async def test_get_by_id_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        artist = await self.repository.get_by_id(self.artist_id)

        self.assertIsNone(artist)

    async def test_get_by_ids_returns_empty_without_database_access(self):
        artists = await self.repository.get_by_ids([])

        self.assertEqual(artists, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_ids_returns_requested_artists_in_sorted_order(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            artists = await self.repository.get_by_ids(
                [self.artist_id, self.second_artist_id]
            )

        self.assertEqual(artists, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("artists.id IN", sql)
        self.assertIn("ORDER BY artists.id ASC", sql)

        bound_ids = next(value for value in params.values() if isinstance(value, list))
        self.assertEqual(
            set(bound_ids),
            {self.artist_id, self.second_artist_id},
        )

    async def test_lock_by_ids_does_not_execute_for_empty_input(self):
        await self.repository.lock_by_ids([])

        self.session.execute.assert_not_awaited()

    async def test_lock_by_ids_executes_for_update_query(self):
        await self.repository.lock_by_ids([self.artist_id, self.second_artist_id])

        self.session.execute.assert_awaited_once()

        sql, params = self.compile_statement()
        self.assertIn("SELECT artists.id", sql)
        self.assertIn("artists.id IN", sql)
        self.assertIn("ORDER BY artists.id ASC", sql)
        self.assertIn("FOR UPDATE", sql)

        bound_ids = next(value for value in params.values() if isinstance(value, list))
        self.assertEqual(
            set(bound_ids),
            {self.artist_id, self.second_artist_id},
        )

    async def test_get_by_mbid_returns_mapped_artist(self):
        model = MagicMock()
        expected_artist = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            return_value=expected_artist,
        ) as to_entity:
            artist = await self.repository.get_by_mbid(self.mbid)

        self.assertIs(artist, expected_artist)
        to_entity.assert_called_once_with(model)

        sql, params = self.compile_statement()
        self.assertIn("artists.mbid =", sql)
        self.assertIn(self.mbid, params.values())

    async def test_get_by_mbid_returns_none_when_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        artist = await self.repository.get_by_mbid(self.mbid)

        self.assertIsNone(artist)

    async def test_get_by_mbids_returns_empty_without_database_access(self):
        artists = await self.repository.get_by_mbids([])

        self.assertEqual(artists, [])
        self.session.execute.assert_not_awaited()

    async def test_get_by_mbids_returns_matching_artists(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            artists = await self.repository.get_by_mbids([self.mbid, self.second_mbid])

        self.assertEqual(artists, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("artists.mbid IN", sql)

        bound_mbids = next(
            value for value in params.values() if isinstance(value, list)
        )
        self.assertEqual(
            set(bound_mbids),
            {self.mbid, self.second_mbid},
        )

    async def test_search_local_returns_empty_for_blank_query(self):
        artists = await self.repository.search_local("  \t\n  ")

        self.assertEqual(artists, [])
        self.session.execute.assert_not_awaited()

    async def test_search_local_normalizes_query_and_returns_artists(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with (
            patch(
                "src.infrastructure.database.artist.repository.escape_like_query",
                side_effect=["Linkin Park", "linkin park"],
            ) as escape_query,
            patch(
                "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
                side_effect=["first", "second"],
            ) as to_entity,
        ):
            artists = await self.repository.search_local(
                "  Linkin   Park  ",
                limit=9,
            )

        self.assertEqual(artists, ["first", "second"])
        self.assertEqual(
            escape_query.call_args_list,
            [
                call("Linkin Park"),
                call("linkin park"),
            ],
        )
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()

        self.assertIn("FROM artists", sql)
        self.assertIn("artists.name ILIKE", sql)
        self.assertIn("ORDER BY", sql)
        self.assertIn("artists.name ASC", sql)

        self.assertIn("%Linkin Park%", params.values())
        self.assertIn("linkin park%", params.values())
        self.assertIn("linkin park", params.values())
        self.assertIn(9, params.values())

    async def test_get_all_returns_artists_with_pagination(self):
        first_model = MagicMock()
        second_model = MagicMock()

        result = MagicMock()
        result.scalars.return_value.all.return_value = [
            first_model,
            second_model,
        ]
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            side_effect=["first", "second"],
        ) as to_entity:
            artists = await self.repository.get_all(limit=7, offset=14)

        self.assertEqual(artists, ["first", "second"])
        self.assertEqual(to_entity.call_count, 2)

        sql, params = self.compile_statement()
        self.assertIn("artists.average_score DESC NULLS LAST", sql)
        self.assertIn("artists.review_count DESC", sql)
        self.assertIn("artists.name ASC", sql)
        self.assertIn(7, params.values())
        self.assertIn(14, params.values())

    async def test_update_metadata_returns_updated_artist(self):
        updated_model = MagicMock()
        expected_artist = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            return_value=expected_artist,
        ) as to_entity:
            artist = await self.repository.update_metadata(
                self.artist_id,
                name="Updated artist",
                disambiguation="English rock band",
                country="US",
                metadata_updated_at=self.now,
            )

        self.assertIs(artist, expected_artist)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()

        self.assertIn("UPDATE artists", sql)
        self.assertIn("WHERE artists.id =", sql)
        self.assertIn("RETURNING artists.id", sql)

        self.assertEqual(params["name"], "Updated artist")
        self.assertEqual(params["disambiguation"], "English rock band")
        self.assertEqual(params["country"], "US")
        self.assertEqual(params["metadata_updated_at"], self.now)
        self.assertIn(self.artist_id, params.values())

    async def test_update_metadata_returns_none_when_artist_is_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        artist = await self.repository.update_metadata(
            self.artist_id,
            name="Updated artist",
            disambiguation=None,
            country=None,
            metadata_updated_at=self.now,
        )

        self.assertIsNone(artist)

    async def test_update_aggregation_returns_updated_artist(self):
        updated_model = MagicMock()
        expected_artist = MagicMock()

        result = MagicMock()
        result.scalar_one_or_none.return_value = updated_model
        self.session.execute.return_value = result

        with patch(
            "src.infrastructure.database.artist.repository.ArtistMapper.to_entity",
            return_value=expected_artist,
        ) as to_entity:
            artist = await self.repository.update_aggregation(
                self.artist_id,
                average_score=Decimal("4.5"),
                review_count=20,
            )

        self.assertIs(artist, expected_artist)
        to_entity.assert_called_once_with(updated_model)

        sql, params = self.compile_statement()

        self.assertIn("UPDATE artists", sql)
        self.assertIn("WHERE artists.id =", sql)
        self.assertIn("average_score", sql)
        self.assertIn("review_count", sql)

        self.assertEqual(params["average_score"], Decimal("4.5"))
        self.assertEqual(params["review_count"], 20)
        self.assertIn(self.artist_id, params.values())

    async def test_update_aggregation_returns_none_when_artist_is_missing(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        artist = await self.repository.update_aggregation(
            self.artist_id,
            average_score=None,
            review_count=0,
        )

        self.assertIsNone(artist)

    async def test_delete_returns_true_when_artist_exists(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = self.artist_id
        self.session.execute.return_value = result

        deleted = await self.repository.delete(self.artist_id)

        self.assertTrue(deleted)

        sql, params = self.compile_statement()
        self.assertIn("DELETE FROM artists", sql)
        self.assertIn("RETURNING artists.id", sql)
        self.assertIn(self.artist_id, params.values())

    async def test_delete_returns_false_when_artist_does_not_exist(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        self.session.execute.return_value = result

        deleted = await self.repository.delete(self.artist_id)

        self.assertFalse(deleted)


if __name__ == "__main__":
    import unittest

    unittest.main()
