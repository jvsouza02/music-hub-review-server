import asyncio
import unittest

import httpx
from redis.exceptions import RedisError

from src.domain.music.exceptions import MusicCatalogUnavailableException
from src.infrastructure.external.musicbrainz.circuit_breaker import (
    CircuitOpenError,
)
from src.infrastructure.external.musicbrainz.client import MusicBrainzClient
from src.infrastructure.external.musicbrainz.cache import SimpleTTLCache
from src.infrastructure.external.musicbrainz.http_fetcher import _should_retry


def create_http_error(status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request(
        "GET",
        "https://musicbrainz.org/ws/2/artist",
    )

    response = httpx.Response(
        status_code=status_code,
        request=request,
    )

    return httpx.HTTPStatusError(
        f"HTTP {status_code}",
        request=request,
        response=response,
    )


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.get_calls = 0
        self.set_calls = 0

    async def get(self, key):
        self.get_calls += 1
        return self.values.get(key)

    async def set(self, key, value, ttl=3600):
        self.set_calls += 1
        self.values[key] = value

    async def delete(self, key):
        self.values.pop(key, None)


class RedisReadFailure(FakeRedis):
    async def get(self, key):
        self.get_calls += 1
        raise RedisError("Redis is unavailable")


class RedisWriteFailure(FakeRedis):
    async def set(self, key, value, ttl=3600):
        self.set_calls += 1
        raise RedisError("Redis is unavailable")


class FakeFetcher:
    def __init__(self, error=None, started=None, release=None):
        self.error = error
        self.started = started
        self.release = release
        self.calls = 0

    async def fetch(self, endpoint, params=None):
        self.calls += 1

        if self.started:
            self.started.set()

        if self.release:
            await self.release.wait()

        if self.error:
            raise self.error

        return {"artists": [{"id": "test-artist"}]}


class FakeBreaker:
    def __init__(self, error=None):
        self.error = error

    async def call(self, operation, *args, **kwargs):
        if self.error:
            raise self.error

        return await operation(*args, **kwargs)


class MusicBrainzClientErrorTests(unittest.IsolatedAsyncioTestCase):
    def create_client(self, fetcher, breaker=None):
        client = object.__new__(MusicBrainzClient)

        client._redis = FakeRedis()
        client._fetcher = fetcher
        client._breaker = breaker or FakeBreaker()

        client._inflight = {}
        client._inflight_lock = asyncio.Lock()
        client._local_cache = SimpleTTLCache(max_size=100)
        client._local_cache_ttl = 60

        return client

    async def test_translates_upstream_http_errors(self):
        for status_code in (429, 500, 502, 503, 504):
            with self.subTest(status_code=status_code):
                error = create_http_error(status_code)

                client = self.create_client(
                    FakeFetcher(error=error)
                )

                with self.assertRaises(
                    MusicCatalogUnavailableException
                ) as context:
                    await client._get("artist/test", None)

                self.assertEqual(context.exception.status_code, 503)

    async def test_translates_connection_error(self):
        request = httpx.Request(
            "GET",
            "https://musicbrainz.org/ws/2/artist",
        )

        error = httpx.ConnectError(
            "Connection failed",
            request=request,
        )

        client = self.create_client(
            FakeFetcher(error=error)
        )

        with self.assertRaises(
            MusicCatalogUnavailableException
        ) as context:
            await client._get("artist/test", None)

        self.assertEqual(context.exception.status_code, 503)

    async def test_translates_timeout_error(self):
        request = httpx.Request(
            "GET",
            "https://musicbrainz.org/ws/2/artist",
        )

        error = httpx.ReadTimeout(
            "Request timed out",
            request=request,
        )

        client = self.create_client(
            FakeFetcher(error=error)
        )

        with self.assertRaises(
            MusicCatalogUnavailableException
        ):
            await client._get("artist/test", None)

    async def test_translates_open_circuit_breaker(self):
        client = self.create_client(
            FakeFetcher(),
            breaker=FakeBreaker(
                error=CircuitOpenError("Circuit Breaker OPEN")
            ),
        )

        with self.assertRaises(
            MusicCatalogUnavailableException
        ) as context:
            await client._get("artist/test", None)

        self.assertEqual(context.exception.status_code, 503)

    async def test_does_not_translate_unrelated_client_errors(self):
        error = create_http_error(400)

        client = self.create_client(
            FakeFetcher(error=error)
        )

        with self.assertRaises(httpx.HTTPStatusError) as context:
            await client._get("artist/test", None)

        self.assertIs(context.exception, error)

    async def test_concurrent_requests_share_same_fetch(self):
        started = asyncio.Event()
        release = asyncio.Event()

        fetcher = FakeFetcher(
            started=started,
            release=release,
        )

        client = self.create_client(fetcher)

        first_request = asyncio.create_task(
            client._get("artist/test", None)
        )

        await asyncio.wait_for(started.wait(), timeout=2)

        second_request = asyncio.create_task(
            client._get("artist/test", None)
        )

        await asyncio.sleep(0)

        release.set()

        first_result, second_result = await asyncio.wait_for(
            asyncio.gather(
                first_request,
                second_request,
            ),
            timeout=2,
        )

        self.assertEqual(first_result, second_result)
        self.assertEqual(fetcher.calls, 1)


    async def test_redis_read_failure_bypasses_cache(self):
        fetcher = FakeFetcher()
        client = self.create_client(fetcher)
        client._redis = RedisReadFailure()

        result = await client._get("artist", {"query": "Radiohead"})

        self.assertEqual(result, {"artists": [{"id": "test-artist"}]})
        self.assertEqual(fetcher.calls, 1)

    async def test_redis_write_failure_does_not_discard_upstream_result(self):
        fetcher = FakeFetcher()
        client = self.create_client(fetcher)
        client._redis = RedisWriteFailure()

        result = await client._get("artist", {"query": "Radiohead"})

        self.assertEqual(result, {"artists": [{"id": "test-artist"}]})
        self.assertEqual(fetcher.calls, 1)

    async def test_memory_cache_avoids_repeated_redis_and_upstream_requests(self):
        fetcher = FakeFetcher()
        redis = FakeRedis()
        client = self.create_client(fetcher)
        client._redis = redis

        first_result = await client._get("artist", {"query": "Radiohead"})
        second_result = await client._get("artist", {"query": "Radiohead"})

        self.assertEqual(first_result, second_result)
        self.assertEqual(fetcher.calls, 1)
        self.assertEqual(redis.get_calls, 1)

    async def test_cache_key_collapses_repeated_whitespace(self):
        client = self.create_client(FakeFetcher())

        first_key = client._cache_key("artist", {"query": "Linkin Park"})
        second_key = client._cache_key("artist", {"query": "  Linkin   Park  "})

        self.assertEqual(first_key, second_key)

    async def test_rate_limit_response_is_retryable(self):
        error = create_http_error(429)

        self.assertTrue(_should_retry(error))


if __name__ == "__main__":
    unittest.main()