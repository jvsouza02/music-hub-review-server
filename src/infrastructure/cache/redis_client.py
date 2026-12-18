from typing import Any

from redis.asyncio import Redis

from src.core.config import settings


class RedisClient:
    def __init__(
        self,
        url: str = settings.REDIS_URL,
        *,
        socket_connect_timeout: float | None = None,
        socket_timeout: float | None = None,
    ):
        client_options: dict[str, Any] = {"decode_responses": True}

        if socket_connect_timeout is not None:
            client_options["socket_connect_timeout"] = socket_connect_timeout

        if socket_timeout is not None:
            client_options["socket_timeout"] = socket_timeout

        self._client = Redis.from_url(url, **client_options)

    async def get(self, key: str) -> str | None:
        value = await self._client.get(key)

        if isinstance(value, bytes):
            return value.decode("utf-8")

        return value

    async def set(
        self,
        key: str,
        value: str,
        ttl: int = 3600,
    ) -> None:
        await self._client.set(key, value, ex=ttl)

    async def delete(self, key: str) -> None:
        await self._client.delete(key)

    async def eval(
        self,
        script: str,
        numkeys: int,
        *keys_and_args: str | int,
    ) -> Any:
        return await self._client.eval(
            script,
            numkeys,
            *keys_and_args,
        )

    async def close(self) -> None:
        await self._client.aclose()
