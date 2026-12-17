from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from src.application.review.services import ReviewService
from src.domain.review.entity import Review
from src.domain.user.entity import User
from src.presentation.api.v1.auth.deps import get_current_user
from src.presentation.api.v1.rate_limiter import RateLimiter

from .deps import get_review_service
from .schema import (
    CommunityReviewResponse,
    ReviewCreateRequest,
    ReviewFiltersParams,
    ReviewResponse,
    ReviewUpdateRequest,
)

review_router = APIRouter(
    prefix="/reviews",
    tags=["Review"],
)


@review_router.post(
    "/",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(RateLimiter(max_requests=5, window_seconds=60)),
    ],
    operation_id="createReview",
)
async def create_review(
    data: ReviewCreateRequest,
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
) -> Review:
    return await review_service.create_review(
        user_id=current_user.id,
        track_mbid=str(data.track_mbid),
        score_value=data.score,
        body=data.body,
    )


@review_router.get(
    "/recent",
    status_code=status.HTTP_200_OK,
    response_model=list[CommunityReviewResponse],
    operation_id="listRecentCommunityReviews",
)
async def get_recent_community_reviews(
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
    filters: Annotated[ReviewFiltersParams, Query()],
) -> list[CommunityReviewResponse]:
    reviews = await review_service.get_recent_reviews(
        limit=filters.limit,
        offset=filters.offset,
    )

    return [
        CommunityReviewResponse.model_validate(review, from_attributes=True)
        for review in reviews
    ]


@review_router.get(
    "/id/{review_id}",
    status_code=status.HTTP_200_OK,
    response_model=ReviewResponse,
    operation_id="getReviewById",
)
async def get_review_by_id(
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
    review_id: UUID,
) -> Review:
    return await review_service.get_review_by_id(
        review_id=review_id,
    )


@review_router.get(
    "/user/{user_id}",
    status_code=status.HTTP_200_OK,
    response_model=list[ReviewResponse],
    operation_id="listReviewsByUser",
)
async def get_review_by_user(
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
    user_id: UUID,
    filters: Annotated[
        ReviewFiltersParams,
        Query(),
    ],
) -> list[Review]:
    return await review_service.get_review_by_user(
        user_id=user_id,
        limit=filters.limit,
        offset=filters.offset,
    )


@review_router.get(
    "/track/{track_id}",
    status_code=status.HTTP_200_OK,
    response_model=list[ReviewResponse],
    operation_id="listReviewsByTrack",
)
async def get_review_by_track(
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
    track_id: UUID,
    filters: Annotated[
        ReviewFiltersParams,
        Query(),
    ],
) -> list[Review]:
    return await review_service.get_review_by_track(
        track_id=track_id,
        limit=filters.limit,
        offset=filters.offset,
    )


@review_router.get(
    "/track/{track_id}/mine",
    response_model=ReviewResponse | None,
    status_code=status.HTTP_200_OK,
    operation_id="getMyReviewByTrack",
)
async def get_my_review_by_track(
    track_id: UUID,
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
) -> Review | None:
    return await review_service.get_review_by_user_and_track(
        user_id=current_user.id,
        track_id=track_id,
    )


@review_router.get(
    "/album/{album_id}",
    status_code=status.HTTP_200_OK,
    response_model=list[ReviewResponse],
    operation_id="listReviewsByAlbum",
)
async def get_review_by_album(
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
    album_id: UUID,
    filters: Annotated[
        ReviewFiltersParams,
        Query(),
    ],
) -> list[Review]:
    return await review_service.get_review_by_album(
        album_id,
        filters.limit,
        filters.offset,
    )


@review_router.put(
    "/id/{review_id}",
    response_model=ReviewResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[
        Depends(RateLimiter(max_requests=5, window_seconds=60)),
    ],
    operation_id="updateReview",
)
async def update_review(
    review_id: UUID,
    data: ReviewUpdateRequest,
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
) -> Review:
    updated_review, _ = await review_service.update_review(
        review_id=review_id,
        current_user_id=current_user.id,
        new_score_value=data.new_score_value,
        new_body=data.new_body,
        update_body="new_body" in data.model_fields_set,
    )

    return updated_review


@review_router.delete(
    "/id/{review_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(RateLimiter(max_requests=5, window_seconds=60)),
    ],
    operation_id="deleteReview",
)
async def delete_review(
    review_id: UUID,
    current_user: Annotated[
        User,
        Depends(get_current_user),
    ],
    review_service: Annotated[
        ReviewService,
        Depends(get_review_service),
    ],
) -> None:
    await review_service.delete_review(
        review_id=review_id,
        current_user_id=current_user.id,
    )
