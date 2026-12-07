from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from src.application.review.services import ReviewService
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
)
from src.domain.review.exceptions import ReviewNotFoundException
from src.domain.user.exceptions import NotAuthorizedUser


class ReviewServiceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.review_repository = AsyncMock()
        self.track_repository = AsyncMock()
        self.album_service = Mock()
        self.musicbrainz_client = AsyncMock()

        self.album_service.get_album_by_release_group_mbid = (
            AsyncMock()
        )

        self.session = Mock()
        self.session.commit = AsyncMock()
        self.session.rollback = AsyncMock()

        self.aggregation_orchestrator = Mock()
        self.aggregation_orchestrator.run_aggregation_for_new_review = (
            AsyncMock()
        )
        self.aggregation_orchestrator.run_aggregation_for_updated_review = (
            AsyncMock()
        )
        self.aggregation_orchestrator.run_aggregation_for_deleted_review = (
            AsyncMock()
        )

        self.service = ReviewService(
            review_repository=self.review_repository,
            track_repository=self.track_repository,
            album_service=self.album_service,
            musicbrainz_client=self.musicbrainz_client,
            session=self.session,
            aggregation_orchestrator=self.aggregation_orchestrator,
        )

        self.review_id = uuid4()
        self.owner_id = uuid4()
        self.other_user_id = uuid4()
        self.track_id = uuid4()
        self.track_mbid = str(uuid4())

        self.review = SimpleNamespace(
            id=self.review_id,
            user_id=self.owner_id,
            track_id=self.track_id,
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
            "release-groups": (
                release_groups
                if release_groups is not None
                else []
            ),
        }

    async def test_owner_can_create_review_atomically(self):
        track = self.make_track()

        saved_review = SimpleNamespace(
            id=uuid4(),
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )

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

        self.track_repository.get_by_mbid.assert_awaited_once_with(
            self.track_mbid,
        )

        self.musicbrainz_client.get_recording.assert_not_awaited()
        self.review_repository.save.assert_awaited_once()

        self.aggregation_orchestrator.run_aggregation_for_new_review.assert_awaited_once_with(
            self.track_id,
            4.5,
        )

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_create_resolves_recording_through_album_service(self):
        track = self.make_track()
        release_group_mbid = str(uuid4())

        saved_review = SimpleNamespace(
            id=uuid4(),
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )

        self.track_repository.get_by_mbid.side_effect = [
            None,
            track,
        ]

        self.musicbrainz_client.get_recording.return_value = (
            self.make_recording_data([
                {
                    "id": release_group_mbid,
                    "primary-type": "Album",
                    "first-release-date": "2000-01-01",
                },
            ])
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
            release_group_mbid,
        )

        self.track_repository.get_by_mbid.assert_awaited()
        self.track_repository.save.assert_not_awaited()

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_create_saves_standalone_recording_without_album_group(
        self,
    ):
        track = self.make_track()

        saved_review = SimpleNamespace(
            id=uuid4(),
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=4.5),
        )

        self.track_repository.get_by_mbid.side_effect = [
            None,
            None,
        ]

        self.musicbrainz_client.get_recording.return_value = (
            self.make_recording_data()
        )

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

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_create_ignores_non_album_release_groups(self):
        track = self.make_track()

        self.track_repository.get_by_mbid.side_effect = [
            None,
            None,
        ]

        self.musicbrainz_client.get_recording.return_value = (
            self.make_recording_data([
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
            ])
        )

        self.track_repository.save.return_value = track

        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = SimpleNamespace(
            track_id=self.track_id,
        )

        await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body=None,
        )

        self.album_service.get_album_by_release_group_mbid.assert_not_awaited()
        self.track_repository.save.assert_awaited_once()

    async def test_create_falls_back_to_standalone_when_album_is_unavailable(
        self,
    ):
        track = self.make_track()
        release_group_mbid = str(uuid4())

        self.track_repository.get_by_mbid.side_effect = [
            None,
            None,
        ]

        self.musicbrainz_client.get_recording.return_value = (
            self.make_recording_data([
                {
                    "id": release_group_mbid,
                    "primary-type": "Album",
                    "first-release-date": "2000-01-01",
                },
            ])
        )

        self.album_service.get_album_by_release_group_mbid.side_effect = (
            AlbumMetadataUnavailableException(
                "No usable official release."
            )
        )

        self.track_repository.save.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None
        self.review_repository.save.return_value = SimpleNamespace(
            track_id=self.track_id,
        )

        await self.service.create_review(
            user_id=self.owner_id,
            track_mbid=self.track_mbid,
            score_value=4.5,
            body=None,
        )

        self.album_service.get_album_by_release_group_mbid.assert_awaited_once_with(
            release_group_mbid,
        )

        self.track_repository.save.assert_awaited_once()

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_create_rolls_back_when_aggregation_fails(self):
        track = self.make_track()

        self.track_repository.get_by_mbid.return_value = track
        self.review_repository.get_by_user_and_track.return_value = None

        self.review_repository.save.return_value = SimpleNamespace(
            track_id=self.track_id,
        )

        self.aggregation_orchestrator.run_aggregation_for_new_review.side_effect = (
            RuntimeError("Simulated aggregation failure")
        )

        with self.assertRaises(RuntimeError):
            await self.service.create_review(
                user_id=self.owner_id,
                track_mbid=self.track_mbid,
                score_value=4.5,
                body="Excellent track!",
            )

        self.review_repository.save.assert_awaited_once()

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()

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

        self.aggregation_orchestrator.run_aggregation_for_updated_review.assert_awaited_once_with(
            self.track_id,
            4.5,
            3.5,
        )

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_update_without_score_does_not_recalculate_aggregation(
        self,
    ):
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

        self.aggregation_orchestrator.run_aggregation_for_updated_review.assert_not_awaited()

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_non_owner_cannot_update_review(self):
        self.review_repository.get_by_id.return_value = self.review

        with self.assertRaises(NotAuthorizedUser):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.other_user_id,
                new_score_value=3.5,
            )

        self.review_repository.update.assert_not_awaited()

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()

    async def test_update_raises_not_found_when_review_disappears(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = None

        with self.assertRaises(ReviewNotFoundException):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
                new_score_value=3.5,
            )

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()

    async def test_update_rolls_back_when_aggregation_fails(self):
        updated_review = SimpleNamespace(
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=3.5),
        )

        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = updated_review

        self.aggregation_orchestrator.run_aggregation_for_updated_review.side_effect = (
            RuntimeError("Simulated aggregation failure")
        )

        with self.assertRaises(RuntimeError):
            await self.service.update_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
                new_score_value=3.5,
            )

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()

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

        self.aggregation_orchestrator.run_aggregation_for_deleted_review.assert_awaited_once_with(
            self.track_id,
            4.5,
        )

        self.session.commit.assert_awaited_once()
        self.session.rollback.assert_not_awaited()

    async def test_non_owner_cannot_delete_review(self):
        self.review_repository.get_by_id.return_value = self.review

        with self.assertRaises(NotAuthorizedUser):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.other_user_id,
            )

        self.review_repository.delete.assert_not_awaited()

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()

    async def test_delete_raises_not_found_when_no_row_was_deleted(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.delete.return_value = False

        with self.assertRaises(ReviewNotFoundException):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
            )

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()

    async def test_delete_rolls_back_when_aggregation_fails(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.delete.return_value = True

        self.aggregation_orchestrator.run_aggregation_for_deleted_review.side_effect = (
            RuntimeError("Simulated aggregation failure")
        )

        with self.assertRaises(RuntimeError):
            await self.service.delete_review(
                review_id=self.review_id,
                current_user_id=self.owner_id,
            )

        self.session.commit.assert_not_awaited()
        self.session.rollback.assert_awaited_once()


if __name__ == "__main__":
    import unittest

    unittest.main()