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
    def __init__(self):
        self.artist_by_id = None
        self.artist_by_mbid = None
        self.artists_by_mbids = []
        self.local_artists = []
        self.all_artists = []
        self.updated_artist = None
        self.search_local_calls = []
        self.get_by_mbids_calls = []
        self.get_all_calls = []

    async def get_by_id(self, artist_id):
        return self.artist_by_id

    async def get_by_mbid(self, artist_mbid):
        return self.artist_by_mbid

    async def get_by_mbids(self, artist_mbids):
        self.get_by_mbids_calls.append(artist_mbids)
        return self.artists_by_mbids

    async def search_local(self, query, limit=25):
        self.search_local_calls.append((query, limit))
        return self.local_artists[:limit]

    async def get_all(self, limit, offset=0):
        self.get_all_calls.append((limit, offset))
        return self.all_artists

    async def update_metadata(
        self,
        artist_id,
        *,
        name,
        disambiguation,
        country,
        metadata_updated_at,
    ):
        return self.updated_artist


class FakeMusicBrainzClient:
    def __init__(self):
        self.artist_data = None
        self.search_results = []
        self.artist_calls = []
        self.search_calls = []

    async def get_artist(self, artist_mbid, inc=None):
        self.artist_calls.append(artist_mbid)
        return self.artist_data

    async def search(self, query, entity_type, limit=25, offset=0):
        self.search_calls.append(
            {
                "query": query,
                "entity_type": entity_type,
                "limit": limit,
                "offset": offset,
            }
        )
        return self.search_results


class ArtistServiceEdgeCaseTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repository = FakeArtistRepository()
        self.musicbrainz = FakeMusicBrainzClient()
        self.service = ArtistService(
            cast(IArtistRepository, self.repository),
            cast(IMusicBrainzClient, self.musicbrainz),
        )

    async def test_get_artist_by_id_returns_repository_artist(self):
        artist = Artist(mbid=str(uuid4()), name="Radiohead")
        self.repository.artist_by_id = artist

        result = await self.service.get_artist_by_id(artist.id)

        self.assertIs(result, artist)

    async def test_get_artist_by_id_raises_when_artist_is_missing(self):
        with self.assertRaises(ArtistNotFoundException):
            await self.service.get_artist_by_id(uuid4())

    async def test_stale_artist_is_preserved_when_musicbrainz_data_is_invalid(self):
        artist_mbid = str(uuid4())
        stale_artist = Artist(
            mbid=artist_mbid,
            name="Original Name",
            metadata_updated_at=datetime.now(UTC) - timedelta(days=31),
        )
        self.repository.artist_by_mbid = stale_artist
        self.musicbrainz.artist_data = {"id": artist_mbid, "name": "   "}

        result = await self.service.get_artist_by_mbid(artist_mbid)

        self.assertIs(result, stale_artist)
        self.assertEqual(self.musicbrainz.artist_calls, [artist_mbid])

    async def test_stale_artist_uses_refreshed_entity_when_update_returns_none(self):
        artist_mbid = str(uuid4())
        stale_artist = Artist(
            mbid=artist_mbid,
            name="Old Name",
            country="US",
            average_score=Decimal("4.4"),
            review_count=9,
            metadata_updated_at=datetime.now(UTC) - timedelta(days=31),
        )
        self.repository.artist_by_mbid = stale_artist
        self.repository.updated_artist = None
        self.musicbrainz.artist_data = {
            "id": artist_mbid,
            "name": "New Name",
            "country": "GB",
        }

        result = await self.service.get_artist_by_mbid(artist_mbid)

        self.assertEqual(result.name, "New Name")
        self.assertEqual(result.country, "GB")
        self.assertEqual(result.average_score, Decimal("4.4"))
        self.assertEqual(result.review_count, 9)

    async def test_search_local_artists_returns_empty_for_blank_query(self):
        result = await self.service.search_local_artists("  \t  ")

        self.assertEqual(result, [])
        self.assertEqual(self.repository.search_local_calls, [])

    async def test_search_local_artists_preserves_missing_average_score(self):
        artist = Artist(
            mbid=str(uuid4()),
            name="Unrated Artist",
            average_score=None,
            review_count=0,
        )
        self.repository.local_artists = [artist]

        result = await self.service.search_local_artists(" Unrated   Artist ")

        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]["average_score"])
        self.assertEqual(result[0]["review_count"], 0)
        self.assertEqual(self.repository.search_local_calls, [("Unrated Artist", 25)])

    async def test_search_artists_returns_empty_when_musicbrainz_has_no_results(self):
        result = await self.service.search_artists("Radiohead")

        self.assertEqual(result, [])
        self.assertEqual(self.repository.get_by_mbids_calls, [])

    async def test_search_artists_returns_empty_when_results_have_no_mbids(self):
        self.musicbrainz.search_results = [
            {"name": "Artist without identifier"},
            {"id": "", "name": "Empty identifier"},
        ]

        result = await self.service.search_artists("Radiohead")

        self.assertEqual(result, [])
        self.assertEqual(self.repository.get_by_mbids_calls, [])

    async def test_search_artists_skips_results_without_id_or_name(self):
        valid_mbid = str(uuid4())
        id_without_name = str(uuid4())
        self.musicbrainz.search_results = [
            {"id": id_without_name},
            {"name": "Artist without identifier"},
            {"id": valid_mbid, "name": "Radiohead"},
        ]

        result = await self.service.search_artists("Radiohead")

        self.assertEqual([item["name"] for item in result], ["Radiohead"])
        self.assertEqual(
            self.repository.get_by_mbids_calls,
            [[id_without_name, valid_mbid]],
        )

    async def test_search_artists_keeps_results_when_no_exact_name_match_exists(self):
        self.musicbrainz.search_results = [
            {"id": str(uuid4()), "name": "Sleep Toucan"},
            {"id": str(uuid4()), "name": "Token"},
        ]

        result = await self.service.search_artists("Sleep Token")

        self.assertEqual(
            [item["name"] for item in result],
            ["Sleep Toucan", "Token"],
        )

    async def test_search_artists_preserves_local_review_count_without_average_score(
        self,
    ):
        artist_mbid = str(uuid4())
        local_artist = Artist(
            mbid=artist_mbid,
            name="Radiohead",
            average_score=None,
            review_count=7,
        )
        self.repository.artists_by_mbids = [local_artist]
        self.musicbrainz.search_results = [
            {"id": artist_mbid, "name": "Radiohead"},
        ]

        result = await self.service.search_artists("Radiohead")

        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]["average_score"])
        self.assertEqual(result[0]["review_count"], 7)

    async def test_get_all_artist_forwards_pagination_to_repository(self):
        artists = [Artist(mbid=str(uuid4()), name="Radiohead")]
        self.repository.all_artists = artists

        result = await self.service.get_all_artist(limit=10, offset=20)

        self.assertIs(result, artists)
        self.assertEqual(self.repository.get_all_calls, [(10, 20)])


if __name__ == "__main__":
    unittest.main()
