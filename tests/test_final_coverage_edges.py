import json
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import Request

from src.application.aggregation.orchestrator import AggregationOrchestrator
from src.application.album.services import AlbumService
from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.core.config import settings
from src.domain.album.repository import IAlbumRepository
from src.domain.album_track.repository import IAlbumTrackRepository
from src.domain.music.value_objects.score import Score
from src.domain.review.exceptions import ReviewPermissionDeniedException
from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository
from src.main import global_exception_handler, health_check
from src.presentation.api.v1.review.schema import ReviewResponse


class AggregationOrchestratorFinalEdgeTests(unittest.IsolatedAsyncioTestCase):
    def make_orchestrator(
        self,
        *,
        track_associations,
        albums,
        album_associations,
        score_summaries,
    ):
        self.track_repository = SimpleNamespace(update_aggregation=AsyncMock())
        self.album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(return_value=track_associations),
            get_by_albums=AsyncMock(return_value=album_associations),
        )
        self.album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=albums),
            get_by_artist_ids=AsyncMock(return_value=[]),
            update_aggregation=AsyncMock(),
        )
        self.artist_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[]),
            update_aggregation=AsyncMock(),
        )
        self.review_repository = SimpleNamespace(
            get_score_summaries_by_track_ids=AsyncMock(return_value=score_summaries),
        )
        return AggregationOrchestrator(
            track_repository=self.track_repository,
            album_track_repository=self.album_track_repository,
            album_repository=self.album_repository,
            artist_repository=self.artist_repository,
            review_repository=self.review_repository,
        )

    async def test_missing_album_is_skipped_and_aggregation_stops_without_artist(self):
        track_id = uuid4()
        missing_album_id = uuid4()
        association = SimpleNamespace(
            album_id=missing_album_id,
            track_id=track_id,
        )
        orchestrator = self.make_orchestrator(
            track_associations=[association],
            albums=[],
            album_associations=[],
            score_summaries={},
        )

        await orchestrator.run_aggregation_for_new_review(track_id)

        self.track_repository.update_aggregation.assert_awaited_once_with(
            track_id,
            average_score=None,
            review_count=0,
        )
        self.artist_repository.get_by_ids.assert_not_awaited()
        self.artist_repository.update_aggregation.assert_not_awaited()

    async def test_track_without_valid_reviews_is_excluded_from_album_average(self):
        track_id = uuid4()
        album_id = uuid4()
        artist_id = uuid4()
        association = SimpleNamespace(album_id=album_id, track_id=track_id)
        album = SimpleNamespace(
            id=album_id,
            artist_id=artist_id,
            total_tracks=1,
            average_score=None,
            review_count=0,
        )
        orchestrator = self.make_orchestrator(
            track_associations=[association],
            albums=[album],
            album_associations=[association],
            score_summaries={track_id: (Decimal("0"), 0)},
        )

        await orchestrator.run_aggregation_for_new_review(track_id)

        self.track_repository.update_aggregation.assert_awaited_once_with(
            track_id,
            average_score=None,
            review_count=0,
        )
        self.album_repository.update_aggregation.assert_not_awaited()


class AlbumServiceFinalEdgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_malformed_artist_credit_keeps_result_without_exact_match(self):
        album_repository = AsyncMock()
        album_repository.get_by_mbids.return_value = []
        musicbrainz_client = AsyncMock()
        musicbrainz_client.search.return_value = [
            {
                "id": str(uuid4()),
                "title": "Different Album",
                "primary-type": "Album",
                "artist-credit": [{"name": None, "artist": "malformed-artist"}],
            }
        ]

        service = AlbumService(
            album_repository=cast(IAlbumRepository, album_repository),
            musicbrainz_client=cast(IMusicBrainzClient, musicbrainz_client),
            artist_service=cast(ArtistService, AsyncMock(spec=ArtistService)),
            track_repository=cast(ITrackRepository, AsyncMock()),
            album_track_repository=cast(IAlbumTrackRepository, AsyncMock()),
        )

        results = await service.search_albums("Unrelated Query")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Different Album")
        self.assertIsNone(results[0]["artist_name"])
        self.assertIsNone(results[0]["artist_mbid"])


class MainModuleFinalEdgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_global_exception_handler_returns_status_and_message(self):
        exception = ReviewPermissionDeniedException("Review belongs to another user")
        response = await global_exception_handler(cast(Request, object()), exception)

        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(
            json.loads(bytes(response.body)),
            {"detail": "Review belongs to another user"},
        )

    def test_health_check_returns_healthy_status_and_version(self):
        result = health_check()

        self.assertEqual(result["status"], "healthy")
        self.assertEqual(result["version"], settings.VERSION)
        self.assertIn("message", result)


class TrackStalenessFinalEdgeTests(unittest.TestCase):
    def test_track_with_expired_metadata_is_stale(self):
        track = Track(
            mbid=str(uuid4()),
            title="Faint",
            metadata_updated_at=datetime.now(UTC) - timedelta(days=31),
        )

        self.assertTrue(track.is_stale())

    def test_track_with_recent_metadata_is_not_stale(self):
        track = Track(
            mbid=str(uuid4()),
            title="Faint",
            metadata_updated_at=datetime.now(UTC),
        )

        self.assertFalse(track.is_stale())


class ScoreAndReviewSchemaFinalEdgeTests(unittest.TestCase):
    def test_score_string_representation_uses_decimal_value(self):
        score = Score(value=Decimal("4.5"))

        self.assertEqual(str(score), "4.5")

    def test_review_response_extracts_value_object_score(self):
        response = ReviewResponse(
            id=uuid4(),
            user_id=uuid4(),
            track_id=uuid4(),
            score=cast(Any, Score(value=Decimal("4.5"))),
            body=None,
            created_at=None,
            updated_at=None,
        )

        self.assertEqual(response.score, 4.5)

    def test_review_permission_exception_exposes_forbidden_status(self):
        exception = ReviewPermissionDeniedException()

        self.assertEqual(exception.status_code, HTTPStatus.FORBIDDEN)
        self.assertEqual(exception.message, "Permission denied")
