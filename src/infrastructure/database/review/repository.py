from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.review.entity import Review
from src.domain.review.repository import IReviewRepository
from src.infrastructure.database.album_track.model import AlbumTrackModel
from src.infrastructure.database.review.mapper import ReviewMapper
from src.infrastructure.database.review.model import ReviewModel


class ReviewRepository(IReviewRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    async def save(self, review: Review) -> Review:
        review_model = ReviewMapper.to_model(review)

        self._session.add(review_model)
        await self._session.flush()

        return ReviewMapper.to_entity(review_model)

    async def get_score_summaries_by_track_ids(
        self,
        track_ids: list[UUID],
    ) -> dict[UUID, tuple[Decimal, int]]:
        if not track_ids:
            return {}

        statement = (
            select(
                ReviewModel.track_id,
                func.sum(ReviewModel.score).label("score_sum"),
                func.count(ReviewModel.id).label("review_count"),
            )
            .where(
                ReviewModel.track_id.in_(track_ids),
                ReviewModel.is_active.is_(True),
            )
            .group_by(ReviewModel.track_id)
        )

        result = await self._session.execute(statement)

        return {
            track_id: (Decimal(score_sum), int(review_count))
            for track_id, score_sum, review_count in result.all()
        }

    async def get_by_id(self, review_id: UUID) -> Review | None:
        statement = select(ReviewModel).where(
            ReviewModel.id == review_id,
            ReviewModel.is_active.is_(True),
        )

        result = await self._session.execute(statement)
        review_model = result.scalar_one_or_none()

        if review_model is None:
            return None

        return ReviewMapper.to_entity(review_model)

    async def get_by_user(
        self,
        user_id: UUID,
        limit: int,
        offset: int,
    ) -> list[Review]:
        statement = (
            select(ReviewModel)
            .where(
                ReviewModel.user_id == user_id,
                ReviewModel.is_active.is_(True),
            )
            .order_by(ReviewModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            ReviewMapper.to_entity(review)
            for review in result.scalars().all()
        ]

    async def get_by_track(
        self,
        track_id: UUID,
        limit: int,
        offset: int,
    ) -> list[Review]:
        statement = (
            select(ReviewModel)
            .where(
                ReviewModel.track_id == track_id,
                ReviewModel.is_active.is_(True),
            )
            .order_by(ReviewModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            ReviewMapper.to_entity(review)
            for review in result.scalars().all()
        ]

    async def get_by_album(
        self,
        album_id: UUID,
        limit: int,
        offset: int,
    ) -> list[Review]:
        album_track_ids = (
            select(AlbumTrackModel.track_id)
            .where(AlbumTrackModel.album_id == album_id)
        )

        statement = (
            select(ReviewModel)
            .where(
                ReviewModel.track_id.in_(album_track_ids),
                ReviewModel.is_active.is_(True),
            )
            .order_by(
                ReviewModel.created_at.desc(),
                ReviewModel.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            ReviewMapper.to_entity(review)
            for review in result.scalars().all()
        ]

    async def get_by_user_and_track(
        self,
        user_id: UUID,
        track_id: UUID,
    ) -> Review | None:
        statement = select(ReviewModel).where(
            ReviewModel.user_id == user_id,
            ReviewModel.track_id == track_id,
            ReviewModel.is_active.is_(True),
        )

        result = await self._session.execute(statement)
        review_model = result.scalar_one_or_none()

        if review_model is None:
            return None

        return ReviewMapper.to_entity(review_model)

    async def update(
        self,
        review_id: UUID,
        update_data: dict[str, Any],
    ) -> Review | None:
        if not update_data:
            return None

        statement = (
            update(ReviewModel)
            .where(
                ReviewModel.id == review_id,
                ReviewModel.is_active.is_(True),
            )
            .values(**update_data)
            .returning(ReviewModel)
        )

        result = await self._session.execute(statement)
        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return ReviewMapper.to_entity(updated_model)

    async def delete(self, review_id: UUID) -> bool:
        statement = (
            update(ReviewModel)
            .where(
                ReviewModel.id == review_id,
                ReviewModel.is_active.is_(True),
            )
            .values(is_active=False)
        )

        result = await self._session.execute(statement)

        return result.rowcount > 0