from decimal import Decimal
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, call
from uuid import uuid4

from src.application.review.services import ReviewService
from src.domain.album.exceptions import AlbumMetadataUnavailableException
from src.domain.review.exceptions import (
    ReviewAlreadyExistsException,
    ReviewNotFoundException,
)
from src.domain.user.exceptions import NotAuthorizedUser


class ReviewServiceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.review_repository = AsyncMock()
        self.track_repository = AsyncMock()
        self.album_service = Mock()
        self.album_service.get_album_by_release_group_mbid = AsyncMock()
        self.musicbrainz_client = AsyncMock()

        self.aggregation_orchestrator = Mock()
        self.aggregation_orchestrator.lock_scope_for_track = AsyncMock()
        self.run_new_aggregation = AsyncMock()
        self.run_updated_aggregation = AsyncMock()
        self.run_deleted_aggregation = AsyncMock()
        self.aggregation_orchestrator.run_aggregation_for_new_review = (
            self.run_new_aggregation
        )
        self.aggregation_orchestrator.run_aggregation_for_updated_review = (
            self.run_updated_aggregation
        )
        self.aggregation_orchestrator.run_aggregation_for_deleted_review = (
            self.run_deleted_aggregation
        )

        self.service = ReviewService(
            review_repository=self.review_repository,
            track_repository=self.track_repository,
            album_service=self.album_service,
            musicbrainz_client=self.musicbrainz_client,
            aggregation_orchestrator=self.aggregation_orchestrator,
        )

        self.review_id = uuid4()
        self.owner_id = uuid4()
        self.other_user_id = uuid4()
        self.track_id = uuid4()
        self.track_mbid = str(uuid4())
        self.review = self.make_review()

    def make_review(self):
        return SimpleNamespace(
            id=getattr(self, "review_id", uuid4()),
            user_id=getattr(self, "owner_id", uuid4()),
            track_id=getattr(self, "track_id", uuid4()),
            score=SimpleNamespace(value=4.5),
        )

    def make_track(self):
        return SimpleNamespace(
            id=self.track_id,
            mbid=self.track_mbid,
            title="Test Recording",
            duration_ms=180000,
            average_score=None,
            review_count=0,
        )

    def make_recording_data(self, release_groups=None):
        return {
            "id": self.track_mbid,
            "title": "Test Recording",
            "length": 180000,
            "release-groups": release_groups if release_groups is not None else [],
        }

    def make_saved_review(self):
        return SimpleNamespace(
            id=uuid4(),
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )

    async def test_get_recent_reviews_delegates_pagination_to_repository(self):
        expected_reviews = [Mock()]
        self.review_repository.get_recent.return_value = expected_reviews

        result = await self.service.get_recent_reviews(limit=6, offset=12)

        self.assertIs(result, expected_reviews)
        self.review_repository.get_recent.assert_awaited_once_with(
            limit=6,
            offset=12,
        )

    async def test_owner_can_create_review_and_recalculate_aggregation(self):
        track = self.make_track()
        saved_review = self.make_saved_review()
        self.track_repository.get_by_mbid.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = saved_review

        result = await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body="Excellent track!",
        )

        self.assertIs(result, saved_review)
        self.track_repository.get_by_mbid.assert_awaited_once_with(self.track_mbid)
        self.musicbrainz_client.get_recording.assert_not_awaited()
        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.save.assert_awaited_once()
        self.run_new_aggregation.assert_awaited_once_with(self.track_id)

    async def test_create_rejects_duplicate_review_for_same_user_and_track(self):
        track = self.make_track()
        self.track_repository.get_by_mbid.return_value = track
        self.review_repository.get_by_user_and_track.return_value = self.review

        with self.assertRaises(ReviewAlreadyExistsException):
            await self.service.create_review(
                user_id=self.owner_id,
                track_mbid=self.track_mbid,
                score_value=4.5,
                body="Duplicate review",
            )

        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.save.assert_not_awaited()
        self.run_new_aggregation.assert_not_awaited()

    async def test_create_resolves_recording_through_album_service(self):
        track = self.make_track()
        release_group_mbid = str(uuid4())
        saved_review = self.make_saved_review()
        self.track_repository.get_by_mbid.side_effect = [None, track]
        self.musicbrainz_client.get_recording.return_value = self.make_recording_data(
            [
                {
                    "id": release_group_mbid,
                    "primary-type": "Album",
                    "first-release-date": "2000-01-01",
                },
            ]
        )
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = saved_review

        result = await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body="Excellent track!",
        )

        self.assertIs(result, saved_review)
        self.musicbrainz_client.get_recording.assert_awaited_once_with(
            self.track_mbid,
            inc="releases release-groups",
        )
        self.album_service.get_album_by_release_group_mbid.assert_awaited_once_with(
            release_group_mbid
        )
        self.track_repository.get_by_mbid.assert_has_awaits(
            [
                call(self.track_mbid),
                call(self.track_mbid),
            ]
        )
        self.track_repository.save.assert_not_awaited()

    async def test_create_saves_standalone_recording_without_album_group(self):
        track = self.make_track()
        saved_review = self.make_saved_review()
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = self.make_recording_data()
        self.track_repository.save.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = saved_review

        result = await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body="Excellent track!",
        )

        self.assertIs(result, saved_review)
        self.album_service.get_album_by_release_group_mbid.assert_not_awaited()
        self.track_repository.save.assert_awaited_once()
        saved_track = self.track_repository.save.await_args.args[0]
        self.assertEqual(saved_track.mbid, self.track_mbid)
        self.assertEqual(saved_track.title, "Test Recording")
        self.assertEqual(saved_track.duration_ms, 180000)
        self.assertIsNone(saved_track.album_id)
        self.assertIsNone(saved_track.position)

    async def test_create_ignores_non_album_release_groups(self):
        track = self.make_track()
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = self.make_recording_data(
            [
                {
                    "id": str(uuid4()),
                    "primary-type": "Single",
                    "first-release-date": "2000",
                },
                {
                    "id": str(uuid4()),
                    "primary-type": "EP",
                    "first-release-date": "2001",
                },
            ]
        )
        self.track_repository.save.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = self.make_saved_review()

        await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body=None,
        )

        self.album_service.get_album_by_release_group_mbid.assert_not_awaited()
        self.track_repository.save.assert_awaited_once()

    async def test_create_falls_back_to_standalone_when_album_is_unavailable(self):
        track = self.make_track()
        release_group_mbid = str(uuid4())
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = self.make_recording_data(
            [
                {
                    "id": release_group_mbid,
                    "primary-type": "Album",
                    "first-release-date": "2000-01-01",
                },
            ]
        )
        self.album_service.get_album_by_release_group_mbid.side_effect = (
            AlbumMetadataUnavailableException("No usable official release.")
        )
        self.track_repository.save.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = self.make_saved_review()

        await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body=None,
        )

        self.album_service.get_album_by_release_group_mbid.assert_awaited_once_with(
            release_group_mbid
        )
        self.track_repository.save.assert_awaited_once()

    async def test_create_propagates_aggregation_failure(self):
        track = self.make_track()
        self.track_repository.get_by_mbid.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = self.make_saved_review()
        self.run_new_aggregation.side_effect = RuntimeError(
            "Simulated aggregation failure"
        )

        with self.assertRaisesRegex(RuntimeError, "Simulated aggregation failure"):
            await self.service.create_review(
                user_id=self.owner_id,
                track_mbid=self.track_mbid,
                score_value=4.5,
                body="Excellent track!",
            )

        self.review_repository.save.assert_awaited_once()
        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )

    async def test_owner_can_update_review_score(self):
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

        self.assertEqual(result, (updated_review, 4.5))
        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.update.assert_awaited_once_with(
            self.review_id,
            {"is_edited": True, "score": Decimal("3.5"), "body": "Updated review"},
        )
        self.run_updated_aggregation.assert_awaited_once_with(self.track_id)

    async def test_update_without_score_does_not_lock_or_recalculate(self):
        updated_review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = updated_review

        await self.service.update_review(
            review_id=self.review_id,
            current_user_id=self.owner_id,
            new_body="Updated body",
        )

        self.aggregation_orchestrator.lock_scope_for_track.assert_not_awaited()
        self.run_updated_aggregation.assert_not_awaited()

    async def test_update_with_unchanged_score_does_not_recalculate(self):
        updated_review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = updated_review

        await self.service.update_review(
            review_id=self.review_id,
            current_user_id=self.owner_id,
            new_score_value=4.5,
        )

        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.run_updated_aggregation.assert_not_awaited()

    async def test_non_owner_cannot_update_review(self):
        self.review_repository.get_by_id.return_value = self.review

        with self.assertRaises(NotAuthorizedUser):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.other_user_id,
                new_score_value=3.5,
            )

        self.review_repository.update.assert_not_awaited()
        self.aggregation_orchestrator.lock_scope_for_track.assert_not_awaited()

    async def test_update_raises_not_found_when_review_disappears_after_lock(self):
        self.review_repository.get_by_id.side_effect = [self.review, None]

        with self.assertRaises(ReviewNotFoundException):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
                new_score_value=3.5,
            )

        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.update.assert_not_awaited()

    async def test_update_propagates_aggregation_failure(self):
        updated_review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=3.5),
        )
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = updated_review
        self.run_updated_aggregation.side_effect = RuntimeError(
            "Simulated aggregation failure"
        )

        with self.assertRaisesRegex(RuntimeError, "Simulated aggregation failure"):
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

        self.assertEqual(result, (self.review, 4.5))
        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.delete.assert_awaited_once_with(self.review_id)
        self.run_deleted_aggregation.assert_awaited_once_with(self.track_id)

    async def test_non_owner_cannot_delete_review(self):
        self.review_repository.get_by_id.return_value = self.review

        with self.assertRaises(NotAuthorizedUser):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.other_user_id,
            )

        self.review_repository.delete.assert_not_awaited()
        self.aggregation_orchestrator.lock_scope_for_track.assert_not_awaited()

    async def test_delete_raises_not_found_when_repository_did_not_delete_row(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.delete.return_value = False

        with self.assertRaises(ReviewNotFoundException):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
            )

        self.review_repository.delete.assert_awaited_once_with(self.review_id)
        self.run_deleted_aggregation.assert_not_awaited()

    async def test_delete_propagates_aggregation_failure(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.delete.return_value = True
        self.run_deleted_aggregation.side_effect = RuntimeError(
            "Simulated aggregation failure"
        )

        with self.assertRaisesRegex(RuntimeError, "Simulated aggregation failure"):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
            )

        self.review_repository.delete.assert_awaited_once_with(self.review_id)

    async def test_get_review_by_user_and_track_delegates_to_repository(self):
        self.review_repository.get_by_user_and_track.return_value = self.review

        result = await self.service.get_review_by_user_and_track(
            self.owner_id,
            self.track_id,
        )

        self.assertIs(result, self.review)
        self.review_repository.get_by_user_and_track.assert_awaited_once_with(
            self.owner_id,
            self.track_id,
        )

    async def test_update_can_explicitly_clear_review_body(self):
        updated_review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
            body=None,
        )
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = updated_review

        result = await self.service.update_review(
            review_id=self.review_id,
            current_user_id=self.owner_id,
            new_body=None,
            update_body=True,
        )

        self.assertEqual(result, (updated_review, 4.5))
        self.review_repository.update.assert_awaited_once_with(
            self.review_id,
            {"is_edited": True, "body": None},
        )
        self.aggregation_orchestrator.lock_scope_for_track.assert_not_awaited()
        self.run_updated_aggregation.assert_not_awaited()


if __name__ == "__main__":
    import unittest

    unittest.main()
