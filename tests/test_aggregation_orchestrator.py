import unittest

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from src.application.aggregation.orchestrator import (
    AggregationOrchestrator,
)


class AggregationOrchestratorTests(unittest.IsolatedAsyncioTestCase):

    async def test_clears_album_and_artist_scores_when_no_tracks_are_reviewed(
        self,
    ):
        album_id = uuid4()
        artist_id = uuid4()
        track_id = uuid4()

        album = SimpleNamespace(
            id=album_id,
            artist_id=artist_id,
            total_tracks=10,
            average_score=Decimal("4.5"),
            review_count=1,
        )

        artist = SimpleNamespace(
            id=artist_id,
            average_score=Decimal("4.5"),
            review_count=1,
        )

        track = SimpleNamespace(
            id=track_id,
            average_score=None,
            review_count=0,
        )

        association = SimpleNamespace(
            album_id=album_id,
            track_id=track_id,
            position=1,
        )

        track_repository = SimpleNamespace(
            get_by_album=AsyncMock(
                return_value=[track]
            )
        )

        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=[association]
            )
        )

        async def update_album(
            album_id,
            *,
            average_score,
            review_count,
        ):
            album.average_score = average_score
            album.review_count = review_count

            return album

        album_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=album
            ),
            get_by_artist=AsyncMock(
                return_value=[album]
            ),
            update_aggregation=AsyncMock(
                side_effect=update_album
            ),
        )

        async def update_artist(
            artist_id,
            *,
            average_score,
            review_count,
        ):
            artist.average_score = average_score
            artist.review_count = review_count

            return artist

        artist_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=artist
            ),
            update_aggregation=AsyncMock(
                side_effect=update_artist
            ),
        )

        await AggregationOrchestrator._cascade_album_and_artist(
            track_id,
            track_repository,
            album_track_repository,
            album_repository,
            artist_repository,
        )

        album_track_repository.get_by_track.assert_awaited_once_with(
            track_id
        )

        album_repository.get_by_id.assert_awaited_once_with(
            album_id
        )

        album_repository.update_aggregation.assert_awaited_once_with(
            album_id,
            average_score=None,
            review_count=0,
        )

        artist_repository.get_by_id.assert_awaited_once_with(
            artist_id
        )

        artist_repository.update_aggregation.assert_awaited_once_with(
            artist_id,
            average_score=None,
            review_count=0,
        )

    async def test_recalculates_all_albums_containing_a_shared_recording(
        self,
    ):
        shared_track_id = uuid4()

        first_album_id = uuid4()
        second_album_id = uuid4()

        artist_id = uuid4()

        first_album = SimpleNamespace(
            id=first_album_id,
            artist_id=artist_id,
            total_tracks=3,
            average_score=None,
            review_count=0,
        )

        second_album = SimpleNamespace(
            id=second_album_id,
            artist_id=artist_id,
            total_tracks=2,
            average_score=None,
            review_count=0,
        )

        artist = SimpleNamespace(
            id=artist_id,
            average_score=None,
            review_count=0,
        )

        shared_track = SimpleNamespace(
            id=shared_track_id,
            average_score=Decimal("4.5"),
            review_count=2,
        )

        first_album_other_track = SimpleNamespace(
            id=uuid4(),
            average_score=Decimal("3.5"),
            review_count=1,
        )

        second_album_other_track = SimpleNamespace(
            id=uuid4(),
            average_score=Decimal("5.0"),
            review_count=1,
        )

        first_album_tracks = [
            shared_track,
            # Same recording in another position.
            shared_track,
            first_album_other_track,
        ]

        second_album_tracks = [
            shared_track,
            second_album_other_track,
        ]

        associations = [
            SimpleNamespace(
                album_id=first_album_id,
                track_id=shared_track_id,
                position=1,
            ),
            SimpleNamespace(
                album_id=first_album_id,
                track_id=shared_track_id,
                position=4,
            ),
            SimpleNamespace(
                album_id=second_album_id,
                track_id=shared_track_id,
                position=2,
            ),
        ]

        track_repository = SimpleNamespace(
            get_by_album=AsyncMock(
                side_effect=[
                    first_album_tracks,
                    second_album_tracks,
                ]
            )
        )

        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=associations
            )
        )

        albums_by_id = {
            first_album_id: first_album,
            second_album_id: second_album,
        }

        async def get_album_by_id(album_id):
            return albums_by_id.get(album_id)

        async def update_album(
            album_id,
            *,
            average_score,
            review_count,
        ):
            album = albums_by_id[album_id]
            album.average_score = average_score
            album.review_count = review_count
            return album

        album_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                side_effect=get_album_by_id
            ),
            get_by_artist=AsyncMock(
                return_value=[
                    first_album,
                    second_album,
                ]
            ),
            update_aggregation=AsyncMock(
                side_effect=update_album
            ),
        )

        async def update_artist(
            artist_id,
            *,
            average_score,
            review_count,
        ):
            artist.average_score = average_score
            artist.review_count = review_count
            return artist

        artist_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                return_value=artist
            ),
            update_aggregation=AsyncMock(
                side_effect=update_artist
            ),
        )

        await AggregationOrchestrator._cascade_album_and_artist(
            shared_track_id,
            track_repository,
            album_track_repository,
            album_repository,
            artist_repository,
        )

        self.assertEqual(
            album_repository.get_by_id.await_count,
            2,
        )

        self.assertEqual(
            track_repository.get_by_album.await_count,
            2,
        )

        album_repository.update_aggregation.assert_any_await(
            first_album_id,
            average_score=Decimal("4.2"),
            review_count=2,
        )

        album_repository.update_aggregation.assert_any_await(
            second_album_id,
            average_score=Decimal("4.7"),
            review_count=2,
        )

        self.assertEqual(
            album_repository.update_aggregation.await_count,
            2,
        )

        artist_repository.get_by_id.assert_awaited_once_with(
            artist_id
        )

        album_repository.get_by_artist.assert_awaited_once_with(
            artist_id
        )

        # Artist review_count represents reviewed albums,
        # not the total number of individual reviews.
        artist_repository.update_aggregation.assert_awaited_once_with(
            artist_id,
            average_score=Decimal("4.5"),
            review_count=2,
        )

    async def test_recalculates_different_artists_for_shared_recording(
        self,
    ):
        track_id = uuid4()

        first_album_id = uuid4()
        second_album_id = uuid4()

        first_artist_id = uuid4()
        second_artist_id = uuid4()

        first_album = SimpleNamespace(
            id=first_album_id,
            artist_id=first_artist_id,
            total_tracks=1,
            average_score=None,
            review_count=0,
        )

        second_album = SimpleNamespace(
            id=second_album_id,
            artist_id=second_artist_id,
            total_tracks=1,
            average_score=None,
            review_count=0,
        )

        first_artist = SimpleNamespace(
            id=first_artist_id,
            average_score=None,
            review_count=0,
        )

        second_artist = SimpleNamespace(
            id=second_artist_id,
            average_score=None,
            review_count=0,
        )

        reviewed_track = SimpleNamespace(
            id=track_id,
            average_score=Decimal("4.8"),
            review_count=3,
        )

        associations = [
            SimpleNamespace(
                album_id=first_album_id,
                track_id=track_id,
                position=1,
            ),
            SimpleNamespace(
                album_id=second_album_id,
                track_id=track_id,
                position=1,
            ),
        ]

        track_repository = SimpleNamespace(
            get_by_album=AsyncMock(
                return_value=[reviewed_track]
            )
        )

        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=associations
            )
        )

        albums_by_id = {
            first_album_id: first_album,
            second_album_id: second_album,
        }

        artists_by_id = {
            first_artist_id: first_artist,
            second_artist_id: second_artist,
        }

        async def get_album_by_id(album_id):
            return albums_by_id.get(album_id)

        async def update_album(
            album_id,
            *,
            average_score,
            review_count,
        ):
            album = albums_by_id[album_id]
            album.average_score = average_score
            album.review_count = review_count
            return album

        async def get_albums_by_artist(artist_id):
            return [
                album
                for album in albums_by_id.values()
                if album.artist_id == artist_id
            ]

        album_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                side_effect=get_album_by_id
            ),
            get_by_artist=AsyncMock(
                side_effect=get_albums_by_artist
            ),
            update_aggregation=AsyncMock(
                side_effect=update_album
            ),
        )

        async def get_artist_by_id(artist_id):
            return artists_by_id.get(artist_id)

        async def update_artist(
            artist_id,
            *,
            average_score,
            review_count,
        ):
            artist = artists_by_id[artist_id]
            artist.average_score = average_score
            artist.review_count = review_count
            return artist

        artist_repository = SimpleNamespace(
            get_by_id=AsyncMock(
                side_effect=get_artist_by_id
            ),
            update_aggregation=AsyncMock(
                side_effect=update_artist
            ),
        )

        await AggregationOrchestrator._cascade_album_and_artist(
            track_id,
            track_repository,
            album_track_repository,
            album_repository,
            artist_repository,
        )

        self.assertEqual(
            album_repository.update_aggregation.await_count,
            2,
        )

        self.assertEqual(
            artist_repository.get_by_id.await_count,
            2,
        )

        self.assertEqual(
            artist_repository.update_aggregation.await_count,
            2,
        )

        first_artist_update = (
            artist_repository.update_aggregation.await_args_list[0]
        )

        second_artist_update = (
            artist_repository.update_aggregation.await_args_list[1]
        )

        updated_artist_ids = {
            first_artist_update.args[0],
            second_artist_update.args[0],
        }

        self.assertEqual(
            updated_artist_ids,
            {
                first_artist_id,
                second_artist_id,
            },
        )


if __name__ == "__main__":
    unittest.main()