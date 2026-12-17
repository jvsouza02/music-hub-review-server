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


class MusicBrainzReleaseBrowseTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_browses_official_releases_by_release_group(self):
        release_group_mbid = "11111111-1111-4111-8111-111111111111"

        expected_releases = [
            {
                "id": "22222222-2222-4222-8222-222222222222",
                "status": "Official",
                "date": "2000-10-24",
                "media": [
                    {
                        "track-count": 12,
                    }
                ],
            }
        ]

        client = self.create_client(
            {
                "release-count": 1,
                "releases": expected_releases,
            }
        )

        result = await client.browse_releases_by_release_group(
            release_group_mbid,
        )

        self.assertEqual(result, expected_releases)

        self.assertEqual(
            client._fetcher.calls,
            [
                {
                    "endpoint": "release",
                    "params": {
                        "release-group": release_group_mbid,
                        "status": "official",
                        "inc": "media",
                        "limit": 100,
                        "offset": 0,
                    },
                }
            ],
        )

    async def test_supports_pagination(self):
        release_group_mbid = "11111111-1111-4111-8111-111111111111"

        client = self.create_client(
            {
                "release-count": 150,
                "releases": [],
            }
        )

        result = await client.browse_releases_by_release_group(
            release_group_mbid,
            limit=50,
            offset=100,
        )

        self.assertEqual(result, [])

        params = client._fetcher.calls[0]["params"]

        self.assertEqual(params["limit"], 50)
        self.assertEqual(params["offset"], 100)

    async def test_returns_empty_list_when_response_is_missing(self):
        client = self.create_client(None)

        result = await client.browse_releases_by_release_group(
            "11111111-1111-4111-8111-111111111111",
        )

        self.assertEqual(result, [])

    async def test_returns_empty_list_when_releases_key_is_missing(self):
        client = self.create_client(
            {
                "release-count": 0,
            }
        )

        result = await client.browse_releases_by_release_group(
            "11111111-1111-4111-8111-111111111111",
        )

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
