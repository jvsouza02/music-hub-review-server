from typing import Any, cast
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from src.presentation.api.v1.album import deps as album_deps
from src.presentation.api.v1.artist import deps as artist_deps
from src.presentation.api.v1.review import deps as review_deps
from src.presentation.api.v1.track import deps as track_deps
from src.presentation.api.v1.user import deps as user_deps


class APIDependencyFactoryTests(IsolatedAsyncioTestCase):
    async def test_get_album_service_builds_repositories_and_service(self):
        session = cast(Any, object())
        musicbrainz_client = cast(Any, object())
        artist_service = cast(Any, object())
        album_repository = cast(Any, object())
        track_repository = cast(Any, object())
        album_track_repository = cast(Any, object())
        expected_service = cast(Any, object())

        with (
            patch.object(album_deps, "AlbumRepository") as album_repository_factory,
            patch.object(album_deps, "TrackRepository") as track_repository_factory,
            patch.object(
                album_deps, "AlbumTrackRepository"
            ) as album_track_repository_factory,
            patch.object(album_deps, "AlbumService") as service_factory,
        ):
            album_repository_factory.return_value = album_repository
            track_repository_factory.return_value = track_repository
            album_track_repository_factory.return_value = album_track_repository
            service_factory.return_value = expected_service

            result = await album_deps.get_album_service(
                session, musicbrainz_client, artist_service
            )

        self.assertIs(result, expected_service)
        album_repository_factory.assert_called_once_with(session)
        track_repository_factory.assert_called_once_with(session)
        album_track_repository_factory.assert_called_once_with(session)
        service_factory.assert_called_once_with(
            album_repository=album_repository,
            musicbrainz_client=musicbrainz_client,
            artist_service=artist_service,
            track_repository=track_repository,
            album_track_repository=album_track_repository,
        )

    async def test_get_artist_service_builds_repository_and_service(self):
        session = cast(Any, object())
        musicbrainz_client = cast(Any, object())
        repository = cast(Any, object())
        expected_service = cast(Any, object())

        with (
            patch.object(artist_deps, "ArtistRepository") as repository_factory,
            patch.object(artist_deps, "ArtistService") as service_factory,
        ):
            repository_factory.return_value = repository
            service_factory.return_value = expected_service

            result = await artist_deps.get_artist_service(session, musicbrainz_client)

        self.assertIs(result, expected_service)
        repository_factory.assert_called_once_with(session)
        service_factory.assert_called_once_with(repository, musicbrainz_client)

    async def test_get_track_service_builds_repository_and_service(self):
        session = cast(Any, object())
        musicbrainz_client = cast(Any, object())
        repository = cast(Any, object())
        expected_service = cast(Any, object())

        with (
            patch.object(track_deps, "TrackRepository") as repository_factory,
            patch.object(track_deps, "TrackService") as service_factory,
        ):
            repository_factory.return_value = repository
            service_factory.return_value = expected_service

            result = await track_deps.get_track_service(session, musicbrainz_client)

        self.assertIs(result, expected_service)
        repository_factory.assert_called_once_with(session)
        service_factory.assert_called_once_with(repository, musicbrainz_client)

    def test_get_user_repository_uses_injected_session(self):
        session = cast(Any, object())
        expected_repository = cast(Any, object())

        with patch.object(user_deps, "UserRepository") as repository_factory:
            repository_factory.return_value = expected_repository
            result = user_deps.get_user_repository(session)

        self.assertIs(result, expected_repository)
        repository_factory.assert_called_once_with(session)

    def test_get_user_service_wraps_injected_repository(self):
        repository = cast(Any, object())
        expected_service = cast(Any, object())

        with patch.object(user_deps, "UserService") as service_factory:
            service_factory.return_value = expected_service
            result = user_deps.get_user_service(repository)

        self.assertIs(result, expected_service)
        service_factory.assert_called_once_with(repository)

    async def test_get_review_service_wires_all_repositories_and_orchestrator(self):
        session = cast(Any, object())
        musicbrainz_client = cast(Any, object())
        album_service = cast(Any, object())
        artist_repository = cast(Any, object())
        album_repository = cast(Any, object())
        track_repository = cast(Any, object())
        album_track_repository = cast(Any, object())
        review_repository = cast(Any, object())
        orchestrator = cast(Any, object())
        expected_service = cast(Any, object())

        with (
            patch.object(review_deps, "ArtistRepository") as artist_factory,
            patch.object(review_deps, "AlbumRepository") as album_factory,
            patch.object(review_deps, "TrackRepository") as track_factory,
            patch.object(review_deps, "AlbumTrackRepository") as album_track_factory,
            patch.object(review_deps, "ReviewRepository") as review_factory,
            patch.object(
                review_deps, "AggregationOrchestrator"
            ) as orchestrator_factory,
            patch.object(review_deps, "ReviewService") as service_factory,
        ):
            artist_factory.return_value = artist_repository
            album_factory.return_value = album_repository
            track_factory.return_value = track_repository
            album_track_factory.return_value = album_track_repository
            review_factory.return_value = review_repository
            orchestrator_factory.return_value = orchestrator
            service_factory.return_value = expected_service

            result = await review_deps.get_review_service(
                session, musicbrainz_client, album_service
            )

        self.assertIs(result, expected_service)
        artist_factory.assert_called_once_with(session)
        album_factory.assert_called_once_with(session)
        track_factory.assert_called_once_with(session)
        album_track_factory.assert_called_once_with(session)
        review_factory.assert_called_once_with(session)
        orchestrator_factory.assert_called_once_with(
            track_repository=track_repository,
            album_track_repository=album_track_repository,
            album_repository=album_repository,
            artist_repository=artist_repository,
            review_repository=review_repository,
        )
        service_factory.assert_called_once_with(
            review_repository=review_repository,
            track_repository=track_repository,
            album_service=album_service,
            musicbrainz_client=musicbrainz_client,
            aggregation_orchestrator=orchestrator,
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
