from typing import cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException, Request

from src.application.auth.refresh_token_store import RefreshTokenStore
from src.domain.user.entity import User, UserRole
from src.domain.user.repository import IUserRepository
from src.presentation.api.v1.auth.deps import (
    _extract_token,
    get_auth_service,
    get_authorized_user,
    get_current_user,
    get_moderator_admin_user,
    get_refresh_token_store,
)


def make_user(role: UserRole = UserRole.USER) -> User:
    return User(
        id=uuid4(),
        username="MusicFan",
        email="musicfan@example.com",
        password="hashed-password",
        role=role,
    )


def make_request(cookie: str | None = None) -> Request:
    headers = []

    if cookie is not None:
        headers.append((b"cookie", cookie.encode("latin-1")))

    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "query_string": b"",
            "headers": headers,
        }
    )


class FakeUserRepository:
    def __init__(self, user: User | None):
        self.get_by_id = AsyncMock(return_value=user)


def make_repository(user: User | None) -> FakeUserRepository:
    return FakeUserRepository(user)


def test_extract_token_prefers_authorization_header():
    request = make_request('access_token="Bearer cookie-token"')

    result = _extract_token(request, "header-token")

    assert result == "header-token"


def test_extract_token_reads_bearer_cookie():
    request = make_request('access_token="Bearer cookie-token"')

    result = _extract_token(request, None)

    assert result == "cookie-token"


def test_extract_token_reads_cookie_without_bearer_prefix():
    request = make_request("access_token=cookie-token")

    result = _extract_token(request, None)

    assert result == "cookie-token"


def test_extract_token_returns_none_without_credentials():
    request = make_request()

    assert _extract_token(request, None) is None


async def test_get_current_user_returns_user_from_valid_access_token():
    user = make_user()
    repository = make_repository(user)

    with patch(
        "src.presentation.api.v1.auth.deps.decode_token",
        return_value={
            "type": "access",
            "sub": str(user.id),
        },
    ) as decode:
        result = await get_current_user(
            make_request(),
            "valid-token",
            cast(IUserRepository, repository),
        )

    assert result == user
    decode.assert_called_once_with("valid-token")
    repository.get_by_id.assert_awaited_once_with(user.id)


async def test_get_current_user_accepts_access_token_from_cookie():
    user = make_user()
    repository = make_repository(user)

    with patch(
        "src.presentation.api.v1.auth.deps.decode_token",
        return_value={
            "type": "access",
            "sub": str(user.id),
        },
    ) as decode:
        result = await get_current_user(
            make_request('access_token="Bearer cookie-token"'),
            None,
            cast(IUserRepository, repository),
        )

    assert result == user
    decode.assert_called_once_with("cookie-token")


async def test_get_current_user_rejects_missing_token():
    repository = make_repository(make_user())

    with pytest.raises(HTTPException) as error:
        await get_current_user(
            make_request(),
            None,
            cast(IUserRepository, repository),
        )

    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}
    repository.get_by_id.assert_not_awaited()


async def test_get_current_user_rejects_invalid_jwt():
    repository = make_repository(make_user())

    with (
        patch(
            "src.presentation.api.v1.auth.deps.decode_token",
            side_effect=jwt.InvalidTokenError("invalid token"),
        ),
        pytest.raises(HTTPException) as error,
    ):
        await get_current_user(
            make_request(),
            "invalid-token",
            cast(IUserRepository, repository),
        )

    assert error.value.status_code == 401
    repository.get_by_id.assert_not_awaited()


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "refresh", "sub": str(uuid4())},
        {"type": "access", "sub": "not-a-uuid"},
        {"type": "access"},
        {"type": "access", "sub": None},
        {"type": "access", "sub": 123},
        {"type": "access", "sub": ""},
    ],
)
async def test_get_current_user_rejects_invalid_token_claims(
    payload: dict[str, object],
):
    repository = make_repository(make_user())

    with (
        patch(
            "src.presentation.api.v1.auth.deps.decode_token",
            return_value=payload,
        ),
        pytest.raises(HTTPException) as error,
    ):
        await get_current_user(
            make_request(),
            "token-with-invalid-claims",
            cast(IUserRepository, repository),
        )

    assert error.value.status_code == 401
    repository.get_by_id.assert_not_awaited()


async def test_get_current_user_rejects_deleted_user():
    repository = make_repository(None)
    user_id = uuid4()

    with (
        patch(
            "src.presentation.api.v1.auth.deps.decode_token",
            return_value={
                "type": "access",
                "sub": str(user_id),
            },
        ),
        pytest.raises(HTTPException) as error,
    ):
        await get_current_user(
            make_request(),
            "valid-token",
            cast(IUserRepository, repository),
        )

    assert error.value.status_code == 401
    repository.get_by_id.assert_awaited_once_with(user_id)


@pytest.mark.parametrize(
    "role",
    [UserRole.ADMIN, UserRole.MODERATOR],
)
async def test_moderator_admin_dependency_accepts_privileged_roles(
    role: UserRole,
):
    user = make_user(role)

    result = await get_moderator_admin_user(user)

    assert result == user


async def test_moderator_admin_dependency_rejects_regular_user():
    user = make_user(UserRole.USER)

    with pytest.raises(HTTPException) as error:
        await get_moderator_admin_user(user)

    assert error.value.status_code == 403


async def test_authorized_user_accepts_matching_user_id():
    user = make_user()

    result = await get_authorized_user(user.id, user)

    assert result == user


async def test_authorized_user_rejects_different_user_id():
    user = make_user()

    with pytest.raises(HTTPException) as error:
        await get_authorized_user(uuid4(), user)

    assert error.value.status_code == 403


def test_get_refresh_token_store_builds_dependencies():
    with (
        patch("src.presentation.api.v1.auth.deps.RedisClient") as redis_class,
        patch("src.presentation.api.v1.auth.deps.RefreshTokenStore") as store_class,
    ):
        result = get_refresh_token_store()

    redis_class.assert_called_once_with()
    store_class.assert_called_once_with(redis_class.return_value)
    assert result is store_class.return_value


def test_get_auth_service_builds_service():
    repository = MockRepository()
    refresh_store = object()

    with patch("src.presentation.api.v1.auth.deps.AuthService") as service_class:
        result = get_auth_service(
            cast(IUserRepository, repository),
            cast(RefreshTokenStore, refresh_store),
        )

    service_class.assert_called_once_with(repository, refresh_store)
    assert result is service_class.return_value


class MockRepository:
    pass
