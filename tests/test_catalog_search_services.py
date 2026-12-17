import unittest
from decimal import Decimal
from types import SimpleNamespace
from typing import cast
from uuid import uuid4

from src.application.album.services import AlbumService
from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.application.track.services import TrackService
from src.domain.album.repository import IAlbumRepository
from src.domain.album_track.repository import IAlbumTrackRepository
from src.domain.artist.repository import IArtistRepository
from src.domain.track.repository import ITrackRepository


class FakeMusicBrainzClient:
    def __init__(self):
        self.results = {
            "artist": [],
            "release-group": [],
        }

        self.calls = []

    async def search(
        self,
        query: str,
        entity_type: str,
        limit: int = 25,
        offset: int = 0,
    ):
        self.calls.append(
            {
                "query": query,
                "entity_type": entity_type,
                "limit": limit,
                "offset": offset,
            }
        )

        return self.results.get(entity_type, [])


class FakeArtistRepository:
    def __init__(self):
        self.artists = []
        self.local_search_artists = []
        self.received_mbids = []

    async def search_local(self, query, limit=25):
        self.local_search_query = query
        self.local_search_limit = limit
        return self.local_search_artists[:limit]

    async def get_by_mbids(self, artist_mbids):
        self.received_mbids = artist_mbids

        mbids = set(artist_mbids)

        return [artist for artist in self.artists if artist.mbid in mbids]


class FakeAlbumRepository:
    def __init__(self):
        self.albums = []
        self.local_search_albums = []
        self.received_mbids = []

    async def search_local(self, query, limit=25):
        self.local_search_query = query
        self.local_search_limit = limit
        return self.local_search_albums[:limit]

    async def get_by_mbids(self, album_mbids):
        self.received_mbids = album_mbids

        mbids = set(album_mbids)

        return [album for album in self.albums if album.mbid in mbids]


class FakeTrackRepository:
    def __init__(self):
        self.local_search_tracks = []

    async def search_local(self, query, limit=25):
        self.local_search_query = query
        self.local_search_limit = limit
        return self.local_search_tracks[:limit]

    async def get_by_album(self, album_id):
        return []

    async def save_many(self, tracks):
        return list(tracks)


class FakeAlbumTrackRepository:
    async def get_by_album(self, album_id):
        return []

    async def get_by_track(self, track_id):
        return []

    async def replace_for_album(self, album_id, associations):
        pass


class CatalogSearchServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.musicbrainz = FakeMusicBrainzClient()

        self.artist_repository = FakeArtistRepository()
        self.album_repository = FakeAlbumRepository()

        self.track_repository = FakeTrackRepository()
        self.album_track_repository = FakeAlbumTrackRepository()

        self.artist_service = ArtistService(
            cast(IArtistRepository, self.artist_repository),
            cast(IMusicBrainzClient, self.musicbrainz),
        )

        self.track_service = TrackService(
            cast(ITrackRepository, self.track_repository),
            cast(IMusicBrainzClient, self.musicbrainz),
        )

        self.album_service = AlbumService(
            album_repository=cast(IAlbumRepository, self.album_repository),
            musicbrainz_client=cast(IMusicBrainzClient, self.musicbrainz),
            artist_service=self.artist_service,
            track_repository=cast(ITrackRepository, self.track_repository),
            album_track_repository=cast(
                IAlbumTrackRepository,
                self.album_track_repository,
            ),
        )

    async def test_artist_search_merges_local_ratings(self):
        artist_mbid = str(uuid4())

        self.musicbrainz.results["artist"] = [
            {
                "id": artist_mbid,
                "name": "Radiohead",
                "disambiguation": "English alternative rock band",
                "country": "GB",
            }
        ]

        self.artist_repository.artists = [
            SimpleNamespace(
                mbid=artist_mbid,
                average_score=Decimal("4.8"),
                review_count=12,
            )
        ]

        results = await self.artist_service.search_artists(" Radiohead ")

        self.assertEqual(len(results), 1)

        self.assertEqual(results[0]["mbid"], artist_mbid)
        self.assertEqual(results[0]["name"], "Radiohead")
        self.assertEqual(results[0]["average_score"], 4.8)
        self.assertEqual(results[0]["review_count"], 12)

        self.assertEqual(
            self.musicbrainz.calls[0]["entity_type"],
            "artist",
        )

        self.assertEqual(
            self.musicbrainz.calls[0]["query"],
            '(artist:"Radiohead" OR alias:"Radiohead" OR sortname:"Radiohead")',
        )

    async def test_artist_search_prefers_exact_name_matches(self):
        exact_mbid = str(uuid4())
        self.musicbrainz.results["artist"] = [
            {"id": str(uuid4()), "name": "Sleep Toucan"},
            {"id": exact_mbid, "name": "Sleep Token"},
            {"id": str(uuid4()), "name": "Sleep Broken"},
            {"id": str(uuid4()), "name": "Token"},
        ]

        results = await self.artist_service.search_artists("Sleep Token")

        self.assertEqual([item["name"] for item in results], ["Sleep Token"])
        self.assertEqual(results[0]["mbid"], exact_mbid)

    async def test_artist_without_local_record_has_no_rating(self):
        artist_mbid = str(uuid4())

        self.musicbrainz.results["artist"] = [
            {
                "id": artist_mbid,
                "name": "External Artist",
            }
        ]

        results = await self.artist_service.search_artists("External Artist")

        self.assertEqual(len(results), 1)
        self.assertIsNone(results[0]["average_score"])
        self.assertEqual(results[0]["review_count"], 0)

    async def test_album_search_merges_local_ratings_and_artist_credit(self):
        release_group_mbid = str(uuid4())
        artist_mbid = str(uuid4())

        self.musicbrainz.results["release-group"] = [
            {
                "id": release_group_mbid,
                "title": "Meteora",
                "primary-type": "Album",
                "first-release-date": "2003-03-25",
                "track-count": 13,
                "artist-credit": [
                    {
                        "name": "Linkin Park",
                        "artist": {
                            "id": artist_mbid,
                            "name": "Linkin Park",
                        },
                    }
                ],
            }
        ]

        self.album_repository.albums = [
            SimpleNamespace(
                mbid=release_group_mbid,
                average_score=Decimal("4.7"),
                review_count=20,
            )
        ]

        results = await self.album_service.search_albums("Meteora")

        self.assertEqual(len(results), 1)

        self.assertEqual(
            results[0]["mbid"],
            release_group_mbid,
        )

        self.assertEqual(results[0]["title"], "Meteora")
        self.assertEqual(results[0]["artist_name"], "Linkin Park")
        self.assertEqual(results[0]["artist_mbid"], artist_mbid)
        self.assertEqual(results[0]["release_date"], "2003-03-25")
        self.assertEqual(results[0]["total_tracks"], 13)

        self.assertEqual(results[0]["average_score"], 4.7)
        self.assertEqual(results[0]["review_count"], 20)

        self.assertEqual(
            self.musicbrainz.calls[0]["entity_type"],
            "release-group",
        )
        album_query = self.musicbrainz.calls[0]["query"]
        self.assertIn("primarytype:album", album_query)
        self.assertIn("status:official", album_query)
        self.assertIn('releasegroup:"Meteora"', album_query)
        self.assertIn('artistname:"Meteora"', album_query)

        self.assertEqual(
            self.album_repository.received_mbids,
            [release_group_mbid],
        )

    async def test_album_without_local_record_has_no_rating(self):
        release_group_mbid = str(uuid4())

        self.musicbrainz.results["release-group"] = [
            {
                "id": release_group_mbid,
                "title": "External Album",
                "primary-type": "Album",
                "first-release-date": "2020",
            }
        ]

        results = await self.album_service.search_albums("External Album")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["mbid"], release_group_mbid)
        self.assertEqual(results[0]["title"], "External Album")
        self.assertIsNone(results[0]["average_score"])
        self.assertEqual(results[0]["review_count"], 0)
        self.assertIsNone(results[0]["artist_mbid"])
        self.assertIsNone(results[0]["artist_name"])
        self.assertIsNone(results[0]["total_tracks"])

        self.assertEqual(
            self.musicbrainz.calls[0]["entity_type"],
            "release-group",
        )

    async def test_album_search_excludes_non_album_release_groups(self):
        album_mbid = str(uuid4())
        single_mbid = str(uuid4())
        self.musicbrainz.results["release-group"] = [
            {
                "id": album_mbid,
                "title": "Take Me Back to Eden",
                "primary-type": "Album",
                "artist-credit": [{"name": "Sleep Token"}],
            },
            {
                "id": single_mbid,
                "title": "Sleep Token Single",
                "primary-type": "Single",
                "artist-credit": [{"name": "Sleep Token"}],
            },
        ]

        results = await self.album_service.search_albums("Sleep Token")

        self.assertEqual([item["mbid"] for item in results], [album_mbid])
        self.assertEqual(self.album_repository.received_mbids, [album_mbid])

    async def test_blank_queries_do_not_call_musicbrainz(self):
        artist_results = await self.artist_service.search_artists("   ")
        album_results = await self.album_service.search_albums("   ")

        self.assertEqual(artist_results, [])
        self.assertEqual(album_results, [])
        self.assertEqual(self.musicbrainz.calls, [])

    async def test_local_artist_search_returns_database_records_without_musicbrainz(
        self,
    ):
        artist_mbid = str(uuid4())
        self.artist_repository.local_search_artists = [
            SimpleNamespace(
                mbid=artist_mbid,
                name="Sleep Token",
                disambiguation="English metal band",
                country="GB",
                average_score=Decimal("4.9"),
                review_count=18,
            )
        ]

        results = await self.artist_service.search_local_artists(" Sleep   Token ")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["mbid"], artist_mbid)
        self.assertEqual(results[0]["name"], "Sleep Token")
        self.assertEqual(results[0]["average_score"], 4.9)
        self.assertEqual(results[0]["review_count"], 18)
        self.assertEqual(self.artist_repository.local_search_query, "Sleep Token")
        self.assertEqual(self.musicbrainz.calls, [])

    async def test_local_album_search_includes_artist_and_release_group_context(self):
        album_mbid = str(uuid4())
        artist_mbid = str(uuid4())
        album = SimpleNamespace(
            mbid=album_mbid,
            title="Take Me Back To Eden",
            release_date="2023-05-19",
            total_tracks=12,
            average_score=Decimal("4.8"),
            review_count=9,
        )
        self.album_repository.local_search_albums = [
            (album, "Sleep Token", artist_mbid)
        ]

        results = await self.album_service.search_local_albums("Sleep Token")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["mbid"], album_mbid)
        self.assertEqual(results[0]["artist_name"], "Sleep Token")
        self.assertEqual(results[0]["artist_mbid"], artist_mbid)
        self.assertEqual(results[0]["average_score"], 4.8)
        self.assertEqual(self.musicbrainz.calls, [])

    async def test_local_track_search_includes_associated_album_and_artist(self):
        track_mbid = str(uuid4())
        album_mbid = str(uuid4())
        track = SimpleNamespace(
            mbid=track_mbid,
            title="The Summoning",
            average_score=Decimal("4.7"),
            review_count=6,
        )
        self.track_repository.local_search_tracks = [
            (track, album_mbid, "Take Me Back To Eden", "Sleep Token")
        ]

        results = await self.track_service.search_local_tracks("Sleep Token")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["mbid"], track_mbid)
        self.assertEqual(results[0]["album_mbid"], album_mbid)
        self.assertEqual(results[0]["album_title"], "Take Me Back To Eden")
        self.assertEqual(results[0]["artist_name"], "Sleep Token")
        self.assertEqual(results[0]["average_score"], 4.7)
        self.assertEqual(self.musicbrainz.calls, [])


if __name__ == "__main__":
    unittest.main()
