from datetime import UTC, datetime
from decimal import Decimal
from unittest import TestCase
from uuid import uuid4

from src.domain.album.entity import Album
from src.domain.artist.entity import Artist
from src.domain.track.entity import Track
from src.infrastructure.database.album.mapper import AlbumMapper
from src.infrastructure.database.artist.mapper import ArtistMapper
from src.infrastructure.database.track.mapper import TrackMapper


class CatalogMapperTests(TestCase):
    def setUp(self):
        self.now = datetime.now(UTC)

    def test_album_mapper_to_model_preserves_entity_fields(self):
        entity = Album(
            id=uuid4(),
            mbid=str(uuid4()),
            release_mbid=str(uuid4()),
            artist_id=uuid4(),
            title="Meteora",
            release_date="2003-03-25",
            total_tracks=13,
            average_score=Decimal("4.5"),
            review_count=120,
            metadata_updated_at=self.now,
        )

        model = AlbumMapper.to_model(entity)

        self.assertEqual(model.id, entity.id)
        self.assertEqual(model.mbid, entity.mbid)
        self.assertEqual(model.release_mbid, entity.release_mbid)
        self.assertEqual(model.artist_id, entity.artist_id)
        self.assertEqual(model.title, entity.title)
        self.assertEqual(model.release_date, entity.release_date)
        self.assertEqual(model.total_tracks, entity.total_tracks)
        self.assertEqual(model.average_score, entity.average_score)
        self.assertEqual(model.review_count, entity.review_count)
        self.assertEqual(
            model.metadata_updated_at,
            entity.metadata_updated_at,
        )

    def test_artist_mapper_to_model_preserves_entity_fields(self):
        entity = Artist(
            id=uuid4(),
            mbid=str(uuid4()),
            name="Linkin Park",
            disambiguation="American rock band",
            country="US",
            average_score=Decimal("4.5"),
            review_count=250,
            metadata_updated_at=self.now,
        )

        model = ArtistMapper.to_model(entity)

        self.assertEqual(model.id, entity.id)
        self.assertEqual(model.mbid, entity.mbid)
        self.assertEqual(model.name, entity.name)
        self.assertEqual(model.disambiguation, entity.disambiguation)
        self.assertEqual(model.country, entity.country)
        self.assertEqual(model.average_score, entity.average_score)
        self.assertEqual(model.review_count, entity.review_count)
        self.assertEqual(
            model.metadata_updated_at,
            entity.metadata_updated_at,
        )

    def test_track_mapper_to_model_does_not_persist_album_context(self):
        entity = Track(
            id=uuid4(),
            mbid=str(uuid4()),
            album_id=uuid4(),
            position=3,
            title="Faint",
            duration_ms=180000,
            average_score=Decimal("4.5"),
            review_count=80,
            metadata_updated_at=self.now,
        )

        model = TrackMapper.to_model(entity)

        self.assertEqual(model.id, entity.id)
        self.assertEqual(model.mbid, entity.mbid)
        self.assertEqual(model.title, entity.title)
        self.assertEqual(model.duration_ms, entity.duration_ms)
        self.assertEqual(model.average_score, entity.average_score)
        self.assertEqual(model.review_count, entity.review_count)
        self.assertEqual(
            model.metadata_updated_at,
            entity.metadata_updated_at,
        )

        # Album context is persisted separately through AlbumTrackModel.
        self.assertIsNone(model.album_id)
        self.assertIsNone(model.position)


if __name__ == "__main__":
    import unittest

    unittest.main()
