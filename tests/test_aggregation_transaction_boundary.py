import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from src.application.aggregation.orchestrator import AggregationOrchestrator


class AggregationTransactionBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def make_orchestrator(self, *, track_id, associations=None, aggregation_error=None):
        track_repository = SimpleNamespace(
            update_aggregation=AsyncMock(),
        )
        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=associations or [],
                side_effect=aggregation_error,
            ),
            get_by_albums=AsyncMock(return_value=[]),
        )
        album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[]),
            get_by_artist_ids=AsyncMock(return_value=[]),
            update_aggregation=AsyncMock(),
        )
        artist_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[]),
            update_aggregation=AsyncMock(),
        )
        review_repository = SimpleNamespace(
            get_score_summaries_by_track_ids=AsyncMock(
                return_value={track_id: (Decimal("12.0"), 3)},
            ),
        )

        orchestrator = AggregationOrchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
            review_repository=review_repository,
        )
        return (
            orchestrator,
            track_repository,
            album_track_repository,
            album_repository,
            artist_repository,
            review_repository,
        )

    async def test_successful_aggregation_uses_injected_repositories(self):
        track_id = uuid4()
        (
            orchestrator,
            track_repository,
            album_track_repository,
            album_repository,
            _artist_repository,
            review_repository,
        ) = self.make_orchestrator(track_id=track_id)

        await orchestrator.run_aggregation_for_new_review(track_id)

        track_repository.update_aggregation.assert_awaited_once_with(
            track_id,
            average_score=Decimal("4.0"),
            review_count=3,
        )
        album_track_repository.get_by_track.assert_awaited_once_with(track_id)
        review_repository.get_score_summaries_by_track_ids.assert_awaited_once_with(
            [track_id]
        )
        album_repository.get_by_ids.assert_awaited_once_with([])
        album_repository.get_by_artist_ids.assert_not_awaited()

    async def test_aggregation_propagates_failure_before_updating_track(self):
        track_id = uuid4()
        failure = RuntimeError("Simulated aggregation failure")
        (
            orchestrator,
            track_repository,
            album_track_repository,
            _album_repository,
            _artist_repository,
            review_repository,
        ) = self.make_orchestrator(
            track_id=track_id,
            aggregation_error=failure,
        )

        with self.assertRaisesRegex(RuntimeError, "Simulated aggregation failure"):
            await orchestrator.run_aggregation_for_new_review(track_id)

        album_track_repository.get_by_track.assert_awaited_once_with(track_id)
        track_repository.update_aggregation.assert_not_awaited()
        review_repository.get_score_summaries_by_track_ids.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
