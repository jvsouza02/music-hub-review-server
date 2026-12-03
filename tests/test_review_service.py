from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4

from src.application.review.services import ReviewService
from src.domain.review.exceptions import ReviewNotFoundException
from src.domain.user.exceptions import NotAuthorizedUser


class ReviewServiceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.review_repository = AsyncMock()

        self.service = ReviewService(
            review_repository=self.review_repository,
            artist_repository=AsyncMock(),
            album_repository=AsyncMock(),
            track_repository=AsyncMock(),
            musicbrainz_client=AsyncMock(),
        )

        self.review_id = uuid4()
        self.owner_id = uuid4()
        self.other_user_id = uuid4()
        self.track_id = uuid4()

        self.review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )

    async def test_owner_can_update_review(self):
        updated_review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=3.5),
        )

        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = updated_review

        result = await self.service.update_review(
            review_id=self.review_id,
            current_user_id=self.owner_id,
            new_score_value=3.5,
            new_body="Updated review",
        )

        self.assertEqual(
            result,
            (updated_review, 4.5),
        )

        self.review_repository.update.assert_awaited_once_with(
            self.review_id,
            {
                "is_edited": True,
                "score": 3.5,
                "body": "Updated review",
            },
        )

    async def test_non_owner_cannot_update_review(self):
        self.review_repository.get_by_id.return_value = self.review

        with self.assertRaises(NotAuthorizedUser):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.other_user_id,
                new_score_value=3.5,
            )

        self.review_repository.update.assert_not_awaited()

    async def test_update_raises_not_found_when_review_disappears(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = None

        with self.assertRaises(ReviewNotFoundException):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
                new_score_value=3.5,
            )

    async def test_owner_can_delete_review(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.delete.return_value = True

        result = await self.service.delete_review(
            review_id=self.review_id,
            current_user_id=self.owner_id,
        )

        self.assertEqual(
            result,
            (self.review, 4.5),
        )

        self.review_repository.delete.assert_awaited_once_with(
            self.review_id,
        )

    async def test_non_owner_cannot_delete_review(self):
        self.review_repository.get_by_id.return_value = self.review

        with self.assertRaises(NotAuthorizedUser):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.other_user_id,
            )

        self.review_repository.delete.assert_not_awaited()

    async def test_delete_raises_not_found_when_no_row_was_deleted(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.delete.return_value = False

        with self.assertRaises(ReviewNotFoundException):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
            )