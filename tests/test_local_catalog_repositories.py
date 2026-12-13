import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from src.infrastructure.database.artist.model import ArtistModel
from src.infrastructure.database.artist.repository import ArtistRepository
from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.album.repository import AlbumRepository
from src.infrastructure.database.track.model import TrackModel
from src.infrastructure.database.track.repository import TrackRepository


class LocalCatalogRepositorySearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute = AsyncMock()
        self.now = datetime.now(timezone.utc)

    async def test_artist_local_search_uses_case_insensitive_literal_match(self):
        artist = ArtistModel(
            id=uuid4(),
            mbid=str(uuid4()),
            name="Sleep Token",
            disambiguation=None,
            country="GB",
            average_score=None,
            review_count=0,
            metadata_updated_at=self.now,
        )
        result = MagicMock()
        result.scalars.return_value.all.return_value = [artist]
        self.session.execute.return_value = result

        records = await ArtistRepository(self.session).search_local("Sleep Token")

        statement = self.session.execute.await_args.args[0]
        sql = str(statement.compile(dialect=postgresql.dialect()))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].mbid, artist.mbid)
        self.assertIn("ILIKE", sql)
        self.assertIn("LIMIT", sql)

    async def test_album_local_search_joins_artist_and_matches_title_or_artist(self):
        album = AlbumModel(
            id=uuid4(),
            mbid=str(uuid4()),
            release_mbid=None,
            title="Take Me Back To Eden",
            release_date="2023-05-19",
            total_tracks=12,
            average_score=None,
            review_count=0,
            artist_id=uuid4(),
            metadata_updated_at=self.now,
        )
        result = MagicMock()
        result.all.return_value = [(album, "Sleep Token", str(uuid4()))]
        self.session.execute.return_value = result

        records = await AlbumRepository(self.session).search_local("Sleep Token")

        statement = self.session.execute.await_args.args[0]
        sql = str(statement.compile(dialect=postgresql.dialect()))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0][0].title, album.title)
        self.assertEqual(records[0][1], "Sleep Token")
        self.assertIn("JOIN artists", sql)
        self.assertIn("ILIKE", sql)

    async def test_track_local_search_joins_album_and_artist_and_selects_one_association(self):
        track = TrackModel(
            id=uuid4(),
            mbid=str(uuid4()),
            title="The Summoning",
            position=None,
            duration_ms=360000,
            average_score=None,
            review_count=0,
            album_id=None,
            metadata_updated_at=self.now,
        )
        album_mbid = str(uuid4())
        result = MagicMock()
        result.all.return_value = [
            (track, album_mbid, "Take Me Back To Eden", "Sleep Token", uuid4(), 3)
        ]
        self.session.execute.return_value = result

        records = await TrackRepository(self.session).search_local("Sleep Token")

        statement = self.session.execute.await_args.args[0]
        sql = str(statement.compile(dialect=postgresql.dialect()))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0][0].position, 3)
        self.assertEqual(records[0][1], album_mbid)
        self.assertEqual(records[0][2], "Take Me Back To Eden")
        self.assertEqual(records[0][3], "Sleep Token")
        self.assertIn("row_number() OVER", sql)
        self.assertIn("FROM album_tracks", sql)
        self.assertIn("JOIN albums", sql)
        self.assertIn("JOIN artists", sql)

    async def test_track_local_search_includes_standalone_recordings(self):
        track = TrackModel(
            id=uuid4(),
            mbid=str(uuid4()),
            title="The Summoning",
            position=None,
            duration_ms=360000,
            average_score=None,
            review_count=0,
            album_id=None,
            metadata_updated_at=self.now,
        )
        result = MagicMock()
        result.all.return_value = [(track, None, None, None, None, None)]
        self.session.execute.return_value = result

        records = await TrackRepository(self.session).search_local("The Summoning")

        statement = self.session.execute.await_args.args[0]
        sql = str(statement.compile(dialect=postgresql.dialect()))

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0][0].mbid, track.mbid)
        self.assertIsNone(records[0][0].album_id)
        self.assertIsNone(records[0][1])
        self.assertIsNone(records[0][2])
        self.assertEqual(records[0][3], "Unknown Artist")
        self.assertIn("LEFT OUTER JOIN", sql)

    async def test_blank_queries_do_not_hit_database(self):
        repositories = (
            ArtistRepository(self.session),
            AlbumRepository(self.session),
            TrackRepository(self.session),
        )

        for repository in repositories:
            records = await repository.search_local("  \n ")
            self.assertEqual(records, [])

        self.session.execute.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
