from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Path, Query, status

from src.application.user.services import UserService
from src.domain.user.entity import User
from src.presentation.api.v1.auth.deps import (
    get_authorized_user,
    get_current_user,
    get_moderator_admin_user,
)

from ..rate_limiter import RateLimiter
from .deps import get_user_service
from .schema import (
    UserCreateSchema,
    UserPublicSchema,
    UserResponseSchema,
    UserUpdateSchema,
)

user_router = APIRouter(prefix="/users", tags=["User"])


@user_router.get(
    "/",
    response_model=list[UserResponseSchema],
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(get_moderator_admin_user)],
    operation_id="listUsers",
)
async def get_users(
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> list[UserResponseSchema]:
    users = await user_service.get_users()
    return [UserResponseSchema.model_validate(user) for user in users]


@user_router.get(
    "/me",
    response_model=UserResponseSchema,
    status_code=status.HTTP_200_OK,
    operation_id="getCurrentUser",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponseSchema:
    return UserResponseSchema.model_validate(current_user)


@user_router.get(
    "/public",
    response_model=list[UserPublicSchema],
    status_code=status.HTTP_200_OK,
    operation_id="listPublicUsers",
)
async def get_public_users(
    ids: Annotated[list[UUID], Query(min_length=1, max_length=100)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> list[UserPublicSchema]:
    unique_ids = list(dict.fromkeys(ids))
    users = await user_service.get_public_users(unique_ids)
    return [UserPublicSchema.model_validate(user) for user in users]


@user_router.get(
    "/{user_id}",
    response_model=UserPublicSchema,
    status_code=status.HTTP_200_OK,
    operation_id="getPublicUser",
)
async def get_user(
    user_id: Annotated[UUID, Path()],
    user_service: Annotated[UserService, Depends(get_user_service)],
):
    user = await user_service.get_user(user_id)
    return UserPublicSchema.model_validate(user)


@user_router.post(
    "/",
    response_model=UserResponseSchema,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(RateLimiter(max_requests=5, window_seconds=60))],
    operation_id="createUser",
)
async def create_user(
    data: Annotated[UserCreateSchema, Body()],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserResponseSchema:
    user = await user_service.create_user(**data.model_dump())
    return UserResponseSchema.model_validate(user)


@user_router.patch(
    "/{user_id}",
    response_model=UserResponseSchema,
    status_code=status.HTTP_200_OK,
    dependencies=[
        Depends(get_authorized_user),
        Depends(RateLimiter(max_requests=5, window_seconds=60)),
    ],
    operation_id="updateUser",
)
async def update_user(
    user_id: Annotated[UUID, Path()],
    data: Annotated[UserUpdateSchema, Body()],
    user_service: Annotated[UserService, Depends(get_user_service)],
):
    user = await user_service.edit_user(
        user_id,
        **data.model_dump(exclude_unset=True),
    )
    return UserResponseSchema.model_validate(user)


@user_router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(get_authorized_user),
        Depends(RateLimiter(max_requests=5, window_seconds=60)),
    ],
    operation_id="deleteUser",
)
async def delete_user(
    user_id: Annotated[UUID, Path()],
    user_service: Annotated[UserService, Depends(get_user_service)],
):
    await user_service.delete_user(user_id)
