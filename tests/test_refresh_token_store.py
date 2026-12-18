from typing import cast
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest

from src.application.auth.refresh_token_store import (
    _CREATE_SCRIPT,
    _REVOKE_BY_JTI_SCRIPT,
    _REVOKE_FAMILY_SCRIPT,
    _ROTATE_SCRIPT,
    RefreshTokenStore,
)
from src.core.config import settings
from src.infrastructure.cache.redis_client import RedisClient


class FakeRedis:
    def __init__(self, result: int = 1):
        self.eval = AsyncMock(return_value=result)


def make_store(redis: FakeRedis) -> RefreshTokenStore:
    return RefreshTokenStore(cast(RedisClient, redis))


async def test_create_executes_atomic_creation_script():
    redis = FakeRedis(result=1)
    store = make_store(redis)

    jti, family_id = await store.create("user-123")

    redis.eval.assert_awaited_once()
    call = redis.eval.await_args
    assert call is not None

    args = call.args

    assert args[0] == _CREATE_SCRIPT
    assert args[1] == 2
    assert args[2] == f"refresh:{jti}"
    assert args[3] == f"refresh_family:{family_id}"
    assert args[4] == family_id
    assert args[5] == jti
    assert args[6] == settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60


async def test_create_retries_three_times_before_failing():
    redis = FakeRedis(result=0)
    store = make_store(redis)

    with pytest.raises(
        RuntimeError,
        match="Could not create a unique refresh token family",
    ):
        await store.create("user-123")

    assert redis.eval.await_count == 3


async def test_validate_and_rotate_returns_new_token_on_success():
    redis = FakeRedis(result=1)
    store = make_store(redis)

    new_uuid = UUID("11111111-1111-4111-8111-111111111111")

    with patch(
        "src.application.auth.refresh_token_store.uuid4",
        return_value=new_uuid,
    ):
        result = await store.validate_and_rotate(
            "old-jti",
            "family-1",
            120,
        )

    assert result == (str(new_uuid), "family-1")

    redis.eval.assert_awaited_once()
    call = redis.eval.await_args
    assert call is not None

    assert call.args == (
        _ROTATE_SCRIPT,
        3,
        "refresh:old-jti",
        "refresh_family:family-1",
        "refresh_used:old-jti",
        "family-1",
        "old-jti",
        str(new_uuid),
        120,
        settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
    )


@pytest.mark.parametrize("status", [0, -1, 2])
async def test_validate_and_rotate_returns_none_for_non_success_status(
    status: int,
):
    redis = FakeRedis(result=status)
    store = make_store(redis)

    result = await store.validate_and_rotate(
        "old-jti",
        "family-1",
        120,
    )

    assert result is None
    redis.eval.assert_awaited_once()


async def test_validate_and_rotate_never_uses_zero_used_ttl():
    redis = FakeRedis(result=1)
    store = make_store(redis)

    await store.validate_and_rotate(
        "old-jti",
        "family-1",
        0,
    )

    call = redis.eval.await_args
    assert call is not None
    assert call.args[8] == 1


async def test_revoke_executes_revocation_by_jti_script():
    redis = FakeRedis()
    store = make_store(redis)

    await store.revoke("old-jti")

    redis.eval.assert_awaited_once_with(
        _REVOKE_BY_JTI_SCRIPT,
        2,
        "refresh:old-jti",
        "refresh_used:old-jti",
    )


async def test_revoke_family_executes_family_revocation_script():
    redis = FakeRedis()
    store = make_store(redis)

    await store.revoke_family("family-1")

    redis.eval.assert_awaited_once_with(
        _REVOKE_FAMILY_SCRIPT,
        1,
        "refresh_family:family-1",
    )
