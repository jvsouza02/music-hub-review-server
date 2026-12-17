from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.user.services import UserService
from src.domain.user.repository import IUserRepository
from src.infrastructure.database.connection import get_db
from src.infrastructure.database.user.repository import UserRepository


def get_user_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> UserRepository:
    return UserRepository(session)


def get_user_service(
    repository: Annotated[IUserRepository, Depends(get_user_repository)],
) -> UserService:
    return UserService(repository)
