import unittest
from typing import cast
from uuid import uuid4

from sqlalchemy import Table, UniqueConstraint

from src.domain.album_track.entity import AlbumTrack
from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.album_track.model import AlbumTrackModel


class AlbumTrackModelTests(unittest.TestCase):
    def test_album_track_table_exists(self):
        self.assertEqual(
            AlbumTrackModel.__tablename__,
            "album_tracks",
        )

    def test_album_track_has_album_and_track_foreign_keys(self):
        foreign_keys = {
            foreign_key.target_fullname: foreign_key
            for foreign_key in AlbumTrackModel.__table__.foreign_keys
        }

        self.assertIn("albums.id", foreign_keys)
        self.assertIn("tracks.id", foreign_keys)

        self.assertEqual(
            foreign_keys["albums.id"].ondelete,
            "CASCADE",
        )

        self.assertEqual(
            foreign_keys["tracks.id"].ondelete,
            "CASCADE",
        )

    def test_album_position_is_unique(self):
        table = cast(Table, AlbumTrackModel.__table__)

        constraints = {constraint.name: constraint for constraint in table.constraints}

        position_constraint = constraints["uq_album_track_album_position"]
        assert isinstance(position_constraint, UniqueConstraint)

        column_names = [column.name for column in position_constraint.columns]

        self.assertEqual(
            column_names,
            ["album_id", "position"],
        )

    def test_track_id_is_not_unique_within_an_album(self):
        table = cast(Table, AlbumTrackModel.__table__)

        unique_constraints = [
            constraint
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
        ]

        unique_column_sets = [
            tuple(column.name for column in constraint.columns)
            for constraint in unique_constraints
        ]

        self.assertNotIn(
            ("album_id", "track_id"),
            unique_column_sets,
        )

    def test_album_track_entity_accepts_valid_positions(self):
        association = AlbumTrack(
            album_id=uuid4(),
            track_id=uuid4(),
            position=5,
            medium_position=2,
            track_number="A2",
        )

        self.assertEqual(association.position, 5)
        self.assertEqual(association.medium_position, 2)
        self.assertEqual(association.track_number, "A2")

    def test_album_track_entity_defaults_medium_position(self):
        association = AlbumTrack(
            album_id=uuid4(),
            track_id=uuid4(),
            position=1,
        )

        self.assertEqual(association.medium_position, 1)
        self.assertIsNone(association.track_number)

    def test_album_track_rejects_invalid_positions(self):
        with self.assertRaises(ValueError):
            AlbumTrack(
                album_id=uuid4(),
                track_id=uuid4(),
                position=0,
            )

        with self.assertRaises(ValueError):
            AlbumTrack(
                album_id=uuid4(),
                track_id=uuid4(),
                position=1,
                medium_position=0,
            )

    def test_album_has_optional_release_mbid(self):
        self.assertIn(
            "release_mbid",
            AlbumModel.__table__.columns,
        )

        self.assertTrue(AlbumModel.__table__.columns["release_mbid"].nullable)


if __name__ == "__main__":
    unittest.main()
