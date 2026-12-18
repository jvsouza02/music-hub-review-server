import asyncio
import json
import unittest
from typing import Any, cast
from unittest.mock import AsyncMock, call, patch

import httpx
from redis.exceptions import RedisError

from src.domain.music.exceptions import MusicCatalogUnavailableException
from src.infrastructure.cache.redis_client import RedisClient
from src.infrastructure.external.musicbrainz.cache import SimpleTTLCache
from src.infrastructure.external.musicbrainz.circuit_breaker import CircuitBreaker
from src.infrastructure.external.musicbrainz.client import MusicBrainzClient
from src.infrastructure.external.musicbrainz.http_fetcher import MusicBrainzFetcher


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.get_calls = 0
        self.set_calls = 0
        self.delete_calls = 0
        self.get_error: RedisError | None = None
        self.set_error: RedisError | None = None
        self.delete_error: RedisError | None = None

    async def get(self, key: str) -> str | None:
        self.get_calls += 1
        if self.get_error is not None:
            raise self.get_error
        return self.values.get(key)

    async def set(self, key: str, value: str, ttl: int = 3600) -> None:
        self.set_calls += 1
        if self.set_error is not None:
            raise self.set_error
        self.values[key] = value

    async def delete(self, key: str) -> None:
        self.delete_calls += 1
        if self.delete_error is not None:
            raise self.delete_error
        self.values.pop(key, None)


class FakeFetcher:
    def __init__(
        self,
        response: dict | None = None,
        error: BaseException | None = None,
        started: asyncio.Event | None = None,
        release: asyncio.Event | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.started = started
        self.release = release
        self.calls: list[tuple[str, dict | None]] = []

    async def fetch(self, endpoint: str, params: dict | None = None) -> dict | None:
        self.calls.append((endpoint, params))
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            await self.release.wait()
        if self.error is not None:
            raise self.error
        return self.response


class FakeBreaker:
    async def call(self, operation, *args, **kwargs):
        return await operation(*args, **kwargs)


def make_client(
    fetcher: FakeFetcher | None = None,
    redis: FakeRedis | None = None,
) -> MusicBrainzClient:
    client = object.__new__(MusicBrainzClient)
    client._redis = cast(RedisClient, redis or FakeRedis())
    client._fetcher = cast(MusicBrainzFetcher, fetcher or FakeFetcher({"ok": True}))
    client._breaker = cast(CircuitBreaker, FakeBreaker())
    client._inflight = {}
    client._inflight_lock = asyncio.Lock()
    client._local_cache = SimpleTTLCache(max_size=100)
    client._local_cache_ttl = 60
    return client


class MusicBrainzClientConstructionTests(unittest.IsolatedAsyncioTestCase):
    def test_constructor_normalizes_base_url_and_builds_user_agent(self):
        with (
            patch(
                "src.infrastructure.external.musicbrainz.client.TokenBucket"
            ) as bucket_factory,
            patch(
                "src.infrastructure.external.musicbrainz.client.CircuitBreaker"
            ) as breaker_factory,
            patch(
                "src.infrastructure.external.musicbrainz.client.MusicBrainzFetcher"
            ) as fetcher_factory,
            patch(
                "src.infrastructure.external.musicbrainz.client.RedisClient"
            ) as redis_factory,
            patch(
                "src.infrastructure.external.musicbrainz.client.SimpleTTLCache"
            ) as cache_factory,
        ):
            client = MusicBrainzClient(
                "music hub review",
                "2.4.1",
                " contact@example.test ",
                base_url="https://mb.example.test/ws/2/",
                timeout=8.5,
            )

        self.assertEqual(client.base_url, "https://mb.example.test/ws/2")
        self.assertEqual(
            client.headers,
            {
                "User-Agent": "MusicHubReview/2.4.1 (contact@example.test)",
                "Accept": "application/json",
            },
        )
        breaker_factory.assert_called_once_with(
            failure_threshold=5,
            recovery_timeout=60.0,
        )
        fetcher_factory.assert_called_once_with(
            base_url="https://mb.example.test/ws/2/",
            headers=client.headers,
            timeout=8.5,
            token_bucket=bucket_factory.return_value,
        )
        redis_factory.assert_called_once_with(
            socket_connect_timeout=0.75,
            socket_timeout=0.75,
        )
        cache_factory.assert_called_once_with(max_size=500)

    async def test_aclose_closes_redis_even_when_fetcher_close_fails(self):
        client = object.__new__(MusicBrainzClient)
        fetcher = cast(Any, type("Fetcher", (), {})())
        fetcher.aclose = AsyncMock(side_effect=RuntimeError("fetcher close failed"))
        redis = cast(Any, type("Redis", (), {})())
        redis.close = AsyncMock()
        client._fetcher = cast(MusicBrainzFetcher, fetcher)
        client._redis = cast(RedisClient, redis)

        with self.assertRaisesRegex(RuntimeError, "fetcher close failed"):
            await client.aclose()

        fetcher.aclose.assert_awaited_once()
        redis.close.assert_awaited_once()

    async def test_async_context_manager_returns_client_and_closes_it(self):
        client = object.__new__(MusicBrainzClient)
        close_client = AsyncMock()
        client.aclose = close_client

        entered = await client.__aenter__()
        self.assertIs(entered, client)

        await client.__aexit__(None, None, None)
        close_client.assert_awaited_once()


class MusicBrainzClientCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_valid_redis_json_is_returned_and_promoted_to_memory_cache(self):
        redis = FakeRedis()
        fetcher = FakeFetcher({"unexpected": True})
        client = make_client(fetcher, redis)
        params = {"query": "Radiohead"}
        key = f"mbz:{client._cache_key('artist', params)}"
        expected = {"artists": [{"id": "artist-mbid"}]}
        redis.values[key] = json.dumps(expected)

        result = await client._get("artist", params, ttl_seconds=300)

        self.assertEqual(result, expected)
        self.assertEqual(fetcher.calls, [])
        self.assertEqual(redis.set_calls, 0)
        self.assertEqual(client._local_cache.get(key, ttl=60), expected)

    async def test_invalid_redis_json_is_deleted_before_upstream_fetch(self):
        redis = FakeRedis()
        fetcher = FakeFetcher({"artists": []})
        client = make_client(fetcher, redis)
        key = f"mbz:{client._cache_key('artist', {'query': 'Radiohead'})}"
        redis.values[key] = "{invalid-json"

        result = await client._get("artist", {"query": "Radiohead"})

        self.assertEqual(result, {"artists": []})
        self.assertEqual(redis.delete_calls, 1)
        self.assertEqual(fetcher.calls, [("artist", {"query": "Radiohead"})])

    async def test_invalid_json_cache_delete_failure_does_not_block_fetch(self):
        redis = FakeRedis()
        redis.delete_error = RedisError("delete unavailable")
        fetcher = FakeFetcher({"artists": [{"id": "fresh"}]})
        client = make_client(fetcher, redis)
        key = f"mbz:{client._cache_key('artist', {'query': 'Radiohead'})}"
        redis.values[key] = "not-json"

        result = await client._get("artist", {"query": "Radiohead"})

        self.assertEqual(result, {"artists": [{"id": "fresh"}]})
        self.assertEqual(redis.delete_calls, 1)
        self.assertEqual(len(fetcher.calls), 1)

    async def test_none_upstream_response_is_not_cached(self):
        redis = FakeRedis()
        fetcher = FakeFetcher(response=None)
        client = make_client(fetcher, redis)
        params = {"query": "missing artist"}

        first = await client._get("artist", params)
        second = await client._get("artist", params)

        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(len(fetcher.calls), 2)
        self.assertEqual(redis.set_calls, 0)


class MusicBrainzClientSingleFlightTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelling_owner_cancels_shared_future_and_cleans_inflight(self):
        started = asyncio.Event()
        release = asyncio.Event()
        client = make_client(FakeFetcher(started=started, release=release))

        owner = asyncio.create_task(client._get("artist/test", None))
        await asyncio.wait_for(started.wait(), timeout=2)
        owner.cancel()

        with self.assertRaises(asyncio.CancelledError):
            await owner

        self.assertEqual(client._inflight, {})

    async def test_cancelling_waiter_does_not_cancel_owner_request(self):
        started = asyncio.Event()
        release = asyncio.Event()
        fetcher = FakeFetcher({"artists": []}, started=started, release=release)
        client = make_client(fetcher)

        owner = asyncio.create_task(client._get("artist/test", None))
        await asyncio.wait_for(started.wait(), timeout=2)
        waiter = asyncio.create_task(client._get("artist/test", None))
        await asyncio.sleep(0)
        waiter.cancel()

        with self.assertRaises(asyncio.CancelledError):
            await waiter

        release.set()
        result = await asyncio.wait_for(owner, timeout=2)

        self.assertEqual(result, {"artists": []})
        self.assertEqual(len(fetcher.calls), 1)
        self.assertEqual(client._inflight, {})

    async def test_shared_upstream_failure_reaches_waiter_and_cleans_inflight(self):
        request = httpx.Request("GET", "https://musicbrainz.org/ws/2/artist")
        started = asyncio.Event()
        release = asyncio.Event()
        error = httpx.ConnectError("upstream unavailable", request=request)
        fetcher = FakeFetcher(error=error, started=started, release=release)
        client = make_client(fetcher)

        owner = asyncio.create_task(client._get("artist/test", None))
        await asyncio.wait_for(started.wait(), timeout=2)
        waiter = asyncio.create_task(client._get("artist/test", None))
        await asyncio.sleep(0)
        release.set()

        results = await asyncio.wait_for(
            asyncio.gather(owner, waiter, return_exceptions=True),
            timeout=2,
        )

        self.assertTrue(
            all(
                isinstance(result, MusicCatalogUnavailableException)
                for result in results
            )
        )
        self.assertEqual(len(fetcher.calls), 1)
        self.assertEqual(client._inflight, {})


class MusicBrainzClientPublicMethodsTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_returns_expected_entity_collection_and_forwards_pagination(
        self,
    ):
        client = make_client()
        get_mock = AsyncMock(return_value={"artists": [{"id": "artist-mbid"}]})
        client._get = get_mock

        result = await client.search("Radiohead", "artist", limit=10, offset=20)

        self.assertEqual(result, [{"id": "artist-mbid"}])
        get_mock.assert_awaited_once_with(
            "artist",
            {"query": "Radiohead", "limit": 10, "offset": 20},
        )

    async def test_search_rejects_unsupported_entity_without_request(self):
        client = make_client()
        get_mock = AsyncMock()
        client._get = get_mock

        with self.assertRaisesRegex(ValueError, "Tipo não suportado"):
            await client.search("anything", "unsupported")

        get_mock.assert_not_awaited()

    async def test_search_returns_empty_for_missing_data_or_collection_key(self):
        client = make_client()
        get_mock = AsyncMock(return_value=None)
        client._get = get_mock
        self.assertEqual(await client.search("x", "artist"), [])

        get_mock = AsyncMock(return_value={"release-groups": []})
        client._get = get_mock
        self.assertEqual(await client.search("x", "artist"), [])

    async def test_detail_methods_build_expected_endpoints_and_include_params(self):
        client = make_client()
        get_mock = AsyncMock(return_value={"id": "detail"})
        client._get = get_mock

        await client.get_artist("artist-id", "recordings")
        await client.get_release_group("group-id")
        await client.get_album("album-id", "artists")
        await client.get_release("release-id", "media")
        await client.get_recording("recording-id", "artists")

        self.assertEqual(
            get_mock.await_args_list,
            [
                call("artist/artist-id", {"inc": "recordings"}),
                call("release-group/group-id", None),
                call("release-group/album-id", {"inc": "artists"}),
                call("release/release-id", {"inc": "media"}),
                call("recording/recording-id", {"inc": "artists"}),
            ],
        )

    async def test_browse_recordings_by_artist_forwards_filters_and_pagination(self):
        expected = [{"id": "recording-id"}]
        client = make_client()
        get_mock = AsyncMock(return_value={"recordings": expected})
        client._get = get_mock

        result = await client.browse_recordings_by_artist(
            "artist-id",
            limit=40,
            offset=80,
        )

        self.assertEqual(result, expected)
        get_mock.assert_awaited_once_with(
            "recording",
            {"artist": "artist-id", "limit": 40, "offset": 80},
        )

    async def test_browse_recordings_by_artist_returns_empty_when_data_is_missing(self):
        client = make_client()
        get_mock = AsyncMock(return_value=None)
        client._get = get_mock

        result = await client.browse_recordings_by_artist("artist-id")

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
