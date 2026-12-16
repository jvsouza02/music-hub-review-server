from uuid import UUID

from src.application.album.services import AlbumService
from src.application.aggregation.orchestrator import (
    AggregationOrchestrator,
)
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.music.value_objects.score import Score
from src.domain.review.entity import Review
from src.domain.review.community_review import CommunityReview
from src.domain.review.exceptions import (
    ReviewAlreadyExistsException,
    ReviewNotFoundException,
)
from src.domain.review.repository import IReviewRepository
from src.domain.track.entity import Track
from src.domain.track.exceptions import TrackNotFoundException
from src.domain.track.repository import ITrackRepository
from src.domain.user.exceptions import NotAuthorizedUser

class ReviewService:
    def __init__(
        self,
        review_repository: IReviewRepository,
        track_repository: ITrackRepository,
        album_service: AlbumService,
        musicbrainz_client: IMusicBrainzClient,
        aggregation_orchestrator: AggregationOrchestrator,
    ):
        self._review_repository = review_repository
        self._track_repository = track_repository
        self._album_service = album_service
        self._musicbrainz_client = musicbrainz_client
        self._aggregation_orchestrator = aggregation_orchestrator

    async def create_review(
        self,
        user_id: UUID,
        track_mbid: str,
        score_value: float,
        body: str | None,
    ) -> Review:
        score_obj = Score.from_float(score_value)

        track = await self._get_or_create_track(track_mbid)

        await self._aggregation_orchestrator.lock_scope_for_track(
            track.id
        )

        existing_review = (
            await self._review_repository.get_by_user_and_track(
                user_id,
                track.id,
            )
        )

        if existing_review is not None:
            raise ReviewAlreadyExistsException()

        review = Review(
            user_id=user_id,
            track_id=track.id,
            score=score_obj,
            body=body,
        )

        saved_review = await self._review_repository.save(review)

        await self._aggregation_orchestrator.run_aggregation_for_new_review(
            track.id,
        )

        return saved_review

    async def _get_or_create_track(
        self,
        track_mbid: str,
    ) -> Track:
        try:
            normalized_track_mbid = str(UUID(track_mbid))
        except (ValueError, TypeError) as error:
            raise TrackNotFoundException() from error

        track = await self._track_repository.get_by_mbid(
            normalized_track_mbid
        )

        if track is not None:
            return track

        recording_data = await self._musicbrainz_client.get_recording(
            normalized_track_mbid,
            inc="releases release-groups",
        )

        if not isinstance(recording_data, dict):
            raise TrackNotFoundException()

        raw_recording_mbid = recording_data.get("id")

        try:
            returned_track_mbid = str(UUID(raw_recording_mbid))
        except (ValueError, TypeError) as error:
            raise TrackNotFoundException() from error

        if returned_track_mbid != normalized_track_mbid:
            raise TrackNotFoundException()

        title = recording_data.get("title")

        if not isinstance(title, str) or not title.strip():
            raise TrackNotFoundException()

        for release_group_mbid in self._get_album_release_group_candidates(
            recording_data
        ):
            try:
                await self._album_service.get_album_by_release_group_mbid(
                    release_group_mbid
                )
            except (
                AlbumNotFoundException,
                AlbumMetadataUnavailableException,
            ):
                continue

            track = await self._track_repository.get_by_mbid(
                normalized_track_mbid
            )

            if track is not None:
                return track

        duration_ms = recording_data.get("length")

        if (
            isinstance(duration_ms, bool)
            or not isinstance(duration_ms, int)
            or duration_ms < 0
        ):
            duration_ms = None

        standalone_track = Track(
            mbid=normalized_track_mbid,
            title=title.strip(),
            duration_ms=duration_ms,
        )

        return await self._track_repository.save(standalone_track)

    @staticmethod
    def _get_album_release_group_candidates(
        recording_data: dict,
    ) -> list[str]:
        release_groups = recording_data.get("release-groups")

        if not isinstance(release_groups, list):
            return []

        candidates = []
        seen_mbids = set()

        for release_group in release_groups:
            if not isinstance(release_group, dict):
                continue

            primary_type = release_group.get("primary-type")

            if (
                not isinstance(primary_type, str)
                or primary_type.casefold() != "album"
            ):
                continue

            raw_mbid = release_group.get("id")

            try:
                release_group_mbid = str(UUID(raw_mbid))
            except (ValueError, TypeError):
                continue

            if release_group_mbid in seen_mbids:
                continue

            first_release_date = release_group.get(
                "first-release-date"
            )

            if (
                not isinstance(first_release_date, str)
                or not first_release_date.strip()
            ):
                first_release_date = "9999"

            candidates.append((
                first_release_date,
                release_group_mbid,
            ))

            seen_mbids.add(release_group_mbid)

        candidates.sort(
            key=lambda candidate: (
                candidate[0],
                candidate[1],
            )
        )

        return [
            release_group_mbid
            for _, release_group_mbid in candidates
        ]

    async def get_recent_reviews(
        self,
        limit: int,
        offset: int,
    ) -> list[CommunityReview]:
        return await self._review_repository.get_recent(
            limit=limit,
            offset=offset,
        )

    async def get_review_by_id(
        self,
        review_id: UUID,
    ) -> Review:
        review = await self._review_repository.get_by_id(review_id)

        if review is None:
            raise ReviewNotFoundException()

        return review

    async def get_review_by_user(
        self,
        user_id: UUID,
        limit: int,
        offset: int,
    ) -> list[Review]:
        return await self._review_repository.get_by_user(
            user_id,
            limit,
            offset,
        )

    async def get_review_by_track(
        self,
        track_id: UUID,
        limit: int,
        offset: int,
    ) -> list[Review]:
        return await self._review_repository.get_by_track(
            track_id,
            limit,
            offset,
        )

    async def get_review_by_user_and_track(
        self,
        user_id: UUID,
        track_id: UUID,
    ) -> Review | None:
        return await self._review_repository.get_by_user_and_track(
            user_id,
            track_id,
        )

    async def get_review_by_album(
        self,
        album_id: UUID,
        limit: int,
        offset: int,
    ) -> list[Review]:
        return await self._review_repository.get_by_album(
            album_id,
            limit,
            offset,
        )

    async def update_review(
        self,
        review_id: UUID,
        current_user_id: UUID,
        new_score_value: float | None = None,
        new_body: str | None = None,
        update_body: bool | None = None,
    ) -> tuple[Review, float]:
        review = await self._review_repository.get_by_id(
            review_id
        )

        if review is None:
            raise ReviewNotFoundException()

        if review.user_id != current_user_id:
            raise NotAuthorizedUser()

        new_score = (
            Score.from_float(new_score_value)
            if new_score_value is not None
            else None
        )

        if new_score is not None:
            await self._aggregation_orchestrator.lock_scope_for_track(
                review.track_id
            )

            review = await self._review_repository.get_by_id(review_id)
            if review is None:
                raise ReviewNotFoundException()

            if review.user_id != current_user_id:
                raise NotAuthorizedUser()

            new_score = Score.from_float(new_score_value)

        if update_body is None:
            update_body = new_body is not None

        old_score_float = float(review.score.value)

        update_data = {
            "is_edited": True,
        }

        new_score_float = None

        if new_score is not None:
            new_score_float = float(new_score.value)
            update_data["score"] = new_score.value

        if update_body:
            update_data["body"] = new_body

        updated_review = await self._review_repository.update(
            review_id,
            update_data,
        )

        if updated_review is None:
            raise ReviewNotFoundException()

        if (
            new_score_float is not None
            and old_score_float != new_score_float
        ):
            await self._aggregation_orchestrator.run_aggregation_for_updated_review(
                updated_review.track_id,
            )

        return updated_review, old_score_float

    async def delete_review(
        self,
        review_id: UUID,
        current_user_id: UUID,
    ) -> tuple[Review, float]:
        review = await self._review_repository.get_by_id(
            review_id
        )

        if review is None:
            raise ReviewNotFoundException()

        if review.user_id != current_user_id:
            raise NotAuthorizedUser()

        await self._aggregation_orchestrator.lock_scope_for_track(
            review.track_id
        )

        review = await self._review_repository.get_by_id(review_id)
        if review is None:
            raise ReviewNotFoundException()

        if review.user_id != current_user_id:
            raise NotAuthorizedUser()

        old_score_float = float(review.score.value)

        deleted = await self._review_repository.delete(
            review_id
        )

        if not deleted:
            raise ReviewNotFoundException()

        await self._aggregation_orchestrator.run_aggregation_for_deleted_review(
            review.track_id,
        )

        return review, old_score_float