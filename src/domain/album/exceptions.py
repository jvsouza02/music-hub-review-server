from http import HTTPStatus

from src.domain.global_exception import GlobalException


class AlbumNotFoundException(GlobalException):
    def __init__(self, message: str = "Album not found"):
        super().__init__(message=message, status_code=HTTPStatus.NOT_FOUND)


class AlbumMetadataUnavailableException(GlobalException):
    def __init__(self, message: str = "Album metadata is incomplete or unavailable"):
        super().__init__(message=message, status_code=HTTPStatus.BAD_GATEWAY)
