import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

import httpx

from src.infrastructure.external.musicbrainz.http_fetcher import (
    MusicBrainzFetcher,
    _parse_retry_after,
    _retry_wait,
    _should_retry,
)
from src.infrastructure.external.musicbrainz.token_bucket import TokenBucket


class ImmediateTokenBucket:
    async def acquire(self) -> None:
        return None


def make_status_error(status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://musicbrainz.org/ws/2/artist")
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(
        f"HTTP {status_code}",
        request=request,
        response=response,
    )


class MusicBrainzRetryPolicyEdgeCaseTests(unittest.TestCase):
    def test_should_retry_network_errors_and_only_selected_http_statuses(self):
        request = httpx.Request("GET", "https://musicbrainz.org/ws/2/artist")
        self.assertTrue(
            _should_retry(httpx.ConnectError("connection failed", request=request))
        )
        self.assertTrue(_should_retry(httpx.ReadTimeout("timed out", request=request)))

        for status_code in (429, 502, 503, 504):
            with self.subTest(status_code=status_code):
                self.assertTrue(_should_retry(make_status_error(status_code)))

        for status_code in (400, 404, 500, 501):
            with self.subTest(status_code=status_code):
                self.assertFalse(_should_retry(make_status_error(status_code)))

        self.assertFalse(_should_retry(RuntimeError("not retryable")))

    def test_retry_after_parses_naive_http_date_as_utc(self):
        now = datetime(
            2026,
            11,
            30,
            18,
            0,
            0,
            tzinfo=UTC,
        )

        result = _parse_retry_after("Mon, 30 Nov 2026 18:00:10", now=now)

        self.assertEqual(result, 10.0)

    def test_retry_wait_uses_fallback_when_outcome_is_missing_or_not_http(self):
        with patch(
            "src.infrastructure.external.musicbrainz.http_fetcher._fallback_retry_wait",
            return_value=0.75,
        ):
            no_outcome = SimpleNamespace(outcome=None)
            non_http_error = SimpleNamespace(
                outcome=SimpleNamespace(exception=lambda: RuntimeError("failure"))
            )

            self.assertEqual(_retry_wait(no_outcome), 0.75)
            self.assertEqual(_retry_wait(non_http_error), 0.75)


class MusicBrainzFetcherEdgeCaseTests(unittest.IsolatedAsyncioTestCase):
    async def create_fetcher(self, handler) -> MusicBrainzFetcher:
        fetcher = MusicBrainzFetcher(
            base_url="https://musicbrainz.org/ws/2",
            headers={"User-Agent": "MusicHubReview-tests/1.0 (test@example.invalid)"},
            token_bucket=cast(TokenBucket, ImmediateTokenBucket()),
        )
        await fetcher._client.aclose()
        fetcher._client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            headers={"User-Agent": "MusicHubReview-tests/1.0 (test@example.invalid)"},
        )
        return fetcher

    async def test_not_found_response_returns_none_without_retry(self):
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(404, request=request)

        fetcher = await self.create_fetcher(handler)
        try:
            result = await fetcher.fetch("artist/missing")
        finally:
            await fetcher.aclose()

        self.assertIsNone(result)
        self.assertEqual(attempts, 1)

    async def test_non_retryable_server_error_is_logged_and_raised_once(self):
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(500, request=request)

        fetcher = await self.create_fetcher(handler)
        try:
            with (
                self.assertLogs(
                    "src.infrastructure.external.musicbrainz.http_fetcher",
                    level="WARNING",
                ) as captured,
                self.assertRaises(httpx.HTTPStatusError),
            ):
                await fetcher.fetch("artist")
        finally:
            await fetcher.aclose()

        self.assertEqual(attempts, 1)
        self.assertIn("MusicBrainz 500", "\n".join(captured.output))

    async def test_network_request_failure_is_logged_and_retried_three_times(self):
        attempts = 0

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            raise httpx.ConnectError("connection failed", request=request)

        fetcher = await self.create_fetcher(handler)
        try:
            with (
                patch(
                    "src.infrastructure.external.musicbrainz.http_fetcher._fallback_retry_wait",
                    return_value=0.0,
                ),
                self.assertLogs(
                    "src.infrastructure.external.musicbrainz.http_fetcher",
                    level="WARNING",
                ) as captured,
                self.assertRaises(httpx.ConnectError),
            ):
                await fetcher.fetch("artist")
        finally:
            await fetcher.aclose()

        self.assertEqual(attempts, 3)
        self.assertIn("MusicBrainz request failed", "\n".join(captured.output))

    async def test_async_context_manager_closes_http_client(self):
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"artists": []}, request=request)

        fetcher = await self.create_fetcher(handler)
        with patch.object(fetcher._client, "aclose") as close_client:
            async with fetcher as entered:
                self.assertIs(entered, fetcher)
            close_client.assert_awaited_once()

        await fetcher.aclose()


if __name__ == "__main__":
    unittest.main()
