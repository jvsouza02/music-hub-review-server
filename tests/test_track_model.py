import unittest
from typing import cast
from uuid import uuid4

from sqlalchemy import Table, UniqueConstraint

from src.domain.track.entity import Track
from src.infrastructure.database.track.model import TrackModel


class TrackModelTests(unittest.TestCase):
    def test_track_can_exist_without_album_association(self):
        track = Track(
            mbid=str(uuid4()),
            title="Faint",
        )

        self.assertIsNone(track.album_id)
        self.assertIsNone(track.position)

    def test_track_accepts_transitional_album_context(self):
        album_id = uuid4()

        track = Track(
            mbid=str(uuid4()),
            title="Faint",
            album_id=album_id,
            position=4,
        )

        self.assertEqual(track.album_id, album_id)
        self.assertEqual(track.position, 4)

    def test_legacy_album_columns_are_nullable(self):
        self.assertTrue(TrackModel.__table__.columns["album_id"].nullable)
        self.assertTrue(TrackModel.__table__.columns["position"].nullable)

    def test_track_model_has_no_album_position_unique_constraint(self):
        table = cast(Table, TrackModel.__table__)

        constraints = [
            set(constraint.columns.keys())
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        ]

        self.assertNotIn(
            {"album_id", "position"},
            constraints,
        )


if __name__ == "__main__":
    unittest.main()
