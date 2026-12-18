from typing import cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.application.user.services import UserService
from src.domain.user.entity import User
from src.domain.user.exceptions import UserNotFoundException
from src.domain.user.repository import IUserRepository


def make_user() -> User:
    return User(
        username="MusicFan",
        email="musicfan@example.com",
        password="hashed-password",
    )


class FakeUserRepository:
    def __init__(self):
        self.save = AsyncMock()
        self.get_by_id = AsyncMock()
        self.get_by_ids = AsyncMock()
        self.get_all = AsyncMock()
        self.update = AsyncMock()
        self.delete = AsyncMock()


def make_service():
    repository = FakeUserRepository()
    service = UserService(cast(IUserRepository, repository))
    return service, repository


async def test_create_user_hashes_password_and_persists_entity():
    service, repository = make_service()
    expected_user = make_user()
    repository.save.return_value = expected_user

    with patch(
        "src.application.user.services.generate_password_hash",
        return_value="generated-hash",
    ) as hash_password:
        result = await service.create_user(
            "MusicFan",
            "musicfan@example.com",
            "plain-password",
        )

    assert result == expected_user

    hash_password.assert_called_once_with("plain-password")
    repository.save.assert_awaited_once()

    saved_user = repository.save.await_args.args[0]

    assert isinstance(saved_user, User)
    assert saved_user.username == "MusicFan"
    assert saved_user.email == "musicfan@example.com"
    assert saved_user.password == "generated-hash"


async def test_get_user_returns_existing_user():
    service, repository = make_service()
    user = make_user()
    repository.get_by_id.return_value = user

    result = await service.get_user(user.id)

    assert result == user
    repository.get_by_id.assert_awaited_once_with(user.id)


async def test_get_user_raises_when_user_does_not_exist():
    service, repository = make_service()
    repository.get_by_id.return_value = None
    user_id = uuid4()

    with pytest.raises(UserNotFoundException):
        await service.get_user(user_id)

    repository.get_by_id.assert_awaited_once_with(user_id)


async def test_get_public_users_removes_duplicate_ids_preserving_order():
    service, repository = make_service()

    first_id = uuid4()
    second_id = uuid4()
    users = [make_user()]

    repository.get_by_ids.return_value = users

    result = await service.get_public_users([first_id, second_id, first_id, second_id])

    assert result == users
    repository.get_by_ids.assert_awaited_once_with([first_id, second_id])


async def test_get_public_users_skips_repository_for_empty_input():
    service, repository = make_service()

    result = await service.get_public_users([])

    assert result == []
    repository.get_by_ids.assert_not_awaited()


async def test_get_users_returns_repository_result():
    service, repository = make_service()
    users = [make_user(), make_user()]
    repository.get_all.return_value = users

    result = await service.get_users()

    assert result == users
    repository.get_all.assert_awaited_once_with()


async def test_edit_user_hashes_password_before_persisting():
    service, repository = make_service()
    user = make_user()
    repository.update.return_value = user
    user_id = uuid4()

    with patch(
        "src.application.user.services.generate_password_hash",
        return_value="new-password-hash",
    ) as hash_password:
        result = await service.edit_user(
            user_id,
            username="NewName",
            password="new-plain-password",
        )

    assert result == user
    hash_password.assert_called_once_with("new-plain-password")

    repository.update.assert_awaited_once_with(
        user_id,
        {
            "username": "NewName",
            "password": "new-password-hash",
        },
    )


async def test_edit_user_does_not_hash_when_password_is_omitted():
    service, repository = make_service()
    user = make_user()
    repository.update.return_value = user
    user_id = uuid4()

    with patch("src.application.user.services.generate_password_hash") as hash_password:
        result = await service.edit_user(
            user_id,
            username="UpdatedName",
        )

    assert result == user
    hash_password.assert_not_called()
    repository.update.assert_awaited_once_with(
        user_id,
        {"username": "UpdatedName"},
    )


async def test_edit_user_does_not_hash_empty_password():
    service, repository = make_service()
    user = make_user()
    repository.update.return_value = user
    user_id = uuid4()

    with patch("src.application.user.services.generate_password_hash") as hash_password:
        await service.edit_user(user_id, password="")

    hash_password.assert_not_called()
    repository.update.assert_awaited_once_with(
        user_id,
        {"password": ""},
    )


async def test_edit_user_raises_when_repository_cannot_find_user():
    service, repository = make_service()
    repository.update.return_value = None
    user_id = uuid4()

    with (
        patch(
            "src.application.user.services.generate_password_hash",
            return_value="hash",
        ),
        pytest.raises(UserNotFoundException),
    ):
        await service.edit_user(user_id, username="MissingUser")

    repository.update.assert_awaited_once_with(
        user_id,
        {"username": "MissingUser"},
    )


async def test_delete_user_returns_none_when_deletion_succeeds():
    service, repository = make_service()
    repository.delete.return_value = True
    user_id = uuid4()

    result = await service.delete_user(user_id)

    assert result is None
    repository.delete.assert_awaited_once_with(user_id)


async def test_delete_user_raises_when_user_does_not_exist():
    service, repository = make_service()
    repository.delete.return_value = False
    user_id = uuid4()

    with pytest.raises(UserNotFoundException):
        await service.delete_user(user_id)

    repository.delete.assert_awaited_once_with(user_id)
