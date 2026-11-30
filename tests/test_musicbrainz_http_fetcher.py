import unittest

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace

import httpx

from src.infrastructure.external.musicbrainz.http_fetcher import (
    _parse_retry_after,
    _retry_wait,
)


class RetryAfterTests(unittest.TestCase):

    def setUp(self):
        self.now = datetime(
            2026,
            11,
            30,
            18,
            0,
            0,
            tzinfo=timezone.utc,
        )

    def test_parses_seconds(self):
        result = _parse_retry_after("5", now=self.now)

        self.assertEqual(result, 5.0)

    def test_parses_http_date(self):
        retry_at = self.now + timedelta(seconds=10)

        header = format_datetime(retry_at, usegmt=True)

        result = _parse_retry_after(header, now=self.now)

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

    def test_retry_wait_respects_server_header(self):
        request = httpx.Request(
            "GET",
            "https://musicbrainz.org/ws/2/artist",
        )

        response = httpx.Response(
            503,
            headers={"Retry-After": "5"},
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

        delay = _retry_wait(retry_state)

        self.assertGreaterEqual(delay, 5.0)


if __name__ == "__main__":
    unittest.main()