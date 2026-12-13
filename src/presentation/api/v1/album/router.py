from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.application.album.services import AlbumService
from src.application.track.services import TrackService
from src.domain.album.entity import Album
from src.presentation.api.v1.track.deps import get_track_service
from src.presentation.api.v1.track.schema import TrackResponse

from .deps import get_album_service
from .schema import (
    AlbumDetailsResponse,
    AlbumFiltersParams,
    AlbumReleaseGroupDetailsResponse,
    AlbumResponse,
    AlbumSearchResult,
)


album_router = APIRouter(prefix="/albums", tags=["Album"])


@album_router.get(
    "/search/local",
    response_model=list[AlbumSearchResult],
    status_code=status.HTTP_200_OK,
    operation_id="searchLocalAlbums",
)
async def search_local_albums(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    query: Annotated[str, Query(min_length=1, max_length=100)],
) -> list[dict]:
    return await album_service.search_local_albums(query)


@album_router.get(
    "/search",
    response_model=list[AlbumSearchResult],
    status_code=status.HTTP_200_OK,
    operation_id="searchAlbums",
)
async def search_albums(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    query: Annotated[str, Query(min_length=1, max_length=100)],
) -> list[dict]:
    return await album_service.search_albums(query)


@album_router.get(
    "/id/{album_id}",
    response_model=AlbumResponse,
    status_code=status.HTTP_200_OK,
    operation_id="getAlbumById",
)
async def get_album_by_id(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    album_id: UUID,
) -> Album:
    return await album_service.get_album_by_id(album_id)


@album_router.get(
    "/mbid/{album_mbid}",
    response_model=AlbumDetailsResponse,
    status_code=status.HTTP_200_OK,
    operation_id="getAlbumByMbid",
)
async def get_album_by_mbid(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    album_mbid: UUID,
) -> dict:
    return await album_service.get_album_by_mbid(str(album_mbid))


@album_router.get(
    "/release-group/{release_group_mbid}",
    response_model=AlbumReleaseGroupDetailsResponse,
    status_code=status.HTTP_200_OK,
    operation_id="getAlbumByReleaseGroup",
)
async def get_album_by_release_group(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    release_group_mbid: UUID,
) -> dict:
    return await album_service.get_album_by_release_group_mbid(
        str(release_group_mbid)
    )


@album_router.get(
    "/",
    response_model=list[AlbumResponse],
    operation_id="listAlbums",
)
async def get_all_albums(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    filters: Annotated[AlbumFiltersParams, Query()],
) -> list[Album]:
    return await album_service.get_all_albums(
        filters.limit,
        filters.offset,
    )


@album_router.get(
    "/{album_id}/tracks",
    response_model=list[TrackResponse],
    status_code=status.HTTP_200_OK,
    operation_id="listAlbumTracks",
)
async def get_tracks_by_album(
    track_service: Annotated[TrackService, Depends(get_track_service)],
    album_id: UUID,
) -> list[dict]:
    return await track_service.get_track_by_album(album_id)