import logging

import httpx
import logging
import math

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from .token_bucket import TokenBucket


logger = logging.getLogger(__name__)

_fallback_retry_wait = wait_exponential_jitter(
    initial=1,
    max=10,
)


def _should_retry(exc: BaseException) -> bool:
    if isinstance(
        exc,
        (httpx.TimeoutException, httpx.NetworkError),
    ):
        return True

    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code

        return status_code == 429 or status_code in {
            502,
            503,
            504,
        }

    return False


def _parse_retry_after(
    value: str | None,
    now: datetime | None = None,
) -> float | None:
    if not value:
        return None

    value = value.strip()

    try:
        seconds = float(value)

        if math.isfinite(seconds) and seconds >= 0:
            return seconds

    except ValueError:
        pass

    try:
        retry_at = parsedate_to_datetime(value)

        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)

        current_time = now or datetime.now(timezone.utc)

        return max(
            0.0,
            (retry_at - current_time).total_seconds(),
        )

    except (TypeError, ValueError, OverflowError):
        return None


def _retry_wait(retry_state) -> float:
    fallback_delay = _fallback_retry_wait(retry_state)

    if retry_state.outcome is None:
        return fallback_delay

    exception = retry_state.outcome.exception()

    if not isinstance(exception, httpx.HTTPStatusError):
        return fallback_delay

    retry_after = _parse_retry_after(
        exception.response.headers.get("Retry-After")
    )

    if retry_after is None:
        return fallback_delay

    delay = max(retry_after, fallback_delay)

    logger.info(
        "MusicBrainz requested retry after %.2f seconds.",
        retry_after,
    )

    return delay


class MusicBrainzFetcher:
    def __init__(
        self,
        base_url: str,
        headers: dict,
        timeout: float = 15.0,
        token_bucket: TokenBucket | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(headers=headers, timeout=timeout)
        self._bucket = token_bucket or TokenBucket()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    @retry(
        retry=retry_if_exception(_should_retry),
        stop=stop_after_attempt(3),
        wait=_retry_wait,
        reraise=True,
    )
    async def fetch(self, endpoint: str, params: dict | None = None) -> dict | None:
        await self._bucket.acquire()

        query = {"fmt": "json", **(params or {})}
        url = f"{self.base_url}/{endpoint}"

        logger.info(f"MusicBrainz GET {url}")
        response = await self._client.get(url, params=query)

        if response.status_code == 404:
            return None

        if response.status_code >= 500:
            logger.warning(f"MusicBrainz {response.status_code} in {endpoint}")

        response.raise_for_status()
        return response.json()