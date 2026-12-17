import unittest
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

import httpx

from src.infrastructure.external.musicbrainz.http_fetcher import (
    MusicBrainzFetcher,
    _parse_retry_after,
    _retry_wait,
)
from src.infrastructure.external.musicbrainz.token_bucket import TokenBucket


class RetryAfterTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(
            2026,
            11,
            30,
            18,
            0,
            0,
            tzinfo=UTC,
        )

    def test_parses_seconds(self):
        result = _parse_retry_after("5", now=self.now)

        self.assertEqual(result, 5.0)

    def test_parses_http_date(self):
        retry_at = self.now + timedelta(seconds=10)

        header = format_datetime(retry_at, usegmt=True)

        result = _parse_retry_after(header, now=self.now)

        self.assertIsNotNone(result)
        assert result is not None
        self.assertAlmostEqual(result, 10.0)

    def test_returns_zero_for_past_http_date(self):
        retry_at = self.now - timedelta(seconds=5)

        header = format_datetime(retry_at, usegmt=True)

        result = _parse_retry_after(header, now=self.now)

        self.assertEqual(result, 0.0)

    def test_returns_none_for_invalid_header(self):
        result = _parse_retry_after(
            "not-a-valid-date",
            now=self.now,
        )

        self.assertIsNone(result)

    def test_returns_none_for_negative_seconds(self):
        result = _parse_retry_after("-5", now=self.now)

        self.assertIsNone(result)

    def test_retry_wait_respects_server_header_and_adds_jitter(self):
        request = httpx.Request(
            "GET",
            "https://musicbrainz.org/ws/2/artist",
        )

        response = httpx.Response(
            503,
            headers={
                "Retry-After": "5",
                "X-RateLimit-Zone": "global",
            },
            request=request,
        )

        exception = httpx.HTTPStatusError(
            "Service unavailable",
            request=request,
            response=response,
        )

        retry_state = SimpleNamespace(
            outcome=SimpleNamespace(
                exception=lambda: exception,
            ),
            attempt_number=1,
        )

        with (
            patch(
                "src.infrastructure.external.musicbrainz.http_fetcher._fallback_retry_wait",
                return_value=2.0,
            ),
            patch(
                "src.infrastructure.external.musicbrainz.http_fetcher.random.uniform",
                return_value=0.25,
            ),
            self.assertLogs(
                "src.infrastructure.external.musicbrainz.http_fetcher",
                level="INFO",
            ) as captured,
        ):
            delay = _retry_wait(retry_state)

        self.assertEqual(delay, 5.25)
        self.assertIn("zone=global", "\n".join(captured.output))
        self.assertIn("retry_after_s=5.00", "\n".join(captured.output))

    def test_retry_wait_uses_exponential_jitter_without_server_header(self):
        request = httpx.Request(
            "GET",
            "https://musicbrainz.org/ws/2/artist",
        )
        response = httpx.Response(503, request=request)
        exception = httpx.HTTPStatusError(
            "Service unavailable",
            request=request,
            response=response,
        )
        retry_state = SimpleNamespace(
            outcome=SimpleNamespace(exception=lambda: exception),
            attempt_number=1,
        )

        with patch(
            "src.infrastructure.external.musicbrainz.http_fetcher._fallback_retry_wait",
            return_value=1.75,
        ):
            self.assertEqual(_retry_wait(retry_state), 1.75)


class ImmediateTokenBucket:
    async def acquire(self):
        return None


class MusicBrainzRateLimitLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_logs_rate_limit_zone_and_headers_from_503_response(self):
        attempts = 0

        async def handler(request):
            nonlocal attempts
            attempts += 1

            if attempts == 1:
                return httpx.Response(
                    503,
                    headers={
                        "Retry-After": "0",
                        "X-RateLimit-Zone": "search",
                        "X-RateLimit-Limit": "1",
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": "1797100000",
                    },
                    request=request,
                )

            return httpx.Response(
                200,
                json={"artists": []},
                request=request,
            )

        fetcher = MusicBrainzFetcher(
            base_url="https://musicbrainz.org/ws/2",
            headers={"User-Agent": "MusicHubReview-test/1.0 (test@example.invalid)"},
            token_bucket=cast(TokenBucket, ImmediateTokenBucket()),
        )
        await fetcher._client.aclose()
        fetcher._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            headers={"User-Agent": "MusicHubReview-test/1.0 (test@example.invalid)"},
        )

        try:
            with (
                patch(
                    "src.infrastructure.external.musicbrainz.http_fetcher._fallback_retry_wait",
                    return_value=0.0,
                ),
                patch(
                    "src.infrastructure.external.musicbrainz.http_fetcher.random.uniform",
                    return_value=0.0,
                ),
                self.assertLogs(
                    "src.infrastructure.external.musicbrainz.http_fetcher",
                    level="INFO",
                ) as captured,
            ):
                result = await fetcher.fetch("artist")

            output = "\n".join(captured.output)
            self.assertEqual(result, {"artists": []})
            self.assertEqual(attempts, 2)
            self.assertIn("rate_limit_zone=search", output)
            self.assertIn("rate_limit_remaining=0", output)
            self.assertIn("retry_after=0", output)
        finally:
            await fetcher.aclose()


if __name__ == "__main__":
    unittest.main()
