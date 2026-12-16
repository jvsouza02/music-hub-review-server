from decimal import Decimal
from unittest import TestCase

from pydantic import ValidationError

from src.domain.music.exceptions import InvalidScoreException
from src.domain.music.value_objects.score import Score
from src.presentation.api.v1.review.schema import (
    ReviewCreateRequest,
    ReviewUpdateRequest,
)


class ScoreTests(TestCase):
    def test_accepts_zero(self):
        score = Score(value=Decimal("0.0"))

        self.assertEqual(score.value, Decimal("0.0"))

    def test_accepts_maximum_score(self):
        score = Score(value=Decimal("5.0"))

        self.assertEqual(score.value, Decimal("5.0"))

    def test_accepts_half_point_increments(self):
        for value in (
            "0.5",
            "1.0",
            "1.5",
            "2.0",
            "2.5",
            "3.0",
            "3.5",
            "4.0",
            "4.5",
        ):
            with self.subTest(value=value):
                score = Score(value=Decimal(value))
                self.assertEqual(score.value, Decimal(value))

    def test_rejects_scores_outside_range(self):
        for value in (
            Decimal("-0.5"),
            Decimal("5.5"),
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    Score(value=value)

    def test_rejects_invalid_increments(self):
        with self.assertRaises(InvalidScoreException):
            Score(value=Decimal("1.25"))


class ReviewScoreSchemaTests(TestCase):
    TRACK_MBID = "5fc127b1-7033-462a-aacd-b76cc3f3a6f3"

    def test_create_request_rejects_non_uuid_track_identifier(self):
        with self.assertRaises(ValidationError):
            ReviewCreateRequest(
                track_mbid="not-a-uuid",
                score=4.0,
            )

    def test_create_request_accepts_zero(self):
        request = ReviewCreateRequest(
            track_mbid=self.TRACK_MBID,
            score=0.0,
        )

        self.assertEqual(request.score, 0.0)

    def test_update_request_accepts_zero(self):
        request = ReviewUpdateRequest(
            new_score_value=0.0,
        )

        self.assertEqual(request.new_score_value, 0.0)

    def test_create_request_rejects_invalid_scores(self):
        for value in (-0.5, 5.5, 1.25):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    ReviewCreateRequest(
                        track_mbid=self.TRACK_MBID,
                        score=value,
                    )

    def test_update_request_rejects_invalid_scores(self):
        for value in (-0.5, 5.5, 1.25):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    ReviewUpdateRequest(
                        new_score_value=value,
                    )

    def test_update_request_rejects_empty_payload(self):
        with self.assertRaises(ValidationError):
            ReviewUpdateRequest()

    def test_update_request_rejects_explicit_null_score(self):
        with self.assertRaises(ValidationError):
            ReviewUpdateRequest(new_score_value=None)

    def test_update_request_accepts_explicit_null_body(self):
        request = ReviewUpdateRequest(new_body=None)

        self.assertIn("new_body", request.model_fields_set)
        self.assertIsNone(request.new_body)
