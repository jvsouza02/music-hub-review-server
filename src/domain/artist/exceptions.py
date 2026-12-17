from http import HTTPStatus

from src.domain.global_exception import GlobalException


class ArtistNotFoundException(GlobalException):
    def __init__(self, message="Artist not found."):
        super().__init__(message=message, status_code=HTTPStatus.NOT_FOUND)
