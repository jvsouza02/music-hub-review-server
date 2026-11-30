from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.artist.services import ArtistService
from src.application.album.services import AlbumService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.infrastructure.database.album.repository import AlbumRepository
from src.infrastructure.database.track.repository import TrackRepository
from src.infrastructure.database.connection import get_db
from src.presentation.api.v1.deps import get_musicbrainz_client
from src.presentation.api.v1.artist.deps import get_artist_service


async def get_album_service(
    session: Annotated[AsyncSession, Depends(get_db)],
    musicbrainz_client: Annotated[
        IMusicBrainzClient,
        Depends(get_musicbrainz_client),
    ],
    artist_service: Annotated[ArtistService, Depends(get_artist_service)],
) -> AlbumService:
    album_repository = AlbumRepository(session)
    track_repository = TrackRepository(session)

    return AlbumService(
        album_repository,
        musicbrainz_client,
        artist_service,
        track_repository
    )