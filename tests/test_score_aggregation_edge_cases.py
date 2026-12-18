from decimal import Decimal
from unittest import TestCase

from src.application.review.score_aggregation_service import (
    AlbumScoreData,
    ScoreAggregationService,
    TrackScoreData,
)


class ScoreAggregationEdgeCaseTests(TestCase):
    def test_album_average_is_hidden_when_total_track_count_is_non_positive(self):
        result = ScoreAggregationService.calculate_album_average(
            tracks=[],
            total_tracks=0,
        )

        self.assertIsNone(result.average)
        self.assertEqual(result.reviewed_count, 0)
        self.assertEqual(result.total_count, 0)
        self.assertEqual(result.coverage, Decimal("0"))
        self.assertFalse(result.is_visible)

    def test_album_average_stays_none_when_visible_tracks_have_no_reviews(self):
        result = ScoreAggregationService.calculate_album_average(
            tracks=[TrackScoreData(score_sum=Decimal("0"), review_count=0)],
            total_tracks=2,
            min_coverage=Decimal("0.5"),
        )

        self.assertTrue(result.is_visible)
        self.assertEqual(result.coverage, Decimal("0.5"))
        self.assertIsNone(result.average)

    def test_artist_average_is_hidden_when_total_album_count_is_non_positive(self):
        result = ScoreAggregationService.calculate_artist_average(
            albums=[],
            total_albums=0,
        )

        self.assertIsNone(result.average)
        self.assertEqual(result.reviewed_count, 0)
        self.assertEqual(result.total_count, 0)
        self.assertEqual(result.coverage, Decimal("0"))
        self.assertFalse(result.is_visible)

    def test_artist_average_stays_none_when_visible_albums_have_no_reviewed_tracks(
        self,
    ):
        result = ScoreAggregationService.calculate_artist_average(
            albums=[
                AlbumScoreData(
                    average=Decimal("4.5"),
                    reviewed_tracks=0,
                )
            ],
            total_albums=2,
            min_coverage=Decimal("0.5"),
        )

        self.assertTrue(result.is_visible)
        self.assertEqual(result.coverage, Decimal("0.5"))
        self.assertIsNone(result.average)
