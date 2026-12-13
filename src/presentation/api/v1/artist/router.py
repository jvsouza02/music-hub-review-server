from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.application.album.services import AlbumService
from src.application.artist.services import ArtistService
from src.domain.album.entity import Album
from src.domain.artist.entity import Artist
from src.presentation.api.v1.album.deps import get_album_service
from src.presentation.api.v1.album.schema import (
    AlbumDiscographyItem,
    AlbumFiltersParams,
    AlbumResponse,
    AlbumSearchResult,
)
from src.presentation.api.v1.artist.deps import get_artist_service

from .schema import (
    ArtistFiltersParams,
    ArtistResponse,
    ArtistSearchResult,
)


artist_router = APIRouter(prefix="/artists", tags=["Artist"])


@artist_router.get(
    "/search/local",
    response_model=list[ArtistSearchResult],
    status_code=status.HTTP_200_OK,
    operation_id="searchLocalArtists",
)
async def search_local_artists(
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
    query: Annotated[str, Query(min_length=1, max_length=100)],
) -> list[dict]:
    return await artist_service.search_local_artists(query)


@artist_router.get(
    "/search",
    response_model=list[ArtistSearchResult],
    status_code=status.HTTP_200_OK,
    operation_id="searchArtists",
)
async def search_artists(
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
    query: Annotated[str, Query(min_length=1, max_length=100)],
) -> list[dict]:
    return await artist_service.search_artists(query)


@artist_router.get(
    "/id/{artist_id}",
    response_model=ArtistResponse,
    status_code=status.HTTP_200_OK,
    operation_id="getArtistById",
)
async def get_artist_by_id(
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
    artist_id: UUID,
) -> Artist:
    return await artist_service.get_artist_by_id(artist_id)


@artist_router.get(
    "/mbid/{artist_mbid}",
    response_model=ArtistResponse,
    status_code=status.HTTP_200_OK,
    operation_id="getArtistByMbid",
)
async def get_artist_by_mbid(
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
    artist_mbid: str,
) -> Artist:
    return await artist_service.get_artist_by_mbid(str(artist_mbid))


@artist_router.get(
    "/{artist_id}/discography",
    response_model=list[AlbumDiscographyItem],
    status_code=status.HTTP_200_OK,
    operation_id="listArtistDiscography",
)
async def get_artist_discography(
    artist_id: UUID,
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    filters: Annotated[AlbumFiltersParams, Query()],
) -> list[dict]:
    artist = await artist_service.get_artist_by_id(artist_id)

    return await album_service.get_artist_discography(
        artist_mbid=artist.mbid,
        limit=filters.limit,
        offset=filters.offset,
    )


@artist_router.get(
    "/{artist_id}/albums",
    response_model=list[AlbumResponse],
    status_code=status.HTTP_200_OK,
    operation_id="listArtistAlbums",
)
async def get_artist_albums(
    album_service: Annotated[AlbumService, Depends(get_album_service)],
    artist_id: UUID,
) -> list[Album]:
    return await album_service.get_albums_by_artist(artist_id)


@artist_router.get(
    "/",
    response_model=list[ArtistResponse],
    status_code=status.HTTP_200_OK,
    operation_id="listArtists",
)
async def get_all_artists(
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
    filters: Annotated[ArtistFiltersParams, Query()],
) -> list[Artist]:
    return await artist_service.get_all_artist(
        filters.limit,
        filters.offset,
    )