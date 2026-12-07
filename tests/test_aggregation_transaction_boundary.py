import unittest

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from src.application.aggregation.orchestrator import (
    AggregationOrchestrator,
)


class AggregationTransactionBoundaryTests(
    unittest.IsolatedAsyncioTestCase
):
    def make_orchestrator(
        self,
        *,
        track,
        album_track_result=None,
        album_track_error=None,
    ):
        track_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=track,
            ),
            update_aggregation=AsyncMock(
                return_value=track,
            ),
            get_by_album=AsyncMock(
                return_value=[],
            ),
        )

        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=album_track_result or [],
                side_effect=album_track_error,
            ),
        )

        album_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=None,
            ),
            get_by_artist=AsyncMock(
                return_value=[],
            ),
            update_aggregation=AsyncMock(),
        )

        artist_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=None,
            ),
            update_aggregation=AsyncMock(),
        )

        orchestrator = AggregationOrchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
        )

        return (
            orchestrator,
            track_repository,
            album_track_repository,
        )

    async def test_successful_aggregation_uses_injected_repositories(self):
        track_id = uuid4()

        track = SimpleNamespace(
            id=track_id,
            average_score=None,
            review_count=0,
        )

        (
            orchestrator,
            track_repository,
            album_track_repository,
        ) = self.make_orchestrator(
            track=track,
        )

        await orchestrator.run_aggregation_for_new_review(
            track_id,
            4.0,
        )

        track_repository.update_aggregation.assert_awaited_once_with(
            track_id,
            average_score=Decimal("4.0"),
            review_count=1,
        )

        album_track_repository.get_by_track.assert_awaited_once_with(
            track_id,
        )

    async def test_aggregation_propagates_cascade_failure(self):
        track_id = uuid4()

        track = SimpleNamespace(
            id=track_id,
            average_score=None,
            review_count=0,
        )

        (
            orchestrator,
            track_repository,
            album_track_repository,
        ) = self.make_orchestrator(
            track=track,
            album_track_error=RuntimeError(
                "Simulated aggregation failure"
            ),
        )

        with self.assertRaisesRegex(
            RuntimeError,
            "Simulated aggregation failure",
        ):
            await orchestrator.run_aggregation_for_new_review(
                track_id,
                4.0,
            )

        track_repository.update_aggregation.assert_awaited_once()

        album_track_repository.get_by_track.assert_awaited_once_with(
            track_id,
        )


if __name__ == "__main__":
    unittest.main()