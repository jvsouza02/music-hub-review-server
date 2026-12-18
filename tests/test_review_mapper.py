from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import cast
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from src.domain.music.value_objects.score import Score
from src.domain.review.entity import Review
from src.infrastructure.database.review.mapper import ReviewMapper
from src.infrastructure.database.review.model import ReviewModel


class ReviewMapperTests(TestCase):
    def setUp(self):
        self.review_id = uuid4()
        self.user_id = uuid4()
        self.track_id = uuid4()
        self.now = datetime.now(UTC)

    def make_review(self):
        return Review(
            id=self.review_id,
            user_id=self.user_id,
            track_id=self.track_id,
            score=Score(value=Decimal("4.5")),
            body="Excellent track.",
            is_active=True,
            is_edited=True,
            created_at=self.now,
            updated_at=self.now,
        )

    def test_to_entity_maps_model_and_converts_score(self):
        model = ReviewModel(
            id=self.review_id,
            user_id=self.user_id,
            track_id=self.track_id,
            score=Decimal("4.5"),
            body="Excellent track.",
            is_active=True,
            is_edited=True,
            created_at=self.now,
            updated_at=self.now,
        )

        review = ReviewMapper.to_entity(model)

        self.assertEqual(review.id, self.review_id)
        self.assertEqual(review.user_id, self.user_id)
        self.assertEqual(review.track_id, self.track_id)
        self.assertEqual(review.score.value, Decimal("4.5"))
        self.assertEqual(review.body, "Excellent track.")
        self.assertTrue(review.is_active)
        self.assertTrue(review.is_edited)
        self.assertEqual(review.created_at, self.now)
        self.assertEqual(review.updated_at, self.now)

    def test_to_model_uses_score_value_attribute(self):
        entity = self.make_review()

        model = ReviewMapper.to_model(entity)

        self.assertIsInstance(model, ReviewModel)
        self.assertEqual(model.id, self.review_id)
        self.assertEqual(model.user_id, self.user_id)
        self.assertEqual(model.track_id, self.track_id)
        self.assertEqual(model.score, Decimal("4.5"))
        self.assertEqual(model.body, "Excellent track.")
        self.assertTrue(model.is_active)
        self.assertTrue(model.is_edited)

    def test_to_model_reads_score_value_from_serialized_dictionary(self):
        payload = {
            "id": self.review_id,
            "user_id": self.user_id,
            "track_id": self.track_id,
            "score": {"value": Decimal("3.5")},
            "body": "Good track.",
            "is_active": True,
            "is_edited": False,
            "created_at": self.now,
            "updated_at": self.now,
        }

        entity_like = SimpleNamespace(
            score=object(),
            model_dump=Mock(return_value=payload),
        )

        model = ReviewMapper.to_model(cast(Review, entity_like))

        self.assertIsInstance(model, ReviewModel)
        self.assertEqual(model.score, Decimal("3.5"))
        self.assertEqual(model.body, "Good track.")

    def test_to_model_keeps_scalar_score_without_value_attribute(self):
        payload = {
            "id": self.review_id,
            "user_id": self.user_id,
            "track_id": self.track_id,
            "score": Decimal("2.5"),
            "body": "Decent track.",
            "is_active": True,
            "is_edited": False,
            "created_at": self.now,
            "updated_at": self.now,
        }

        entity_like = SimpleNamespace(
            score=object(),
            model_dump=Mock(return_value=payload),
        )

        model = ReviewMapper.to_model(cast(Review, entity_like))

        self.assertIsInstance(model, ReviewModel)
        self.assertEqual(model.score, Decimal("2.5"))
        self.assertEqual(model.body, "Decent track.")


if __name__ == "__main__":
    import unittest

    unittest.main()
