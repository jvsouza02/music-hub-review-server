import asyncio
import unittest
from typing import cast

from src.infrastructure.cache.redis_client import RedisClient
from src.infrastructure.external.musicbrainz.cache import SimpleTTLCache
from src.infrastructure.external.musicbrainz.circuit_breaker import CircuitBreaker
from src.infrastructure.external.musicbrainz.client import MusicBrainzClient
from src.infrastructure.external.musicbrainz.http_fetcher import MusicBrainzFetcher


class FakeRedis:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ttl=3600):
        self.values[key] = value


class FakeFetcher:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def fetch(self, endpoint, params=None):
        self.calls.append(
            {
                "endpoint": endpoint,
                "params": params,
            }
        )

        return self.response


class FakeBreaker:
    async def call(self, operation, *args, **kwargs):
        return await operation(*args, **kwargs)


class MusicBrainzReleaseGroupBrowseTests(unittest.IsolatedAsyncioTestCase):
    def create_client(self, response):
        client = object.__new__(MusicBrainzClient)

        client._redis = cast(RedisClient, FakeRedis())
        client._fetcher = cast(MusicBrainzFetcher, FakeFetcher(response))
        client._breaker = cast(CircuitBreaker, FakeBreaker())
        client._inflight = {}
        client._inflight_lock = asyncio.Lock()
        client._local_cache = SimpleTTLCache(max_size=100)
        client._local_cache_ttl = 60

        return client

    async def test_browses_album_release_groups_by_artist(self):
        artist_mbid = "11111111-1111-4111-8111-111111111111"

        expected_groups = [
            {
                "id": "22222222-2222-4222-8222-222222222222",
                "title": "Hybrid Theory",
                "primary-type": "Album",
                "secondary-types": [],
                "first-release-date": "2000-10-24",
            },
        ]

        client = self.create_client(
            {
                "release-group-count": 1,
                "release-groups": expected_groups,
            }
        )

        result = await client.browse_release_groups_by_artist(
            artist_mbid,
        )

        self.assertEqual(result, expected_groups)

        self.assertEqual(
            client._fetcher.calls,
            [
                {
                    "endpoint": "release-group",
                    "params": {
                        "artist": artist_mbid,
                        "type": "album",
                        "release-group-status": "website-default",
                        "limit": 100,
                        "offset": 0,
                    },
                },
            ],
        )

    async def test_supports_pagination(self):
        artist_mbid = "11111111-1111-4111-8111-111111111111"

        client = self.create_client(
            {
                "release-group-count": 150,
                "release-groups": [],
            }
        )

        result = await client.browse_release_groups_by_artist(
            artist_mbid,
            limit=50,
            offset=100,
        )

        self.assertEqual(result, [])

        self.assertEqual(
            client._fetcher.calls[0]["params"]["limit"],
            50,
        )
        self.assertEqual(
            client._fetcher.calls[0]["params"]["offset"],
            100,
        )

    async def test_returns_empty_list_when_musicbrainz_has_no_data(self):
        artist_mbid = "11111111-1111-4111-8111-111111111111"

        client = self.create_client(None)

        result = await client.browse_release_groups_by_artist(
            artist_mbid,
        )

        self.assertEqual(result, [])

    async def test_returns_empty_list_when_response_has_no_release_groups(self):
        artist_mbid = "11111111-1111-4111-8111-111111111111"

        client = self.create_client(
            {
                "release-group-count": 0,
            }
        )

        result = await client.browse_release_groups_by_artist(
            artist_mbid,
        )

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
