from unittest.mock import AsyncMock, Mock, patch

import pytest
from redis.asyncio import Redis

from src.core.config import settings
from src.infrastructure.cache.redis_client import RedisClient


def make_redis_client(fake_redis: Mock) -> RedisClient:
    with patch.object(
        Redis,
        "from_url",
        return_value=fake_redis,
    ):
        return RedisClient("redis://localhost:6379/15")


def test_constructor_uses_default_connection_options():
    fake_redis = Mock()

    with patch.object(
        Redis,
        "from_url",
        return_value=fake_redis,
    ) as from_url:
        client = RedisClient()

    assert client._client is fake_redis

    from_url.assert_called_once_with(
        settings.REDIS_URL,
        decode_responses=True,
    )


def test_constructor_passes_custom_socket_timeouts():
    fake_redis = Mock()
    url = "redis://localhost:6379/15"

    with patch.object(
        Redis,
        "from_url",
        return_value=fake_redis,
    ) as from_url:
        client = RedisClient(
            url,
            socket_connect_timeout=1.5,
            socket_timeout=3.0,
        )

    assert client._client is fake_redis

    from_url.assert_called_once_with(
        url,
        decode_responses=True,
        socket_connect_timeout=1.5,
        socket_timeout=3.0,
    )


@pytest.mark.parametrize(
    ("socket_connect_timeout", "socket_timeout", "expected_options"),
    [
        (1.0, None, {"socket_connect_timeout": 1.0}),
        (None, 2.0, {"socket_timeout": 2.0}),
    ],
)
def test_constructor_supports_individual_socket_timeouts(
    socket_connect_timeout: float | None,
    socket_timeout: float | None,
    expected_options: dict[str, float],
):
    fake_redis = Mock()
    url = "redis://localhost:6379/15"

    with patch.object(
        Redis,
        "from_url",
        return_value=fake_redis,
    ) as from_url:
        RedisClient(
            url,
            socket_connect_timeout=socket_connect_timeout,
            socket_timeout=socket_timeout,
        )

    from_url.assert_called_once_with(
        url,
        decode_responses=True,
        **expected_options,
    )


async def test_get_decodes_bytes_as_utf8():
    fake_redis = Mock()
    fake_redis.get = AsyncMock(return_value=b"Meteora")

    client = make_redis_client(fake_redis)

    result = await client.get("album:1")

    assert result == "Meteora"
    fake_redis.get.assert_awaited_once_with("album:1")


@pytest.mark.parametrize(
    "value",
    ["Meteora", None],
)
async def test_get_preserves_string_and_none_responses(value):
    fake_redis = Mock()
    fake_redis.get = AsyncMock(return_value=value)

    client = make_redis_client(fake_redis)

    result = await client.get("album:1")

    assert result == value


async def test_set_uses_expiration_ttl():
    fake_redis = Mock()
    fake_redis.set = AsyncMock()

    client = make_redis_client(fake_redis)

    await client.set("album:1", "cached-value", ttl=120)

    fake_redis.set.assert_awaited_once_with(
        "album:1",
        "cached-value",
        ex=120,
    )


async def test_delete_removes_requested_key():
    fake_redis = Mock()
    fake_redis.delete = AsyncMock()

    client = make_redis_client(fake_redis)

    await client.delete("album:1")

    fake_redis.delete.assert_awaited_once_with("album:1")


async def test_eval_forwards_script_keys_and_arguments():
    fake_redis = Mock()
    fake_redis.eval = AsyncMock(return_value=1)

    client = make_redis_client(fake_redis)

    result = await client.eval(
        "return 1",
        2,
        "key:1",
        "key:2",
        "argument",
        120,
    )

    assert result == 1

    fake_redis.eval.assert_awaited_once_with(
        "return 1",
        2,
        "key:1",
        "key:2",
        "argument",
        120,
    )


async def test_close_closes_underlying_redis_connection():
    fake_redis = Mock()
    fake_redis.aclose = AsyncMock()

    client = make_redis_client(fake_redis)

    await client.close()

    fake_redis.aclose.assert_awaited_once_with()
