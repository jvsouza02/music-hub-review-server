import asyncio
import json
import logging

import httpx

from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.music.exceptions import MusicCatalogUnavailableException
from src.infrastructure.cache.redis_client import RedisClient

from .circuit_breaker import CircuitBreaker, CircuitOpenError
from .http_fetcher import MusicBrainzFetcher
from .token_bucket import TokenBucket


logger = logging.getLogger(__name__)


def _consume_future_exception(future: asyncio.Future) -> None:
    if not future.cancelled():
        future.exception()


class MusicBrainzClient(IMusicBrainzClient):
    def __init__(
        self,
        app_name: str,
        app_version: str,
        contact_email: str,
        base_url: str = "https://musicbrainz.org/ws/2",
        timeout: float = 15.0,
    ):
        self.base_url = base_url.rstrip("/")

        user_agent_name = "".join(
            word.capitalize()
            for word in app_name.split()
        )

        self.headers = {
            "User-Agent": (
                f"{user_agent_name}/{app_version} "
                f"({contact_email.strip()})"
            ),
            "Accept": "application/json",
        }

        self._bucket = TokenBucket()
        self._breaker = CircuitBreaker(
            failure_threshold=5,
            recovery_timeout=60.0,
        )
        self._fetcher = MusicBrainzFetcher(
            base_url=base_url,
            headers=self.headers,
            timeout=timeout,
            token_bucket=self._bucket,
        )

        self._inflight: dict[str, asyncio.Future] = {}
        self._inflight_lock = asyncio.Lock()

        self._redis = RedisClient()._client

    async def aclose(self) -> None:
        try:
            await self._fetcher.aclose()
        finally:
            await self._redis.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    @staticmethod
    def _translate_external_error(exc: Exception) -> Exception:
        if isinstance(
            exc,
            (
                CircuitOpenError,
                httpx.TimeoutException,
                httpx.NetworkError,
            ),
        ):
            return MusicCatalogUnavailableException()

        if isinstance(exc, httpx.HTTPStatusError):
            status_code = exc.response.status_code

            if status_code == 429 or 500 <= status_code <= 599:
                return MusicCatalogUnavailableException()

        return exc

    def _cache_key(
        self,
        endpoint: str,
        params: dict | None,
    ) -> str:
        params_str = str(sorted(params.items())) if params else ""
        return f"{endpoint}:{params_str}"

    async def _get(
        self,
        endpoint: str,
        params: dict | None,
        ttl_seconds: int = 86400,
    ):
        cache_key = f"mbz:{self._cache_key(endpoint, params)}"

        cached_data = await self._redis.get(cache_key)

        if cached_data:
            logger.debug("Cache HIT para %s", cache_key)
            return json.loads(cached_data)

        logger.debug("Cache MISS para %s", cache_key)

        async with self._inflight_lock:
            future = self._inflight.get(cache_key)

            if future is None:
                future = asyncio.get_running_loop().create_future()
                future.add_done_callback(_consume_future_exception)

                self._inflight[cache_key] = future
                is_owner = True
            else:
                is_owner = False

        if not is_owner:
            return await asyncio.shield(future)

        try:
            data = await self._breaker.call(
                self._fetcher.fetch,
                endpoint,
                params,
            )

            if data:
                await self._redis.setex(
                    cache_key,
                    ttl_seconds,
                    json.dumps(data),
                )

            future.set_result(data)

            return data

        except asyncio.CancelledError:
            if not future.done():
                future.cancel()

            raise

        except Exception as exc:
            translated_exc = self._translate_external_error(exc)

            if not future.done():
                future.set_exception(translated_exc)

            if translated_exc is not exc:
                raise translated_exc from exc

            raise

        finally:
            async with self._inflight_lock:
                if self._inflight.get(cache_key) is future:
                    self._inflight.pop(cache_key, None)

    async def search(
        self,
        query: str,
        entity_type: str,
        limit: int = 25,
        offset: int = 0,
    ) -> list[dict]:
        from .constants import SEARCH_RESULT_KEYS

        key = SEARCH_RESULT_KEYS.get(entity_type)

        if not key:
            raise ValueError(f"Tipo não suportado: {entity_type}")

        data = await self._get(
            entity_type,
            {
                "query": query,
                "limit": limit,
                "offset": offset,
            },
        )

        return data.get(key, []) if data else []

    async def get_artist(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict | None:
        return await self._get(
            f"artist/{mbid}",
            {"inc": inc} if inc else None,
        )

    async def get_release_group(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict | None:
        return await self._get(
            f"release-group/{mbid}",
            {"inc": inc} if inc else None,
        )

    async def get_album(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict | None:
        return await self.get_release_group(mbid, inc)

    async def get_release(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict | None:
        return await self._get(
            f"release/{mbid}",
            {"inc": inc} if inc else None,
        )

    async def get_recording(
        self,
        mbid: str,
        inc: str | None = None,
    ) -> dict | None:
        return await self._get(
            f"recording/{mbid}",
            {"inc": inc} if inc else None,
        )

    async def browse_release_groups_by_artist(
        self,
        artist_mbid: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        data = await self._get(
            "release-group",
            {
                "artist": artist_mbid,
                "type": "album",
                "release-group-status": "website-default",
                "limit": limit,
                "offset": offset,
            },
        )

        return data.get("release-groups", []) if data else []

    async def browse_releases_by_release_group(
        self,
        release_group_mbid: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        data = await self._get(
            "release",
            {
                "release-group": release_group_mbid,
                "status": "official",
                "inc": "media",
                "limit": limit,
                "offset": offset,
            },
        )

        return data.get("releases", []) if data else []

    async def browse_recordings_by_artist(
        self,
        artist_mbid: str,
        limit: int = 25,
        offset: int = 0,
    ) -> list[dict]:
        data = await self._get(
            "recording",
            {
                "artist": artist_mbid,
                "limit": limit,
                "offset": offset,
            },
        )

        return data.get("recordings", []) if data else []