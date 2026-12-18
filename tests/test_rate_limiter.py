from types import SimpleNamespace
from typing import Any
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, status
from starlette.requests import Request

from src.presentation.api.v1.rate_limiter import RateLimiter


def make_request(
    path: str = "/api/v1/users/",
    client: tuple[str, int] | None = ("192.0.2.10", 54321),
) -> Request:
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": [],
        "client": client,
        "server": ("testserver", 80),
    }
    return Request(scope)


class RateLimiterTests(IsolatedAsyncioTestCase):
    async def test_allows_request_and_uses_ip_and_path_in_redis_key(self):
        eval_mock = AsyncMock(return_value=1)
        redis = SimpleNamespace(eval=eval_mock)
        limiter = RateLimiter(max_requests=5, window_seconds=60)

        with patch(
            "src.presentation.api.v1.rate_limiter.RedisClient",
            return_value=SimpleNamespace(_client=redis),
        ) as redis_client_factory:
            await limiter(make_request())

        redis_client_factory.assert_called_once_with()
        eval_mock.assert_awaited_once_with(
            limiter.lua_script,
            1,
            "rate_limit:192.0.2.10:/api/v1/users/",
            60,
            5,
        )

    async def test_uses_loopback_fallback_when_request_has_no_client(self):
        eval_mock = AsyncMock(return_value=1)
        redis = SimpleNamespace(eval=eval_mock)
        limiter = RateLimiter(max_requests=3, window_seconds=30)

        with patch(
            "src.presentation.api.v1.rate_limiter.RedisClient",
            return_value=SimpleNamespace(_client=redis),
        ):
            await limiter(make_request(path="/health", client=None))

        eval_mock.assert_awaited_once_with(
            limiter.lua_script,
            1,
            "rate_limit:127.0.0.1:/health",
            30,
            3,
        )

    async def test_rejects_request_over_limit_with_http_429(self):
        eval_mock = AsyncMock(return_value=0)
        redis = SimpleNamespace(eval=eval_mock)
        limiter = RateLimiter(max_requests=2, window_seconds=45)

        with patch(
            "src.presentation.api.v1.rate_limiter.RedisClient",
            return_value=SimpleNamespace(_client=redis),
        ):
            with self.assertRaises(HTTPException) as context:
                await limiter(make_request(path="/api/v1/reviews/"))

        self.assertEqual(
            context.exception.status_code,
            status.HTTP_429_TOO_MANY_REQUESTS,
        )
        self.assertEqual(
            context.exception.detail,
            "Rate limit excedido. Máximo de 2 requisições a cada 45 segundos.",
        )
        eval_mock.assert_awaited_once()


if __name__ == "__main__":
    import unittest

    unittest.main()
