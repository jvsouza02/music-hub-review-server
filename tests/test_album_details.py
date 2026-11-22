import unittest

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from src.application.album.services import AlbumService
from src.domain.album.entity import Album
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.artist.entity import Artist
from src.domain.artist.exceptions import ArtistNotFoundException


class FakeAlbumRepository:

    def __init__(self, album=None):
        self.album = album
        self.saved = []
        self.metadata_updates = []

    async def get_by_mbid(self, album_mbid):
        if (
            self.album is not None
            and self.album.mbid.casefold() == album_mbid.casefold()
        ):
            return self.album

        return None

    async def save(self, album):
        self.album = album
        self.saved.append(album)
        return album

    async def update_metadata(
        self,
        album_id,
        *,
        artist_id,
        title,
        release_date,
        total_tracks,
        metadata_updated_at,
    ):
        self.metadata_updates.append({
            "album_id": album_id,
            "artist_id": artist_id,
            "title": title,
            "release_date": release_date,
            "total_tracks": total_tracks,
            "metadata_updated_at": metadata_updated_at,
        })

        if self.album is None or self.album.id != album_id:
            return None

        self.album = self.album.model_copy(
            update={
                "artist_id": artist_id,
                "title": title,
                "release_date": release_date,
                "total_tracks": total_tracks,
                "metadata_updated_at": metadata_updated_at,
            }
        )

        return self.album


class FakeMusicBrainzClient:

    def __init__(self, release_data=None):
        self.release_data = release_data
        self.calls = []

    async def get_release(self, mbid, inc=None):
        self.calls.append({
            "mbid": mbid,
            "inc": inc,
        })

        return self.release_data


class FakeArtistService:

    def __init__(self, artist=None):
        self.artist = artist
        self.by_mbid_calls = []
        self.by_id_calls = []

    async def get_artist_by_mbid(self, artist_mbid):
        self.by_mbid_calls.append(artist_mbid)

        if (
            self.artist is None
            or self.artist.mbid.casefold() != artist_mbid.casefold()
        ):
            raise ArtistNotFoundException()

        return self.artist

    async def get_artist_by_id(self, artist_id):
        self.by_id_calls.append(artist_id)

        if self.artist is None or self.artist.id != artist_id:
            raise ArtistNotFoundException()

        return self.artist


class AlbumDetailsTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.album_mbid = str(uuid4())
        self.artist_mbid = str(uuid4())

        self.artist = Artist(
            mbid=self.artist_mbid,
            name="Linkin Park",
            country="US",
        )

        self.release_data = {
            "id": self.album_mbid,
            "title": "Meteora",
            "date": "2003-03-25",
            "artist-credit": [
                {
                    "name": "Linkin Park",
                    "artist": {
                        "id": self.artist_mbid,
                        "name": "Linkin Park",
                    },
                }
            ],
            "media": [
                {"track-count": 10},
                {"track-count": 3},
            ],
        }

        self.album_repository = FakeAlbumRepository()
        self.musicbrainz = FakeMusicBrainzClient(self.release_data)
        self.artist_service = FakeArtistService(self.artist)

        self.service = AlbumService(
            self.album_repository,
            self.musicbrainz,
            self.artist_service,
        )

    async def test_fetches_and_persists_album_not_in_database(self):
        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["mbid"], self.album_mbid)
        self.assertEqual(result["title"], "Meteora")
        self.assertEqual(result["artist_id"], self.artist.id)
        self.assertEqual(result["artist_mbid"], self.artist_mbid)
        self.assertEqual(result["artist_name"], "Linkin Park")
        self.assertEqual(result["total_tracks"], 13)

        self.assertEqual(result["release_date"], "2003-03-25")
        self.assertIsNone(result["average_score"])
        self.assertEqual(result["review_count"], 0)

        self.assertEqual(len(self.album_repository.saved), 1)

        self.assertEqual(
            self.musicbrainz.calls[0]["inc"],
            "artist-credits media",
        )

    async def test_returns_fresh_local_album_without_release_request(self):
        local_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Meteora",
            release_date="2003-03-25",
            total_tracks=13,
            average_score=Decimal("4.8"),
            review_count=20,
            metadata_updated_at=datetime.now(timezone.utc),
        )

        self.album_repository.album = local_album

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Meteora")
        self.assertEqual(result["artist_name"], "Linkin Park")
        self.assertEqual(result["average_score"], Decimal("4.8"))
        self.assertEqual(result["review_count"], 20)

        self.assertEqual(self.musicbrainz.calls, [])
        self.assertEqual(self.artist_service.by_id_calls, [self.artist.id])

    async def test_refreshes_stale_album_preserving_aggregation(self):
        old_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Old Title",
            release_date="2000",
            total_tracks=10,
            average_score=Decimal("4.6"),
            review_count=12,
            metadata_updated_at=(
                datetime.now(timezone.utc) - timedelta(days=31)
            ),
        )

        self.album_repository.album = old_album

        self.release_data["title"] = "Updated Title"
        self.release_data["date"] = "2003-03-25"

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Updated Title")
        self.assertEqual(result["total_tracks"], 13)

        self.assertEqual(result["average_score"], Decimal("4.6"))
        self.assertEqual(result["review_count"], 12)

        self.assertEqual(
            len(self.album_repository.metadata_updates),
            1,
        )

        update_data = self.album_repository.metadata_updates[0]

        self.assertEqual(update_data["artist_id"], self.artist.id)

    async def test_raises_not_found_when_release_does_not_exist(self):
        self.musicbrainz.release_data = None

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_mbid(
                self.album_mbid
            )

        self.assertEqual(self.album_repository.saved, [])

    async def test_rejects_release_without_artist_credit(self):
        self.release_data["artist-credit"] = []

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_mbid(
                self.album_mbid
            )

        self.assertEqual(self.album_repository.saved, [])

    async def test_preserves_stale_album_when_release_has_no_data(self):
        old_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Meteora",
            release_date="2003-03-25",
            total_tracks=13,
            average_score=Decimal("4.6"),
            review_count=12,
            metadata_updated_at=(
                datetime.now(timezone.utc) - timedelta(days=31)
            ),
        )

        self.album_repository.album = old_album
        self.musicbrainz.release_data = None

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Meteora")
        self.assertEqual(result["average_score"], Decimal("4.6"))
        self.assertEqual(result["review_count"], 12)

        self.assertEqual(
            self.album_repository.metadata_updates,
            [],
        )


if __name__ == "__main__":
    unittest.main()