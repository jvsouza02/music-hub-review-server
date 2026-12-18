from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, Mock

import jwt
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.presentation.api.v1.auth.constants import (
    ACCESS_TOKEN_KEY,
    REFRESH_TOKEN_KEY,
)
from src.presentation.api.v1.auth.deps import get_auth_service
from src.presentation.api.v1.auth.router import auth_router


@pytest.fixture
def auth_service() -> Mock:
    service = Mock()
    service.authenticate_user = AsyncMock(
        return_value=("access-token", "refresh-token", "token-id")
    )
    service.refresh_access_token = AsyncMock(
        return_value=(
            "new-access-token",
            "new-refresh-token",
            "new-token-id",
        )
    )
    service.logout = AsyncMock()
    return service


@pytest.fixture
def app(auth_service: Mock) -> FastAPI:
    application = FastAPI()
    application.include_router(auth_router, prefix="/api/v1")
    application.dependency_overrides[get_auth_service] = lambda: auth_service

    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        yield test_client


def assert_auth_cookies(response, access_value: str, refresh_value: str):
    headers = response.headers.get_list("set-cookie")

    access_cookie = next(
        header for header in headers if header.startswith(f"{ACCESS_TOKEN_KEY}=")
    )
    refresh_cookie = next(
        header for header in headers if header.startswith(f"{REFRESH_TOKEN_KEY}=")
    )

    assert access_value in access_cookie
    assert refresh_value in refresh_cookie

    for cookie in (access_cookie, refresh_cookie):
        lowered = cookie.lower()
        assert "httponly" in lowered
        assert "secure" in lowered
        assert "samesite=lax" in lowered


async def test_login_returns_access_token_and_sets_auth_cookies(
    client: AsyncClient,
    auth_service: Mock,
):
    response = await client.post(
        "/api/v1/auth/login",
        data={
            "username": "listener@example.com",
            "password": "correct-password",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "access_token": "access-token",
        "token_type": "bearer",
        "message": "User successfully logged!",
    }

    auth_service.authenticate_user.assert_awaited_once_with(
        "listener@example.com",
        "correct-password",
    )

    assert_auth_cookies(
        response,
        "Bearer access-token",
        "refresh-token",
    )


async def test_refresh_rejects_missing_refresh_cookie(
    client: AsyncClient,
    auth_service: Mock,
):
    response = await client.post("/api/v1/auth/refresh")

    assert response.status_code == 401
    assert response.json()["detail"] == "Refresh token not found"
    auth_service.refresh_access_token.assert_not_awaited()


async def test_refresh_rotates_tokens_and_sets_new_cookies(
    client: AsyncClient,
    auth_service: Mock,
):
    client.cookies.set(REFRESH_TOKEN_KEY, "old-refresh-token")
    response = await client.post("/api/v1/auth/refresh")

    assert response.status_code == 200
    assert response.json() == {
        "access_token": "new-access-token",
        "token_type": "bearer",
        "message": "Token was successfully refreshed",
    }

    auth_service.refresh_access_token.assert_awaited_once_with("old-refresh-token")

    assert_auth_cookies(
        response,
        "Bearer new-access-token",
        "new-refresh-token",
    )


async def test_logout_without_refresh_cookie_clears_auth_cookies(
    client: AsyncClient,
    auth_service: Mock,
):
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    assert response.json() == {"message": "User successfully logged out"}

    auth_service.logout.assert_awaited_once_with(None)

    headers = response.headers.get_list("set-cookie")

    assert len(headers) == 2

    for cookie in headers:
        lowered = cookie.lower()
        assert "max-age=0" in lowered
        assert "httponly" in lowered
        assert "secure" in lowered


async def test_logout_revokes_family_from_valid_refresh_token(
    client: AsyncClient,
    auth_service: Mock,
    monkeypatch,
):
    monkeypatch.setattr(
        "src.presentation.api.v1.auth.router.decode_token",
        lambda token: {
            "type": "refresh",
            "family": "family-123",
        },
    )

    client.cookies.set(REFRESH_TOKEN_KEY, "valid-refresh-token")
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    auth_service.logout.assert_awaited_once_with("family-123")


async def test_logout_ignores_family_from_access_token(
    client: AsyncClient,
    auth_service: Mock,
    monkeypatch,
):
    monkeypatch.setattr(
        "src.presentation.api.v1.auth.router.decode_token",
        lambda token: {
            "type": "access",
            "family": "family-123",
        },
    )

    client.cookies.set(REFRESH_TOKEN_KEY, "access-token")
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    auth_service.logout.assert_awaited_once_with(None)


async def test_logout_ignores_non_string_family_claim(
    client: AsyncClient,
    auth_service: Mock,
    monkeypatch,
):
    monkeypatch.setattr(
        "src.presentation.api.v1.auth.router.decode_token",
        lambda token: {
            "type": "refresh",
            "family": 123,
        },
    )

    client.cookies.set(REFRESH_TOKEN_KEY, "refresh-token-with-invalid-family")
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    auth_service.logout.assert_awaited_once_with(None)


async def test_logout_handles_invalid_refresh_token(
    client: AsyncClient,
    auth_service: Mock,
    monkeypatch,
):
    def raise_invalid_token(token: str):
        raise jwt.InvalidTokenError("invalid refresh token")

    monkeypatch.setattr(
        "src.presentation.api.v1.auth.router.decode_token",
        raise_invalid_token,
    )

    client.cookies.set(REFRESH_TOKEN_KEY, "invalid-token")
    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    auth_service.logout.assert_awaited_once_with(None)

    headers = response.headers.get_list("set-cookie")
    assert len(headers) == 2
