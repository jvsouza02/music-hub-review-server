from abc import ABC, abstractmethod
from typing import Any
from uuid import UUID

from .entity import User


class IUserRepository(ABC):
    @abstractmethod
    async def save(self, user: User) -> User: ...

    @abstractmethod
    async def get_by_id(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    async def get_by_ids(self, user_ids: list[UUID]) -> list[User]: ...

    @abstractmethod
    async def get_all(self) -> list[User]: ...

    @abstractmethod
    async def update(
        self,
        user_id: UUID,
        update_data: dict[str, Any],
    ) -> User | None: ...

    @abstractmethod
    async def delete(self, user_id: UUID) -> bool: ...
