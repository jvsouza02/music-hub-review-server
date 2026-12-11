import logging
from collections import defaultdict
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
        review_repository,
    ):
        self._track_repository = track_repository
        self._album_track_repository = album_track_repository
        self._album_repository = album_repository
        self._artist_repository = artist_repository
        self._review_repository = review_repository

    async def lock_scope_for_track(self, track_id: UUID) -> None:
        associations = await self._album_track_repository.get_by_track(
            track_id
        )
        album_ids = sorted(
            {association.album_id for association in associations},
            key=str,
        )

        albums = await self._album_repository.get_by_ids(album_ids)
        artist_ids = sorted(
            {album.artist_id for album in albums},
            key=str,
        )

        await self._artist_repository.lock_by_ids(artist_ids)
        await self._album_repository.lock_by_ids(album_ids)

        track_locked = await self._track_repository.lock_by_id_for_update(
            track_id
        )
        if not track_locked:
            raise RuntimeError(
                f"Track {track_id} was not found while locking aggregation."
            )

    async def run_aggregation_for_new_review(
        self,
        track_id: UUID,
    ) -> None:
        await self._recalculate_track_and_parents(track_id)
        logger.info(
            "New review aggregation completed for track %s",
            track_id,
        )

    async def run_aggregation_for_updated_review(
        self,
        track_id: UUID,
    ) -> None:
        await self._recalculate_track_and_parents(track_id)
        logger.info(
            "Updated review aggregation completed for track %s",
            track_id,
        )

    async def run_aggregation_for_deleted_review(
        self,
        track_id: UUID,
    ) -> None:
        await self._recalculate_track_and_parents(track_id)
        logger.info(
            "Deleted review aggregation completed for track %s",
            track_id,
        )

    async def _recalculate_track_and_parents(
        self,
        track_id: UUID,
    ) -> None:
        associations = await self._album_track_repository.get_by_track(
            track_id
        )
        affected_album_ids = sorted(
            {association.album_id for association in associations},
            key=str,
        )

        albums = await self._album_repository.get_by_ids(
            affected_album_ids
        )
        albums_by_id = {album.id: album for album in albums}

        album_associations = (
            await self._album_track_repository.get_by_albums(
                affected_album_ids
            )
            if affected_album_ids
            else []
        )

        track_ids = {track_id}
        tracks_by_album: dict[UUID, set[UUID]] = defaultdict(set)
        for association in album_associations:
            tracks_by_album[association.album_id].add(association.track_id)
            track_ids.add(association.track_id)

        score_summaries = (
            await self._review_repository.get_score_summaries_by_track_ids(
                sorted(track_ids, key=str)
            )
        )

        track_score_sum, track_review_count = score_summaries.get(
            track_id,
            (Decimal("0"), 0),
        )
        track_average = self._calculate_average(
            track_score_sum,
            track_review_count,
        )

        await self._track_repository.update_aggregation(
            track_id,
            average_score=track_average,
            review_count=track_review_count,
        )

        if not affected_album_ids:
            return

        affected_artist_ids = set()

        for album_id in affected_album_ids:
            album = albums_by_id.get(album_id)
            if album is None:
                continue

            album_track_data = []
            for associated_track_id in tracks_by_album.get(album_id, set()):
                score_summary = score_summaries.get(associated_track_id)
                if score_summary is None:
                    continue

                score_sum, review_count = score_summary
                if review_count <= 0:
                    continue

                album_track_data.append(
                    TrackScoreData(
                        score_sum=score_sum,
                        review_count=review_count,
                    )
                )

            album_aggregation = (
                ScoreAggregationService.calculate_album_average(
                    tracks=album_track_data,
                    total_tracks=(
                        album.total_tracks
                        or len(tracks_by_album.get(album_id, set()))
                    ),
                )
            )

            if (
                album.average_score != album_aggregation.average
                or album.review_count != album_aggregation.reviewed_count
            ):
                await self._album_repository.update_aggregation(
                    album.id,
                    average_score=album_aggregation.average,
                    review_count=album_aggregation.reviewed_count,
                )

            affected_artist_ids.add(album.artist_id)

        if not affected_artist_ids:
            return

        sorted_artist_ids = sorted(affected_artist_ids, key=str)
        artists = await self._artist_repository.get_by_ids(
            sorted_artist_ids
        )
        artist_albums = await self._album_repository.get_by_artist_ids(
            sorted_artist_ids
        )

        albums_by_artist: dict[UUID, list] = defaultdict(list)
        for album in artist_albums:
            albums_by_artist[album.artist_id].append(album)

        for artist in artists:
            artist_album_data = [
                AlbumScoreData(
                    average=album.average_score,
                    reviewed_tracks=album.review_count,
                )
                for album in albums_by_artist.get(artist.id, [])
                if (
                    album.review_count > 0
                    and album.average_score is not None
                )
            ]

            artist_aggregation = (
                ScoreAggregationService.calculate_artist_average(
                    albums=artist_album_data,
                    total_albums=len(
                        albums_by_artist.get(artist.id, [])
                    ),
                )
            )

            if (
                artist.average_score != artist_aggregation.average
                or artist.review_count != artist_aggregation.reviewed_count
            ):
                await self._artist_repository.update_aggregation(
                    artist.id,
                    average_score=artist_aggregation.average,
                    review_count=artist_aggregation.reviewed_count,
                )

    @staticmethod
    def _calculate_average(
        score_sum: Decimal,
        review_count: int,
    ) -> Decimal | None:
        if review_count <= 0:
            return None

        return (
            score_sum / Decimal(review_count)
        ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)