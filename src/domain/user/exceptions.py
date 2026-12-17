from http import HTTPStatus

from src.domain.global_exception import GlobalException


class EmailAlreadyInUseException(GlobalException):
    def __init__(self, message="Este email já está em uso."):
        super().__init__(message=message, status_code=HTTPStatus.BAD_REQUEST)


class UserNotFoundException(GlobalException):
    def __init__(self, message="User not found."):
        super().__init__(message=message, status_code=HTTPStatus.NOT_FOUND)


class InvalidCredentialsException(GlobalException):
    def __init__(self, message="Incorrect email or password."):
        super().__init__(message=message, status_code=HTTPStatus.UNAUTHORIZED)


class NotAuthorizedUser(GlobalException):
    def __init__(self, message="User not authorized."):
        super().__init__(message=message, status_code=HTTPStatus.UNAUTHORIZED)
