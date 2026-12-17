import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from src.application.aggregation.orchestrator import AggregationOrchestrator


class AggregationOrchestratorTests(unittest.IsolatedAsyncioTestCase):
    def make_orchestrator(
        self,
        *,
        track_repository=None,
        album_track_repository=None,
        album_repository=None,
        artist_repository=None,
        review_repository=None,
    ):
        track_repository = track_repository or SimpleNamespace(
            update_aggregation=AsyncMock(),
            lock_by_id_for_update=AsyncMock(return_value=True),
        )
        album_track_repository = album_track_repository or SimpleNamespace(
            get_by_track=AsyncMock(return_value=[]),
            get_by_albums=AsyncMock(return_value=[]),
        )
        album_repository = album_repository or SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[]),
            get_by_artist_ids=AsyncMock(return_value=[]),
            lock_by_ids=AsyncMock(),
            update_aggregation=AsyncMock(),
        )
        artist_repository = artist_repository or SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[]),
            lock_by_ids=AsyncMock(),
            update_aggregation=AsyncMock(),
        )
        review_repository = review_repository or SimpleNamespace(
            get_score_summaries_by_track_ids=AsyncMock(return_value={}),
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

    async def test_clears_album_and_artist_scores_when_no_tracks_are_reviewed(self):
        track_id = uuid4()
        album_id = uuid4()
        artist_id = uuid4()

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
        association = SimpleNamespace(album_id=album_id, track_id=track_id)

        async def update_album(
            requested_album_id,
            *,
            average_score,
            review_count,
        ):
            self.assertEqual(requested_album_id, album_id)
            album.average_score = average_score
            album.review_count = review_count
            return album

        async def update_artist(
            requested_artist_id,
            *,
            average_score,
            review_count,
        ):
            self.assertEqual(requested_artist_id, artist_id)
            artist.average_score = average_score
            artist.review_count = review_count
            return artist

        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(return_value=[association]),
            get_by_albums=AsyncMock(return_value=[association]),
        )
        album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[album]),
            get_by_artist_ids=AsyncMock(return_value=[album]),
            update_aggregation=AsyncMock(side_effect=update_album),
        )
        artist_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[artist]),
            update_aggregation=AsyncMock(side_effect=update_artist),
        )
        review_repository = SimpleNamespace(
            get_score_summaries_by_track_ids=AsyncMock(return_value={}),
        )
        track_repository = SimpleNamespace(update_aggregation=AsyncMock())

        orchestrator, *_ = self.make_orchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
            review_repository=review_repository,
        )

        await orchestrator.run_aggregation_for_deleted_review(track_id)

        track_repository.update_aggregation.assert_awaited_once_with(
            track_id,
            average_score=None,
            review_count=0,
        )
        album_repository.update_aggregation.assert_awaited_once_with(
            album_id,
            average_score=None,
            review_count=0,
        )
        artist_repository.update_aggregation.assert_awaited_once_with(
            artist_id,
            average_score=None,
            review_count=0,
        )

    async def test_recalculates_multiple_albums_containing_a_shared_recording(self):
        shared_track_id = uuid4()
        first_other_track_id = uuid4()
        second_other_track_id = uuid4()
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

        track_associations = [
            SimpleNamespace(
                album_id=first_album_id, track_id=shared_track_id, position=1
            ),
            SimpleNamespace(
                album_id=first_album_id, track_id=shared_track_id, position=4
            ),
            SimpleNamespace(
                album_id=second_album_id, track_id=shared_track_id, position=2
            ),
        ]
        album_associations = [
            *track_associations,
            SimpleNamespace(
                album_id=first_album_id, track_id=first_other_track_id, position=2
            ),
            SimpleNamespace(
                album_id=second_album_id, track_id=second_other_track_id, position=1
            ),
        ]
        summaries = {
            shared_track_id: (Decimal("9.0"), 2),
            first_other_track_id: (Decimal("3.5"), 1),
            second_other_track_id: (Decimal("5.0"), 1),
        }

        async def update_album(
            album_id,
            *,
            average_score,
            review_count,
        ):
            album = {
                first_album_id: first_album,
                second_album_id: second_album,
            }[album_id]
            album.average_score = average_score
            album.review_count = review_count
            return album

        async def update_artist(
            requested_artist_id,
            *,
            average_score,
            review_count,
        ):
            self.assertEqual(requested_artist_id, artist_id)
            artist.average_score = average_score
            artist.review_count = review_count
            return artist

        track_repository = SimpleNamespace(update_aggregation=AsyncMock())
        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(return_value=track_associations),
            get_by_albums=AsyncMock(return_value=album_associations),
        )
        album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[first_album, second_album]),
            get_by_artist_ids=AsyncMock(return_value=[first_album, second_album]),
            update_aggregation=AsyncMock(side_effect=update_album),
        )
        artist_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[artist]),
            update_aggregation=AsyncMock(side_effect=update_artist),
        )
        review_repository = SimpleNamespace(
            get_score_summaries_by_track_ids=AsyncMock(return_value=summaries),
        )

        orchestrator, *_ = self.make_orchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
            review_repository=review_repository,
        )

        await orchestrator.run_aggregation_for_new_review(shared_track_id)

        track_repository.update_aggregation.assert_awaited_once_with(
            shared_track_id,
            average_score=Decimal("4.5"),
            review_count=2,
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
        self.assertEqual(album_repository.update_aggregation.await_count, 2)
        artist_repository.update_aggregation.assert_awaited_once_with(
            artist_id,
            average_score=Decimal("4.5"),
            review_count=2,
        )

        # Duplicate positions for the same recording count as one reviewed track.
        self.assertEqual(
            review_repository.get_score_summaries_by_track_ids.await_args.args[0],
            sorted(
                [shared_track_id, first_other_track_id, second_other_track_id],
                key=str,
            ),
        )

    async def test_recalculates_distinct_artists_for_a_shared_recording(self):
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
        albums = {first_album_id: first_album, second_album_id: second_album}
        artists = {first_artist_id: first_artist, second_artist_id: second_artist}

        async def update_album(album_id, *, average_score, review_count):
            album = albums[album_id]
            album.average_score = average_score
            album.review_count = review_count
            return album

        async def update_artist(artist_id, *, average_score, review_count):
            artist = artists[artist_id]
            artist.average_score = average_score
            artist.review_count = review_count
            return artist

        track_repository = SimpleNamespace(update_aggregation=AsyncMock())
        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=[
                    SimpleNamespace(
                        album_id=first_album_id, track_id=track_id, position=1
                    ),
                    SimpleNamespace(
                        album_id=second_album_id, track_id=track_id, position=1
                    ),
                ]
            ),
            get_by_albums=AsyncMock(
                return_value=[
                    SimpleNamespace(
                        album_id=first_album_id, track_id=track_id, position=1
                    ),
                    SimpleNamespace(
                        album_id=second_album_id, track_id=track_id, position=1
                    ),
                ]
            ),
        )
        album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[first_album, second_album]),
            get_by_artist_ids=AsyncMock(return_value=[first_album, second_album]),
            update_aggregation=AsyncMock(side_effect=update_album),
        )
        artist_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[first_artist, second_artist]),
            update_aggregation=AsyncMock(side_effect=update_artist),
        )
        review_repository = SimpleNamespace(
            get_score_summaries_by_track_ids=AsyncMock(
                return_value={track_id: (Decimal("14.4"), 3)}
            ),
        )

        orchestrator, *_ = self.make_orchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
            review_repository=review_repository,
        )

        await orchestrator.run_aggregation_for_updated_review(track_id)

        self.assertEqual(album_repository.update_aggregation.await_count, 2)
        self.assertEqual(artist_repository.update_aggregation.await_count, 2)
        updated_artist_ids = {
            call.args[0]
            for call in artist_repository.update_aggregation.await_args_list
        }
        self.assertEqual(updated_artist_ids, {first_artist_id, second_artist_id})
        for call in artist_repository.update_aggregation.await_args_list:
            self.assertEqual(call.kwargs["average_score"], Decimal("4.8"))
            self.assertEqual(call.kwargs["review_count"], 1)

    async def test_lock_scope_locks_artists_then_albums_then_track(self):
        track_id = uuid4()
        album_a_id, album_b_id = uuid4(), uuid4()
        artist_a_id, artist_b_id = uuid4(), uuid4()
        events = []

        albums = [
            SimpleNamespace(id=album_b_id, artist_id=artist_b_id),
            SimpleNamespace(id=album_a_id, artist_id=artist_a_id),
        ]
        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(
                return_value=[
                    SimpleNamespace(album_id=album_b_id),
                    SimpleNamespace(album_id=album_a_id),
                ]
            ),
        )

        async def lock_artists(ids):
            events.append("artists")

        async def lock_albums(ids):
            events.append("albums")

        async def lock_track(requested_track_id):
            events.append("track")
            return True

        track_repository = SimpleNamespace(
            lock_by_id_for_update=AsyncMock(side_effect=lock_track),
        )
        album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=albums),
            lock_by_ids=AsyncMock(side_effect=lock_albums),
        )
        artist_repository = SimpleNamespace(
            lock_by_ids=AsyncMock(side_effect=lock_artists),
        )

        orchestrator, *_ = self.make_orchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
        )

        await orchestrator.lock_scope_for_track(track_id)

        self.assertEqual(events, ["artists", "albums", "track"])
        self.assertEqual(
            artist_repository.lock_by_ids.await_args.args[0],
            sorted([artist_a_id, artist_b_id], key=str),
        )
        self.assertEqual(
            album_repository.lock_by_ids.await_args.args[0],
            sorted([album_a_id, album_b_id], key=str),
        )
        track_repository.lock_by_id_for_update.assert_awaited_once_with(track_id)

    async def test_lock_scope_raises_when_track_cannot_be_locked(self):
        track_id = uuid4()
        track_repository = SimpleNamespace(
            lock_by_id_for_update=AsyncMock(return_value=False),
        )
        album_track_repository = SimpleNamespace(
            get_by_track=AsyncMock(return_value=[]),
        )
        album_repository = SimpleNamespace(
            get_by_ids=AsyncMock(return_value=[]),
            lock_by_ids=AsyncMock(),
        )
        artist_repository = SimpleNamespace(lock_by_ids=AsyncMock())

        orchestrator, *_ = self.make_orchestrator(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
        )

        with self.assertRaisesRegex(RuntimeError, "was not found while locking"):
            await orchestrator.lock_scope_for_track(track_id)


if __name__ == "__main__":
    unittest.main()
