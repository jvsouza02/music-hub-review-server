from http.cookies import SimpleCookie

from fastapi import Response

from src.core.config import settings
from src.presentation.api.v1.auth.constants import (
    ACCESS_TOKEN_KEY,
    REFRESH_TOKEN_KEY,
)
from src.presentation.api.v1.auth.cookies import (
    clear_auth_cookie,
    refresh_access_cookie,
    set_access_cookie,
)


def get_set_cookie_headers(response: Response) -> list[str]:
    return [
        value.decode("latin-1")
        for key, value in response.raw_headers
        if key.lower() == b"set-cookie"
    ]


def test_access_cookie_uses_secure_defaults():
    response = Response()

    set_access_cookie(response, "access-token")

    headers = get_set_cookie_headers(response)

    assert len(headers) == 1

    cookie = headers[0]
    lowered = cookie.lower()

    parsed = SimpleCookie()
    parsed.load(cookie)

    assert parsed[ACCESS_TOKEN_KEY].value == "Bearer access-token"
    assert "httponly" in lowered
    assert "secure" in lowered
    assert "samesite=lax" in lowered
    assert f"max-age={settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60}" in lowered


def test_access_cookie_accepts_custom_max_age():
    response = Response()

    set_access_cookie(
        response,
        "access-token",
        max_age=120,
    )

    cookie = get_set_cookie_headers(response)[0]

    assert "max-age=120" in cookie.lower()


def test_refresh_cookie_uses_configured_expiration():
    response = Response()

    refresh_access_cookie(response, "refresh-token")

    cookie = get_set_cookie_headers(response)[0]
    lowered = cookie.lower()

    assert cookie.startswith(f"{REFRESH_TOKEN_KEY}=refresh-token")
    assert "httponly" in lowered
    assert "secure" in lowered
    assert "samesite=lax" in lowered
    assert f"max-age={settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60}" in lowered


def test_refresh_cookie_accepts_custom_max_age():
    response = Response()

    refresh_access_cookie(
        response,
        "refresh-token",
        max_age=300,
    )

    cookie = get_set_cookie_headers(response)[0]

    assert "max-age=300" in cookie.lower()


def test_clear_auth_cookie_deletes_both_cookies():
    response = Response()

    clear_auth_cookie(response)

    headers = get_set_cookie_headers(response)

    assert len(headers) == 2

    by_name = {
        ACCESS_TOKEN_KEY: next(
            header for header in headers if header.startswith(f"{ACCESS_TOKEN_KEY}=")
        ),
        REFRESH_TOKEN_KEY: next(
            header for header in headers if header.startswith(f"{REFRESH_TOKEN_KEY}=")
        ),
    }

    for cookie in by_name.values():
        lowered = cookie.lower()
        assert "max-age=0" in lowered
        assert "path=/" in lowered
        assert "httponly" in lowered
        assert "secure" in lowered
        assert "samesite=lax" in lowered
