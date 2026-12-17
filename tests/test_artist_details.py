import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.artist.entity import Artist
from src.domain.artist.exceptions import ArtistNotFoundException
from src.domain.artist.repository import IArtistRepository


class FakeArtistRepository:
    def __init__(self, artist=None):
        self.artist = artist
        self.saved = []
        self.metadata_updates = []

    async def get_by_mbid(self, artist_mbid):
        if (
            self.artist is not None
            and self.artist.mbid.casefold() == artist_mbid.casefold()
        ):
            return self.artist

        return None

    async def save(self, artist):
        self.artist = artist
        self.saved.append(artist)
        return artist

    async def update_metadata(
        self,
        artist_id,
        *,
        name,
        disambiguation,
        country,
        metadata_updated_at,
    ):
        self.metadata_updates.append(
            {
                "artist_id": artist_id,
                "name": name,
                "disambiguation": disambiguation,
                "country": country,
                "metadata_updated_at": metadata_updated_at,
            }
        )

        if self.artist is None or self.artist.id != artist_id:
            return None

        self.artist = self.artist.model_copy(
            update={
                "name": name,
                "disambiguation": disambiguation,
                "country": country,
                "metadata_updated_at": metadata_updated_at,
            }
        )

        return self.artist


class FakeMusicBrainzClient:
    def __init__(self, artist_data=None):
        self.artist_data = artist_data
        self.calls = []

    async def get_artist(self, mbid, inc=None):
        self.calls.append(mbid)
        return self.artist_data


class ArtistDetailsTests(unittest.IsolatedAsyncioTestCase):
    async def test_fetches_and_saves_artist_not_in_database(self):
        artist_mbid = str(uuid4())

        repository = FakeArtistRepository()

        musicbrainz = FakeMusicBrainzClient(
            {
                "id": artist_mbid,
                "name": "Radiohead",
                "disambiguation": "English rock band",
                "country": "GB",
            }
        )

        service = ArtistService(
            cast(IArtistRepository, repository),
            cast(IMusicBrainzClient, musicbrainz),
        )

        artist = await service.get_artist_by_mbid(artist_mbid)

        self.assertEqual(artist.mbid, artist_mbid)
        self.assertEqual(artist.name, "Radiohead")
        self.assertEqual(artist.country, "GB")
        self.assertIsNone(artist.average_score)
        self.assertEqual(artist.review_count, 0)
        self.assertEqual(len(repository.saved), 1)

    async def test_returns_fresh_local_artist_without_external_request(self):
        artist_mbid = str(uuid4())

        local_artist = Artist(
            mbid=artist_mbid,
            name="Radiohead",
            average_score=Decimal("4.5"),
            review_count=10,
            metadata_updated_at=datetime.now(UTC),
        )

        repository = FakeArtistRepository(local_artist)
        musicbrainz = FakeMusicBrainzClient()

        service = ArtistService(
            cast(IArtistRepository, repository),
            cast(IMusicBrainzClient, musicbrainz),
        )

        result = await service.get_artist_by_mbid(artist_mbid)

        self.assertIs(result, local_artist)
        self.assertEqual(musicbrainz.calls, [])

    async def test_refreshes_stale_artist_preserving_aggregation(self):
        artist_mbid = str(uuid4())

        old_artist = Artist(
            mbid=artist_mbid,
            name="Old Name",
            country="US",
            average_score=Decimal("4.3"),
            review_count=8,
            metadata_updated_at=(datetime.now(UTC) - timedelta(days=31)),
        )

        repository = FakeArtistRepository(old_artist)

        musicbrainz = FakeMusicBrainzClient(
            {
                "id": artist_mbid,
                "name": "New Name",
                "country": "GB",
            }
        )

        service = ArtistService(
            cast(IArtistRepository, repository),
            cast(IMusicBrainzClient, musicbrainz),
        )

        result = await service.get_artist_by_mbid(artist_mbid)

        self.assertEqual(result.name, "New Name")
        self.assertEqual(result.country, "GB")
        self.assertEqual(result.average_score, Decimal("4.3"))
        self.assertEqual(result.review_count, 8)
        self.assertEqual(len(repository.metadata_updates), 1)

    async def test_rejects_response_with_different_mbid(self):
        artist_mbid = str(uuid4())

        repository = FakeArtistRepository()

        musicbrainz = FakeMusicBrainzClient(
            {
                "id": str(uuid4()),
                "name": "Different Artist",
            }
        )

        service = ArtistService(
            cast(IArtistRepository, repository),
            cast(IMusicBrainzClient, musicbrainz),
        )

        with self.assertRaises(ArtistNotFoundException):
            await service.get_artist_by_mbid(artist_mbid)

        self.assertEqual(repository.saved, [])


if __name__ == "__main__":
    unittest.main()
