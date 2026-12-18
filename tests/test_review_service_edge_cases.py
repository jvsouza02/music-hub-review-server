from decimal import Decimal
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, call
from uuid import uuid4

from src.application.review.services import ReviewService
from src.domain.album.exceptions import AlbumMetadataUnavailableException
from src.domain.review.exceptions import ReviewNotFoundException
from src.domain.track.exceptions import TrackNotFoundException
from src.domain.user.exceptions import NotAuthorizedUser


class ReviewServiceEdgeCaseTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.review_repository = AsyncMock()
        self.track_repository = AsyncMock()
        self.album_service = Mock()
        self.album_service.get_album_by_release_group_mbid = AsyncMock()
        self.musicbrainz_client = AsyncMock()

        self.aggregation_orchestrator = Mock()
        self.aggregation_orchestrator.lock_scope_for_track = AsyncMock()
        self.aggregation_orchestrator.run_aggregation_for_new_review = AsyncMock()
        self.aggregation_orchestrator.run_aggregation_for_updated_review = AsyncMock()
        self.aggregation_orchestrator.run_aggregation_for_deleted_review = AsyncMock()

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
        self.review = SimpleNamespace(
            id=self.review_id,
            user_id=self.owner_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=Decimal("4.5")),
        )

    def make_recording_data(self, release_groups=None, length=180000):
        return {
            "id": self.track_mbid,
            "title": "Test Recording",
            "length": length,
            "release-groups": [] if release_groups is None else release_groups,
        }

    async def test_get_or_create_track_rejects_invalid_requested_mbid(self):
        with self.assertRaises(TrackNotFoundException):
            await self.service._get_or_create_track("not-a-uuid")

        self.track_repository.get_by_mbid.assert_not_awaited()
        self.musicbrainz_client.get_recording.assert_not_awaited()

    async def test_get_or_create_track_rejects_non_dict_musicbrainz_response(self):
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = ["malformed"]

        with self.assertRaises(TrackNotFoundException):
            await self.service._get_or_create_track(self.track_mbid)

        self.musicbrainz_client.get_recording.assert_awaited_once_with(
            self.track_mbid,
            inc="releases release-groups",
        )
        self.track_repository.save.assert_not_awaited()

    async def test_get_or_create_track_rejects_invalid_mbid_in_musicbrainz_response(
        self,
    ):
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = {
            "id": "not-a-uuid",
            "title": "Test Recording",
        }

        with self.assertRaises(TrackNotFoundException):
            await self.service._get_or_create_track(self.track_mbid)

        self.track_repository.save.assert_not_awaited()

    async def test_get_or_create_track_rejects_different_mbid_in_musicbrainz_response(
        self,
    ):
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = {
            "id": str(uuid4()),
            "title": "Test Recording",
        }

        with self.assertRaises(TrackNotFoundException):
            await self.service._get_or_create_track(self.track_mbid)

        self.track_repository.save.assert_not_awaited()

    async def test_get_or_create_track_rejects_blank_recording_title(self):
        self.track_repository.get_by_mbid.return_value = None
        self.musicbrainz_client.get_recording.return_value = {
            "id": self.track_mbid,
            "title": "   ",
        }

        with self.assertRaises(TrackNotFoundException):
            await self.service._get_or_create_track(self.track_mbid)

        self.track_repository.save.assert_not_awaited()

    def test_release_group_candidates_filter_invalid_entries_deduplicate_and_sort(self):
        earliest_mbid = str(uuid4())
        later_mbid = str(uuid4())
        malformed_type_mbid = str(uuid4())
        candidates = ReviewService._get_album_release_group_candidates(
            {
                "release-groups": [
                    None,
                    {"id": malformed_type_mbid, "primary-type": "Single"},
                    {"id": malformed_type_mbid, "primary-type": 7},
                    {"id": "invalid-mbid", "primary-type": "Album"},
                    {
                        "id": later_mbid,
                        "primary-type": "album",
                        "first-release-date": "2001-01-01",
                    },
                    {
                        "id": later_mbid,
                        "primary-type": "Album",
                        "first-release-date": "1990-01-01",
                    },
                    {
                        "id": earliest_mbid,
                        "primary-type": "Album",
                        "first-release-date": None,
                    },
                ]
            }
        )

        self.assertEqual(candidates, [later_mbid, earliest_mbid])

    def test_release_group_candidates_returns_empty_for_non_list_value(self):
        self.assertEqual(
            ReviewService._get_album_release_group_candidates(
                {"release-groups": "not-a-list"}
            ),
            [],
        )

    async def test_get_or_create_track_discards_invalid_durations(self):
        invalid_durations = (True, -1, "180000")

        for duration in invalid_durations:
            with self.subTest(duration=duration):
                self.track_repository.get_by_mbid.reset_mock()
                self.track_repository.save.reset_mock()
                self.musicbrainz_client.get_recording.reset_mock()
                self.track_repository.get_by_mbid.return_value = None
                persisted_track = SimpleNamespace(id=self.track_id)
                self.track_repository.save.return_value = persisted_track
                self.musicbrainz_client.get_recording.return_value = (
                    self.make_recording_data(
                        release_groups="not-a-list",
                        length=duration,
                    )
                )

                result = await self.service._get_or_create_track(self.track_mbid)

                self.assertIs(result, persisted_track)
                saved_track = self.track_repository.save.await_args.args[0]
                self.assertIsNone(saved_track.duration_ms)
                self.assertEqual(saved_track.title, "Test Recording")

    async def test_get_or_create_track_continues_after_album_resolution_has_no_track(
        self,
    ):
        first_release_group = str(uuid4())
        second_release_group = str(uuid4())
        self.track_repository.get_by_mbid.return_value = None
        self.track_repository.save.return_value = SimpleNamespace(id=self.track_id)
        self.musicbrainz_client.get_recording.return_value = self.make_recording_data(
            release_groups=[
                {
                    "id": first_release_group,
                    "primary-type": "Album",
                    "first-release-date": "2000-01-01",
                },
                {
                    "id": second_release_group,
                    "primary-type": "Album",
                    "first-release-date": "2001-01-01",
                },
            ]
        )
        self.album_service.get_album_by_release_group_mbid.side_effect = [
            None,
            AlbumMetadataUnavailableException("No usable release."),
        ]

        await self.service._get_or_create_track(self.track_mbid)

        self.album_service.get_album_by_release_group_mbid.assert_has_awaits(
            [
                call(first_release_group),
                call(second_release_group),
            ]
        )
        self.track_repository.get_by_mbid.assert_awaited_with(self.track_mbid)
        self.assertEqual(self.track_repository.get_by_mbid.await_count, 2)
        self.track_repository.save.assert_awaited_once()

    async def test_get_review_by_id_returns_repository_review(self):
        self.review_repository.get_by_id.return_value = self.review

        result = await self.service.get_review_by_id(self.review_id)

        self.assertIs(result, self.review)
        self.review_repository.get_by_id.assert_awaited_once_with(self.review_id)

    async def test_get_review_by_id_raises_when_review_is_missing(self):
        self.review_repository.get_by_id.return_value = None

        with self.assertRaises(ReviewNotFoundException):
            await self.service.get_review_by_id(self.review_id)

    async def test_user_track_and_album_review_queries_delegate_to_repository(self):
        by_user = [SimpleNamespace(id=uuid4())]
        by_track = [SimpleNamespace(id=uuid4())]
        by_album = [SimpleNamespace(id=uuid4())]
        self.review_repository.get_by_user.return_value = by_user
        self.review_repository.get_by_track.return_value = by_track
        self.review_repository.get_by_album.return_value = by_album
        album_id = uuid4()

        self.assertIs(
            await self.service.get_review_by_user(self.owner_id, 10, 20),
            by_user,
        )
        self.assertIs(
            await self.service.get_review_by_track(self.track_id, 11, 21),
            by_track,
        )
        self.assertIs(
            await self.service.get_review_by_album(album_id, 12, 22),
            by_album,
        )

        self.review_repository.get_by_user.assert_awaited_once_with(
            self.owner_id, 10, 20
        )
        self.review_repository.get_by_track.assert_awaited_once_with(
            self.track_id, 11, 21
        )
        self.review_repository.get_by_album.assert_awaited_once_with(album_id, 12, 22)

    async def test_update_review_raises_when_review_is_missing_before_lock(self):
        self.review_repository.get_by_id.return_value = None

        with self.assertRaises(ReviewNotFoundException):
            await self.service.update_review(
                self.review_id,
                self.owner_id,
                new_score_value=3.5,
            )

        self.aggregation_orchestrator.lock_scope_for_track.assert_not_awaited()
        self.review_repository.update.assert_not_awaited()

    async def test_update_review_rechecks_ownership_after_lock(self):
        changed_owner_review = SimpleNamespace(
            user_id=self.other_user_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=Decimal("4.5")),
        )
        self.review_repository.get_by_id.side_effect = [
            self.review,
            changed_owner_review,
        ]

        with self.assertRaises(NotAuthorizedUser):
            await self.service.update_review(
                self.review_id,
                self.owner_id,
                new_score_value=3.5,
            )

        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.update.assert_not_awaited()

    async def test_update_review_raises_when_repository_update_returns_none(self):
        self.review_repository.get_by_id.return_value = self.review
        self.review_repository.update.return_value = None

        with self.assertRaises(ReviewNotFoundException):
            await self.service.update_review(
                self.review_id,
                self.owner_id,
            )

        self.review_repository.update.assert_awaited_once_with(
            self.review_id,
            {"is_edited": True},
        )

    async def test_delete_review_raises_when_review_is_missing_before_lock(self):
        self.review_repository.get_by_id.return_value = None

        with self.assertRaises(ReviewNotFoundException):
            await self.service.delete_review(self.review_id, self.owner_id)

        self.aggregation_orchestrator.lock_scope_for_track.assert_not_awaited()
        self.review_repository.delete.assert_not_awaited()

    async def test_delete_review_raises_when_review_disappears_after_lock(self):
        self.review_repository.get_by_id.side_effect = [self.review, None]

        with self.assertRaises(ReviewNotFoundException):
            await self.service.delete_review(self.review_id, self.owner_id)

        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.delete.assert_not_awaited()

    async def test_delete_review_rechecks_ownership_after_lock(self):
        changed_owner_review = SimpleNamespace(
            user_id=self.other_user_id,
            track_id=self.track_id,
            score=SimpleNamespace(value=Decimal("4.5")),
        )
        self.review_repository.get_by_id.side_effect = [
            self.review,
            changed_owner_review,
        ]

        with self.assertRaises(NotAuthorizedUser):
            await self.service.delete_review(self.review_id, self.owner_id)

        self.aggregation_orchestrator.lock_scope_for_track.assert_awaited_once_with(
            self.track_id
        )
        self.review_repository.delete.assert_not_awaited()
