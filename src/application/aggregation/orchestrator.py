import logging

from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from src.application.review.score_aggregation_service import (
    AlbumScoreData,
    ScoreAggregationService,
    TrackScoreData,
)


logger = logging.getLogger(__name__)


class AggregationOrchestrator:
    def __init__(
        self,
        track_repository,
        album_track_repository,
        album_repository,
        artist_repository,
    ):
        self._track_repository = track_repository
        self._album_track_repository = album_track_repository
        self._album_repository = album_repository
        self._artist_repository = artist_repository

    async def run_aggregation_for_new_review(
        self,
        track_id: UUID,
        new_score_value: float,
    ) -> None:
        track = await self._track_repository.get_by_id(track_id)

        if track is None:
            raise RuntimeError(
                f"Track {track_id} was not found during aggregation."
            )

        old_count = track.review_count or 0
        old_average = track.average_score or Decimal("0.0")
        new_score = Decimal(str(new_score_value))

        new_count = old_count + 1

        new_average = (
            (old_average * Decimal(old_count)) + new_score
        ) / Decimal(new_count)

        track_average = new_average.quantize(
            Decimal("0.1"),
            rounding=ROUND_HALF_UP,
        )

        await self._track_repository.update_aggregation(
            track.id,
            average_score=track_average,
            review_count=new_count,
        )

        await self._cascade_album_and_artist(
            track.id,
            self._track_repository,
            self._album_track_repository,
            self._album_repository,
            self._artist_repository,
        )

        logger.info(
            "New review aggregation completed for track %s",
            track_id,
        )

    async def run_aggregation_for_updated_review(
        self,
        track_id: UUID,
        old_score_value: float,
        new_score_value: float,
    ) -> None:
        track = await self._track_repository.get_by_id(track_id)

        if track is None:
            raise RuntimeError(
                f"Track {track_id} was not found during aggregation."
            )

        current_count = track.review_count or 0

        if current_count <= 0:
            raise RuntimeError(
                f"Track {track_id} has an invalid review count."
            )

        current_average = (
            track.average_score or Decimal("0.0")
        )

        old_score = Decimal(str(old_score_value))
        new_score = Decimal(str(new_score_value))

        new_average = (
            (current_average * Decimal(current_count))
            - old_score
            + new_score
        ) / Decimal(current_count)

        track_average = new_average.quantize(
            Decimal("0.1"),
            rounding=ROUND_HALF_UP,
        )

        await self._track_repository.update_aggregation(
            track.id,
            average_score=track_average,
            review_count=current_count,
        )

        await self._cascade_album_and_artist(
            track.id,
            self._track_repository,
            self._album_track_repository,
            self._album_repository,
            self._artist_repository,
        )

        logger.info(
            "Updated review aggregation completed for track %s",
            track_id,
        )

    async def run_aggregation_for_deleted_review(
        self,
        track_id: UUID,
        deleted_score_value: float,
    ) -> None:
        track = await self._track_repository.get_by_id(track_id)

        if track is None:
            raise RuntimeError(
                f"Track {track_id} was not found during aggregation."
            )

        current_count = track.review_count or 0
        current_average = (
            track.average_score or Decimal("0.0")
        )

        deleted_score = Decimal(str(deleted_score_value))

        if current_count <= 1:
            new_count = 0
            track_average = None
        else:
            new_count = current_count - 1

            new_average = (
                (current_average * Decimal(current_count))
                - deleted_score
            ) / Decimal(new_count)

            track_average = new_average.quantize(
                Decimal("0.1"),
                rounding=ROUND_HALF_UP,
            )

        await self._track_repository.update_aggregation(
            track.id,
            average_score=track_average,
            review_count=new_count,
        )

        await self._cascade_album_and_artist(
            track.id,
            self._track_repository,
            self._album_track_repository,
            self._album_repository,
            self._artist_repository,
        )

        logger.info(
            "Deleted review aggregation completed for track %s",
            track_id,
        )

    @staticmethod
    async def _cascade_album_and_artist(
        track_id: UUID,
        track_repo,
        album_track_repo,
        album_repo,
        artist_repo,
    ) -> None:
        associations = await album_track_repo.get_by_track(track_id)

        if not associations:
            return

        affected_album_ids = list(
            dict.fromkeys(
                association.album_id
                for association in associations
            )
        )

        affected_artist_ids = set()

        for album_id in affected_album_ids:
            album = await album_repo.get_by_id(album_id)

            if album is None:
                continue

            album_tracks = await track_repo.get_by_album(album.id)

            unique_tracks_by_id = {}

            for album_track in album_tracks:
                unique_tracks_by_id.setdefault(
                    album_track.id,
                    album_track,
                )

            track_data_list = [
                TrackScoreData(
                    average=track.average_score,
                    review_count=track.review_count,
                )
                for track in unique_tracks_by_id.values()
                if (
                    track.review_count > 0
                    and track.average_score is not None
                )
            ]

            album_aggregation = (
                ScoreAggregationService.calculate_album_average(
                    tracks=track_data_list,
                    total_tracks=(
                        album.total_tracks
                        or len(unique_tracks_by_id)
                    ),
                )
            )

            if (
                album.average_score != album_aggregation.average
                or album.review_count != album_aggregation.reviewed_count
            ):
                await album_repo.update_aggregation(
                    album.id,
                    average_score=album_aggregation.average,
                    review_count=album_aggregation.reviewed_count,
                )

            affected_artist_ids.add(album.artist_id)

        for artist_id in affected_artist_ids:
            artist = await artist_repo.get_by_id(artist_id)

            if artist is None:
                continue

            artist_albums = await album_repo.get_by_artist(artist.id)

            album_data_list = [
                AlbumScoreData(
                    average=album.average_score,
                    reviewed_tracks=album.review_count,
                )
                for album in artist_albums
                if (
                    album.review_count > 0
                    and album.average_score is not None
                )
            ]

            artist_aggregation = (
                ScoreAggregationService.calculate_artist_average(
                    albums=album_data_list,
                    total_albums=len(artist_albums),
                )
            )

            if (
                artist.average_score != artist_aggregation.average
                or artist.review_count != artist_aggregation.reviewed_count
            ):
                await artist_repo.update_aggregation(
                    artist.id,
                    average_score=artist_aggregation.average,
                    review_count=artist_aggregation.reviewed_count,
                )