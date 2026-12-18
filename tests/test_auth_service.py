from typing import cast
from unittest.mock import AsyncMock, patch

import jwt
import pytest

from src.application.auth.refresh_token_store import RefreshTokenStore
from src.application.auth.services import AuthService
from src.domain.user.entity import User
from src.domain.user.exceptions import InvalidCredentialsException
from src.domain.user.repository import IUserRepository


def make_user() -> User:
    return User(
        username="Test Listener",
        email="listener@example.com",
        password="hashed-password",
    )


def valid_payload(user: User) -> dict[str, object]:
    return {
        "type": "refresh",
        "jti": "old-jti",
        "family": "family-1",
        "sub": str(user.id),
        "exp": 1100.5,
    }


class FakeUserRepository:
    def __init__(self, user: User | None):
        self.get_by_email = AsyncMock(return_value=user)
        self.get_by_id = AsyncMock(return_value=user)


class FakeRefreshTokenStore:
    def __init__(self):
        self.create = AsyncMock(return_value=("new-jti", "family-1"))
        self.validate_and_rotate = AsyncMock(return_value=("rotated-jti", "family-1"))
        self.revoke_family = AsyncMock()


def make_service(
    user: User | None,
) -> tuple[AuthService, FakeUserRepository, FakeRefreshTokenStore]:
    repository = FakeUserRepository(user)
    refresh_store = FakeRefreshTokenStore()

    service = AuthService(
        cast(IUserRepository, repository),
        cast(RefreshTokenStore, refresh_store),
    )

    return service, repository, refresh_store


async def test_authenticate_user_returns_access_and_refresh_tokens():
    user = make_user()
    service, repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.verify_password",
            return_value=True,
        ) as verify_password,
        patch(
            "src.application.auth.services.create_access_token",
            return_value="access-token",
        ) as create_access,
        patch(
            "src.application.auth.services.refresh_access_token",
            return_value="refresh-token",
        ) as create_refresh,
    ):
        result = await service.authenticate_user(
            "listener@example.com",
            "correct-password",
        )

    assert result == ("access-token", "refresh-token", "new-jti")
    repository.get_by_email.assert_awaited_once_with("listener@example.com")
    verify_password.assert_called_once_with(
        "correct-password",
        "hashed-password",
    )
    refresh_store.create.assert_awaited_once_with(str(user.id))
    create_access.assert_called_once_with({"sub": str(user.id)})
    create_refresh.assert_called_once_with(
        {
            "sub": str(user.id),
            "jti": "new-jti",
            "family": "family-1",
        }
    )


async def test_authenticate_user_rejects_unknown_email():
    service, repository, refresh_store = make_service(None)

    with (
        patch("src.application.auth.services.verify_password") as verify_password,
        pytest.raises(InvalidCredentialsException),
    ):
        await service.authenticate_user(
            "unknown@example.com",
            "password",
        )

    repository.get_by_email.assert_awaited_once()
    verify_password.assert_not_called()
    refresh_store.create.assert_not_awaited()


async def test_authenticate_user_rejects_incorrect_password():
    user = make_user()
    service, _repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.verify_password",
            return_value=False,
        ) as verify_password,
        pytest.raises(InvalidCredentialsException),
    ):
        await service.authenticate_user(
            user.email,
            "incorrect-password",
        )

    verify_password.assert_called_once_with(
        "incorrect-password",
        "hashed-password",
    )
    refresh_store.create.assert_not_awaited()


async def test_refresh_access_token_rotates_and_issues_new_tokens():
    user = make_user()
    service, repository, refresh_store = make_service(user)

    payload = valid_payload(user)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        patch(
            "src.application.auth.services.time.time",
            return_value=1000.0,
        ),
        patch(
            "src.application.auth.services.create_access_token",
            return_value="new-access-token",
        ) as create_access,
        patch(
            "src.application.auth.services.refresh_access_token",
            return_value="new-refresh-token",
        ) as create_refresh,
    ):
        result = await service.refresh_access_token("old-refresh-token")

    assert result == (
        "new-access-token",
        "new-refresh-token",
        "rotated-jti",
    )

    repository.get_by_id.assert_awaited_once_with(user.id)
    refresh_store.validate_and_rotate.assert_awaited_once_with(
        "old-jti",
        "family-1",
        101,
    )
    create_access.assert_called_once_with({"sub": str(user.id)})
    create_refresh.assert_called_once_with(
        {
            "sub": str(user.id),
            "jti": "rotated-jti",
            "family": "family-1",
        }
    )


@pytest.mark.parametrize(
    "error",
    [
        jwt.InvalidTokenError("invalid signature"),
        jwt.ExpiredSignatureError("expired token"),
    ],
)
async def test_refresh_access_token_rejects_invalid_jwt(error: jwt.PyJWTError):
    service, repository, refresh_store = make_service(make_user())

    with (
        patch(
            "src.application.auth.services.decode_token",
            side_effect=error,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("invalid-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


async def test_refresh_access_token_rejects_access_token_type():
    service, repository, refresh_store = make_service(make_user())

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value={"type": "access"},
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("access-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("jti", None),
        ("jti", ""),
        ("jti", 123),
        ("family", None),
        ("family", ""),
        ("family", False),
        ("sub", None),
        ("sub", ""),
        ("sub", 123),
    ],
)
async def test_refresh_access_token_rejects_invalid_identifier_claims(
    field: str,
    value: object,
):
    user = make_user()
    payload = valid_payload(user)
    payload[field] = value

    service, repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


@pytest.mark.parametrize(
    "expiration",
    [True, "1100", None],
)
async def test_refresh_access_token_rejects_invalid_expiration(
    expiration: object,
):
    user = make_user()
    payload = valid_payload(user)
    payload["exp"] = expiration

    service, repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


async def test_refresh_access_token_rejects_missing_expiration():
    user = make_user()
    payload = valid_payload(user)
    payload.pop("exp")

    service, repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


async def test_refresh_access_token_rejects_invalid_user_uuid():
    user = make_user()
    payload = valid_payload(user)
    payload["sub"] = "not-a-uuid"

    service, repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


async def test_refresh_access_token_rejects_expired_remaining_ttl():
    user = make_user()
    payload = valid_payload(user)
    payload["exp"] = 999.5

    service, repository, refresh_store = make_service(user)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        patch(
            "src.application.auth.services.time.time",
            return_value=1000.0,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_not_awaited()
    refresh_store.validate_and_rotate.assert_not_awaited()


async def test_refresh_access_token_rejects_deleted_user():
    user = make_user()
    payload = valid_payload(user)

    service, repository, refresh_store = make_service(None)

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        patch(
            "src.application.auth.services.time.time",
            return_value=1000.0,
        ),
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_awaited_once_with(user.id)
    refresh_store.validate_and_rotate.assert_not_awaited()


async def test_refresh_access_token_rejects_reused_or_invalid_token():
    user = make_user()
    payload = valid_payload(user)

    service, repository, refresh_store = make_service(user)
    refresh_store.validate_and_rotate.return_value = None

    with (
        patch(
            "src.application.auth.services.decode_token",
            return_value=payload,
        ),
        patch(
            "src.application.auth.services.time.time",
            return_value=1000.0,
        ),
        patch("src.application.auth.services.create_access_token") as create_access,
        pytest.raises(InvalidCredentialsException),
    ):
        await service.refresh_access_token("refresh-token")

    repository.get_by_id.assert_awaited_once_with(user.id)
    refresh_store.validate_and_rotate.assert_awaited_once_with(
        "old-jti",
        "family-1",
        101,
    )
    create_access.assert_not_called()


async def test_logout_does_not_revoke_when_family_is_missing():
    service, _, refresh_store = make_service(make_user())

    await service.logout(None)
    await service.logout("")

    refresh_store.revoke_family.assert_not_awaited()


async def test_logout_revokes_the_given_family():
    service, _, refresh_store = make_service(make_user())

    await service.logout("family-1")

    refresh_store.revoke_family.assert_awaited_once_with("family-1")
