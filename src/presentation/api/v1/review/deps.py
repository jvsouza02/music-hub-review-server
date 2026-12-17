from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.aggregation.orchestrator import (
    AggregationOrchestrator,
)
from src.application.album.services import AlbumService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.application.review.services import ReviewService
from src.infrastructure.database.album.repository import AlbumRepository
from src.infrastructure.database.album_track.repository import (
    AlbumTrackRepository,
)
from src.infrastructure.database.artist.repository import ArtistRepository
from src.infrastructure.database.connection import get_db
from src.infrastructure.database.review.repository import ReviewRepository
from src.infrastructure.database.track.repository import TrackRepository
from src.presentation.api.v1.album.deps import get_album_service
from src.presentation.api.v1.deps import get_musicbrainz_client


async def get_review_service(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
    musicbrainz_client: Annotated[
        IMusicBrainzClient,
        Depends(get_musicbrainz_client),
    ],
    album_service: Annotated[
        AlbumService,
        Depends(get_album_service),
    ],
) -> ReviewService:
    artist_repo = ArtistRepository(session)
    album_repo = AlbumRepository(session)
    track_repo = TrackRepository(session)
    album_track_repo = AlbumTrackRepository(session)
    review_repo = ReviewRepository(session)

    aggregation_orchestrator = AggregationOrchestrator(
        track_repository=track_repo,
        album_track_repository=album_track_repo,
        album_repository=album_repo,
        artist_repository=artist_repo,
        review_repository=review_repo,
    )

    return ReviewService(
        review_repository=review_repo,
        track_repository=track_repo,
        album_service=album_service,
        musicbrainz_client=musicbrainz_client,
        aggregation_orchestrator=aggregation_orchestrator,
    )
