import logging
import math
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import perf_counter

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

    response = exception.response
    retry_after = _parse_retry_after(
        response.headers.get("Retry-After")
    )

    if retry_after is None:
        return fallback_delay

    # Retry-After is a minimum. Add a small positive jitter so multiple
    # clients receiving the same server delay do not retry in lockstep.
    base_delay = max(retry_after, fallback_delay)
    jitter_limit = min(1.0, max(0.1, base_delay * 0.1))
    jitter = random.uniform(0.0, jitter_limit)
    delay = base_delay + jitter

    endpoint = exception.request.url.path.rsplit("/", 1)[-1]
    rate_limit_zone = response.headers.get("X-RateLimit-Zone") or "not-provided"

    logger.info(
        "MusicBrainz retry scheduled endpoint=%s attempt=%d status=%d "
        "zone=%s retry_after_s=%.2f backoff_s=%.2f jitter_s=%.2f wait_s=%.2f",
        endpoint,
        retry_state.attempt_number,
        response.status_code,
        rate_limit_zone,
        retry_after,
        fallback_delay,
        jitter,
        delay,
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
        queue_started = perf_counter()
        await self._bucket.acquire()
        queue_wait_ms = (perf_counter() - queue_started) * 1_000

        query = {"fmt": "json", **(params or {})}
        url = f"{self.base_url}/{endpoint}"

        request_started = perf_counter()
        try:
            response = await self._client.get(url, params=query)
        except Exception:
            request_ms = (perf_counter() - request_started) * 1_000
            logger.warning(
                "MusicBrainz request failed endpoint=%s queue_wait_ms=%.1f request_ms=%.1f",
                endpoint,
                queue_wait_ms,
                request_ms,
                exc_info=True,
            )
            raise

        request_ms = (perf_counter() - request_started) * 1_000
        rate_limit_zone = response.headers.get("X-RateLimit-Zone") or "not-provided"
        logger.info(
            "MusicBrainz request endpoint=%s status=%d queue_wait_ms=%.1f "
            "request_ms=%.1f rate_limit_zone=%s",
            endpoint,
            response.status_code,
            queue_wait_ms,
            request_ms,
            rate_limit_zone,
        )

        if response.status_code == 404:
            return None

        if response.status_code in {429, 503}:
            logger.warning(
                "MusicBrainz %s in %s rate_limit_zone=%s retry_after=%s "
                "rate_limit_limit=%s rate_limit_remaining=%s rate_limit_reset=%s",
                response.status_code,
                endpoint,
                rate_limit_zone,
                response.headers.get("Retry-After") or "not-provided",
                response.headers.get("X-RateLimit-Limit") or "not-provided",
                response.headers.get("X-RateLimit-Remaining") or "not-provided",
                response.headers.get("X-RateLimit-Reset") or "not-provided",
            )
        elif response.status_code >= 500:
            logger.warning("MusicBrainz %s in %s", response.status_code, endpoint)

        response.raise_for_status()
        return response.json()
