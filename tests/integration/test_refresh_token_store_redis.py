import asyncio
import os
from collections.abc import AsyncIterator
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from src.application.auth.refresh_token_store import RefreshTokenStore
from src.core.config import settings
from src.infrastructure.cache.redis_client import RedisClient

RedisResources = tuple[RefreshTokenStore, Redis, set[str]]


@pytest.fixture
async def redis_resources() -> AsyncIterator[RedisResources]:
    url = os.environ.get("REDIS_TEST_URL")

    if not url:
        pytest.skip("REDIS_TEST_URL is not configured.")

    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        pytest.fail(f"Invalid REDIS_TEST_URL: {exc}")

    if (
        parsed.scheme != "redis"
        or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
        or parsed.path != "/15"
        or port not in {None, 6379}
    ):
        pytest.fail(
            "Integration tests require a local Redis instance "
            "using database 15 on port 6379."
        )

    store_client = RedisClient(
        url=url,
        socket_connect_timeout=2,
        socket_timeout=5,
    )

    inspector = Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=5,
    )

    touched_keys: set[str] = set()

    try:
        await inspector.ping()

        yield (
            RefreshTokenStore(store_client),
            inspector,
            touched_keys,
        )
    finally:
        try:
            if touched_keys:
                await inspector.delete(*sorted(touched_keys))
        finally:
            try:
                await store_client.close()
            finally:
                await inspector.aclose()


def remember_family(
    touched_keys: set[str],
    family_id: str,
    *jtis: str,
) -> None:
    touched_keys.add(f"refresh_family:{family_id}")

    for jti in jtis:
        touched_keys.add(f"refresh:{jti}")
        touched_keys.add(f"refresh_used:{jti}")


def configured_ttl() -> int:
    return settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60


async def create_family(
    store: RefreshTokenStore,
    touched_keys: set[str],
) -> tuple[str, str]:
    jti, family_id = await store.create("integration-test-user")

    remember_family(touched_keys, family_id, jti)

    return jti, family_id


async def test_create_persists_token_and_family_in_redis(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    jti, family_id = await create_family(store, touched_keys)

    assert await redis.get(f"refresh:{jti}") == family_id
    assert await redis.get(f"refresh_family:{family_id}") == jti

    token_ttl = await redis.ttl(f"refresh:{jti}")
    family_ttl = await redis.ttl(f"refresh_family:{family_id}")

    assert 0 < token_ttl <= configured_ttl()
    assert 0 < family_ttl <= configured_ttl()


async def test_rotation_moves_token_to_used_history_and_creates_new_token(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    old_jti, family_id = await create_family(store, touched_keys)

    used_ttl = 120

    result = await store.validate_and_rotate(
        old_jti,
        family_id,
        used_ttl,
    )

    assert result is not None

    new_jti, returned_family = result

    remember_family(touched_keys, family_id, new_jti)

    assert returned_family == family_id

    assert await redis.get(f"refresh:{old_jti}") is None
    assert await redis.get(f"refresh_used:{old_jti}") == family_id
    assert await redis.get(f"refresh:{new_jti}") == family_id
    assert await redis.get(f"refresh_family:{family_id}") == new_jti

    used_token_ttl = await redis.ttl(f"refresh_used:{old_jti}")

    assert 0 < used_token_ttl <= used_ttl


async def test_wrong_family_does_not_modify_active_token(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    jti, family_id = await create_family(store, touched_keys)
    wrong_family = str(uuid4())

    result = await store.validate_and_rotate(
        jti,
        wrong_family,
        120,
    )

    assert result is None

    assert await redis.get(f"refresh:{jti}") == family_id
    assert await redis.get(f"refresh_family:{family_id}") == jti
    assert await redis.get(f"refresh_used:{jti}") is None


async def test_reusing_consumed_token_revokes_entire_family(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    old_jti, family_id = await create_family(store, touched_keys)

    rotation = await store.validate_and_rotate(
        old_jti,
        family_id,
        120,
    )

    assert rotation is not None

    new_jti, _ = rotation
    remember_family(touched_keys, family_id, new_jti)

    replay_result = await store.validate_and_rotate(
        old_jti,
        family_id,
        120,
    )

    assert replay_result is None

    assert await redis.get(f"refresh_used:{old_jti}") == family_id
    assert await redis.get(f"refresh_family:{family_id}") is None
    assert await redis.get(f"refresh:{new_jti}") is None


async def test_concurrent_rotation_allows_one_winner_but_detects_reuse(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    old_jti, family_id = await create_family(store, touched_keys)

    first, second = await asyncio.gather(
        store.validate_and_rotate(old_jti, family_id, 120),
        store.validate_and_rotate(old_jti, family_id, 120),
    )

    results = [first, second]
    successful = [result for result in results if result is not None]
    rejected = [result for result in results if result is None]

    assert len(successful) == 1
    assert len(rejected) == 1

    new_jti, returned_family = successful[0]

    remember_family(touched_keys, family_id, new_jti)

    assert returned_family == family_id

    # The second use triggers the reuse-detection policy.
    assert await redis.get(f"refresh_used:{old_jti}") == family_id
    assert await redis.get(f"refresh_family:{family_id}") is None
    assert await redis.get(f"refresh:{new_jti}") is None


async def test_revoking_active_jti_removes_token_and_family_reference(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    jti, family_id = await create_family(store, touched_keys)

    await store.revoke(jti)

    assert await redis.get(f"refresh:{jti}") is None
    assert await redis.get(f"refresh_family:{family_id}") is None


async def test_revoking_consumed_jti_revokes_current_active_token(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    old_jti, family_id = await create_family(store, touched_keys)

    rotation = await store.validate_and_rotate(
        old_jti,
        family_id,
        120,
    )

    assert rotation is not None

    new_jti, _ = rotation
    remember_family(touched_keys, family_id, new_jti)

    await store.revoke(old_jti)

    assert await redis.get(f"refresh_used:{old_jti}") == family_id
    assert await redis.get(f"refresh:{new_jti}") is None
    assert await redis.get(f"refresh_family:{family_id}") is None


async def test_revoke_family_removes_active_token(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    jti, family_id = await create_family(store, touched_keys)

    await store.revoke_family(family_id)

    assert await redis.get(f"refresh:{jti}") is None
    assert await redis.get(f"refresh_family:{family_id}") is None


async def test_revoke_unknown_identifiers_is_safe(
    redis_resources: RedisResources,
):
    store, redis, _touched_keys = redis_resources

    unknown_jti = str(uuid4())
    unknown_family = str(uuid4())

    await store.revoke(unknown_jti)
    await store.revoke_family(unknown_family)

    assert await redis.get(f"refresh:{unknown_jti}") is None
    assert await redis.get(f"refresh_used:{unknown_jti}") is None
    assert await redis.get(f"refresh_family:{unknown_family}") is None


async def test_wrong_family_cannot_revoke_a_family_using_consumed_jti(
    redis_resources: RedisResources,
):
    store, redis, touched_keys = redis_resources

    old_jti, family_id = await create_family(store, touched_keys)

    rotation = await store.validate_and_rotate(
        old_jti,
        family_id,
        120,
    )

    assert rotation is not None

    new_jti, _ = rotation
    remember_family(touched_keys, family_id, new_jti)

    wrong_family = str(uuid4())

    result = await store.validate_and_rotate(
        old_jti,
        wrong_family,
        120,
    )

    assert result is None

    # A mismatched family must not revoke the legitimate family.
    assert await redis.get(f"refresh_used:{old_jti}") == family_id
    assert await redis.get(f"refresh:{new_jti}") == family_id
    assert await redis.get(f"refresh_family:{family_id}") == new_jti
