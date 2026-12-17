import unittest
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import uuid4

from src.application.album.services import AlbumService
from src.application.artist.services import ArtistService
from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.domain.album.entity import Album
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.album.repository import IAlbumRepository
from src.domain.album_track.repository import IAlbumTrackRepository
from src.domain.artist.entity import Artist
from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository


class FakeAlbumRepository:
    def __init__(self, album=None):
        self.album = album
        self.saved = []
        self.metadata_updates = []

    async def get_by_mbid(self, mbid):
        if self.album is not None and self.album.mbid.casefold() == mbid.casefold():
            return self.album

        return None

    async def get_by_release_mbid(self, release_mbid):
        if (
            self.album is not None
            and self.album.release_mbid is not None
            and self.album.release_mbid.casefold() == release_mbid.casefold()
        ):
            return self.album

        return None

    async def get_by_mbids(self, mbids):
        normalized_mbids = {mbid.casefold() for mbid in mbids}

        if self.album is not None and self.album.mbid.casefold() in normalized_mbids:
            return [self.album]

        return []

    async def save(self, album):
        self.album = album
        self.saved.append(album)
        return album

    async def update_metadata(
        self,
        album_id,
        *,
        artist_id,
        title,
        release_date,
        total_tracks,
        metadata_updated_at,
        release_mbid=None,
    ):
        self.metadata_updates.append(
            {
                "album_id": album_id,
                "artist_id": artist_id,
                "title": title,
                "release_date": release_date,
                "total_tracks": total_tracks,
                "release_mbid": release_mbid,
                "metadata_updated_at": metadata_updated_at,
            }
        )

        if self.album is None or self.album.id != album_id:
            return None

        update_data = {
            "artist_id": artist_id,
            "title": title,
            "release_date": release_date,
            "total_tracks": total_tracks,
            "metadata_updated_at": metadata_updated_at,
        }

        if release_mbid is not None:
            update_data["release_mbid"] = release_mbid

        self.album = self.album.model_copy(update=update_data)

        return self.album


class FakeMusicBrainzClient:
    def __init__(
        self,
        release_group: dict[str, Any] | None = None,
        releases: list[dict[str, Any]] | None = None,
        release_data: dict[str, Any] | None = None,
    ):
        self.release_group = release_group
        self.releases = releases or []
        self.release_data = release_data

        self.release_group_calls = []
        self.browse_release_calls = []
        self.release_calls = []

    async def get_release_group(self, mbid, inc=None):
        self.release_group_calls.append(
            {
                "mbid": mbid,
                "inc": inc,
            }
        )

        return self.release_group

    async def browse_releases_by_release_group(
        self,
        release_group_mbid,
        limit=100,
        offset=0,
    ):
        self.browse_release_calls.append(
            {
                "release_group_mbid": release_group_mbid,
                "limit": limit,
                "offset": offset,
            }
        )

        return self.releases

    async def get_release(self, mbid, inc=None):
        self.release_calls.append(
            {
                "mbid": mbid,
                "inc": inc,
            }
        )

        if (
            self.release_data is not None
            and self.release_data.get("id", "").casefold() == mbid.casefold()
        ):
            return self.release_data

        return None


class FakeTrackRepository:
    def __init__(self):
        self.tracks_by_album = {}
        self.save_many_calls = []

    async def get_by_album(self, album_id):
        return self.tracks_by_album.get(album_id, [])

    async def save_many(self, tracks):
        tracks = list(tracks)
        self.save_many_calls.append(tracks)
        return tracks

    async def get_by_mbid(self, mbid):
        return None

    async def get_by_mbids(self, mbids):
        return []

    async def get_all(self, limit, offset):
        return []


class FakeAlbumTrackRepository:
    def __init__(self):
        self.associations_by_album = {}
        self.replace_calls = []

    async def get_by_album(self, album_id):
        return self.associations_by_album.get(album_id, [])

    async def get_by_track(self, track_id):
        return []

    async def replace_for_album(self, album_id, associations):
        associations = list(associations)

        self.replace_calls.append((album_id, associations))

        self.associations_by_album[album_id] = associations


class FakeArtistService:
    def __init__(self, artist):
        self.artist = artist
        self.by_mbid_calls = []
        self.by_id_calls = []

    async def get_artist_by_mbid(self, artist_mbid):
        self.by_mbid_calls.append(artist_mbid)

        if self.artist.mbid.casefold() != artist_mbid.casefold():
            raise ValueError("Unexpected artist MBID")

        return self.artist

    async def get_artist_by_id(self, artist_id):
        self.by_id_calls.append(artist_id)

        if self.artist.id != artist_id:
            raise ValueError("Unexpected artist ID")

        return self.artist


class AlbumReleaseGroupDetailsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.release_group_mbid = str(uuid4())
        self.artist_mbid = str(uuid4())
        self.track_mbid = str(uuid4())

        self.selected_release_mbid = str(uuid4())
        self.earlier_release_mbid = str(uuid4())
        self.promotion_release_mbid = str(uuid4())

        self.artist = Artist(
            mbid=self.artist_mbid,
            name="Linkin Park",
            country="US",
        )

        self.release_group: dict[str, Any] = {
            "id": self.release_group_mbid,
            "title": "Hybrid Theory",
            "primary-type": "Album",
            "first-release-date": "2000-10-24",
        }

        self.release_data: dict[str, Any] = {
            "id": self.selected_release_mbid,
            "release-group": {
                "id": self.release_group_mbid,
            },
            "title": "Hybrid Theory",
            "date": "2000-10-24",
            "artist-credit": [
                {
                    "name": "Linkin Park",
                    "artist": {
                        "id": self.artist_mbid,
                        "name": "Linkin Park",
                    },
                }
            ],
            "media": [
                {
                    "position": 1,
                    "track-count": 1,
                    "tracks": [
                        {
                            "number": "1",
                            "title": "Papercut",
                            "recording": {
                                "id": self.track_mbid,
                                "title": "Papercut",
                                "length": 185000,
                            },
                        }
                    ],
                }
            ],
        }

        self.releases: list[dict[str, Any]] = [
            {
                "id": self.earlier_release_mbid,
                "status": "Official",
                "date": "1999-05-01",
                "media": [
                    {
                        "position": 1,
                        "track-count": 0,
                    }
                ],
            },
            {
                "id": self.promotion_release_mbid,
                "status": "Promotion",
                "date": "2000-10-24",
                "media": [
                    {
                        "position": 1,
                        "track-count": 15,
                    }
                ],
            },
            {
                "id": self.selected_release_mbid,
                "status": "Official",
                "date": "2000-10-24",
                "media": [
                    {
                        "position": 1,
                        "track-count": 1,
                    }
                ],
            },
        ]

        self.album_repository = FakeAlbumRepository()

        self.musicbrainz = FakeMusicBrainzClient(
            release_group=self.release_group,
            releases=self.releases,
            release_data=self.release_data,
        )

        self.track_repository = FakeTrackRepository()
        self.album_track_repository = FakeAlbumTrackRepository()
        self.artist_service = FakeArtistService(self.artist)

        self.service = AlbumService(
            album_repository=cast(IAlbumRepository, self.album_repository),
            musicbrainz_client=cast(IMusicBrainzClient, self.musicbrainz),
            artist_service=cast(ArtistService, self.artist_service),
            track_repository=cast(ITrackRepository, self.track_repository),
            album_track_repository=cast(
                IAlbumTrackRepository,
                self.album_track_repository,
            ),
        )

    async def test_returns_fresh_local_album_with_tracks_without_musicbrainz_requests(
        self,
    ):
        local_album = Album(
            mbid=self.release_group_mbid,
            release_mbid=self.selected_release_mbid,
            artist_id=self.artist.id,
            title="Hybrid Theory",
            release_date="2000-10-24",
            total_tracks=1,
            average_score=Decimal("4.8"),
            review_count=17,
            metadata_updated_at=datetime.now(UTC),
        )

        self.album_repository.album = local_album

        self.track_repository.tracks_by_album[local_album.id] = [
            Track(
                mbid=self.track_mbid,
                album_id=local_album.id,
                title="Papercut",
                position=1,
                duration_ms=185000,
            )
        ]

        result = await self.service.get_album_by_release_group_mbid(
            self.release_group_mbid
        )

        self.assertEqual(result["mbid"], self.release_group_mbid)
        self.assertEqual(
            result["release_group_mbid"],
            self.release_group_mbid,
        )
        self.assertEqual(
            result["release_mbid"],
            self.selected_release_mbid,
        )
        self.assertEqual(result["title"], "Hybrid Theory")
        self.assertEqual(result["artist_name"], "Linkin Park")
        self.assertEqual(result["average_score"], Decimal("4.8"))
        self.assertEqual(result["review_count"], 17)

        self.assertEqual(self.musicbrainz.release_group_calls, [])
        self.assertEqual(self.musicbrainz.browse_release_calls, [])
        self.assertEqual(self.musicbrainz.release_calls, [])

        self.assertEqual(
            self.artist_service.by_id_calls,
            [self.artist.id],
        )
        self.assertEqual(self.artist_service.by_mbid_calls, [])

        self.assertEqual(self.album_repository.saved, [])
        self.assertEqual(self.album_repository.metadata_updates, [])
        self.assertEqual(self.track_repository.save_many_calls, [])
        self.assertEqual(self.album_track_repository.replace_calls, [])

    async def test_resolves_release_group_to_official_release_with_track_data(self):
        result = await self.service.get_album_by_release_group_mbid(
            self.release_group_mbid,
        )

        self.assertEqual(
            result["release_group_mbid"],
            self.release_group_mbid,
        )

        self.assertEqual(
            result["mbid"],
            self.release_group_mbid,
        )

        self.assertEqual(
            result["release_mbid"],
            self.selected_release_mbid,
        )

        self.assertEqual(result["title"], "Hybrid Theory")
        self.assertEqual(result["artist_name"], "Linkin Park")
        self.assertEqual(result["total_tracks"], 1)

        self.assertEqual(
            self.musicbrainz.release_group_calls,
            [
                {
                    "mbid": self.release_group_mbid,
                    "inc": None,
                }
            ],
        )

        self.assertEqual(
            self.musicbrainz.browse_release_calls,
            [
                {
                    "release_group_mbid": self.release_group_mbid,
                    "limit": 100,
                    "offset": 0,
                }
            ],
        )

        self.assertEqual(
            self.musicbrainz.release_calls,
            [
                {
                    "mbid": self.selected_release_mbid,
                    "inc": "artist-credits media recordings release-groups",
                }
            ],
        )

        self.assertEqual(len(self.album_repository.saved), 1)

        self.assertEqual(
            len(self.track_repository.save_many_calls),
            1,
        )

        self.assertEqual(
            self.track_repository.save_many_calls[0][0].title,
            "Papercut",
        )

        self.assertEqual(
            len(self.album_track_repository.replace_calls),
            1,
        )

        associations = self.album_track_repository.replace_calls[0][1]

        self.assertEqual(len(associations), 1)
        self.assertEqual(associations[0].position, 1)
        self.assertEqual(associations[0].medium_position, 1)
        self.assertEqual(associations[0].track_number, "1")

    async def test_prefers_existing_local_release_to_preserve_reviews(self):
        existing_album = Album(
            mbid=self.release_group_mbid,
            release_mbid=self.earlier_release_mbid,
            artist_id=self.artist.id,
            title="Hybrid Theory",
            release_date="1999-05-01",
            total_tracks=12,
            average_score=Decimal("4.8"),
            review_count=17,
        )

        existing_track = Track(
            mbid=self.track_mbid,
            album_id=existing_album.id,
            title="Papercut",
            position=1,
            duration_ms=185000,
        )

        self.album_repository.album = existing_album

        self.track_repository.tracks_by_album[existing_album.id] = [existing_track]

        result = await self.service.get_album_by_release_group_mbid(
            self.release_group_mbid,
        )

        self.assertEqual(
            result["release_group_mbid"],
            self.release_group_mbid,
        )

        self.assertEqual(
            result["mbid"],
            self.release_group_mbid,
        )

        self.assertEqual(
            result["release_mbid"],
            self.earlier_release_mbid,
        )

        self.assertEqual(result["id"], existing_album.id)
        self.assertEqual(result["average_score"], Decimal("4.8"))
        self.assertEqual(result["review_count"], 17)

        self.assertEqual(self.album_repository.saved, [])
        self.assertEqual(self.musicbrainz.release_calls, [])
        self.assertEqual(self.track_repository.save_many_calls, [])
        self.assertEqual(
            self.album_track_repository.replace_calls,
            [],
        )

        self.assertEqual(
            self.artist_service.by_id_calls,
            [self.artist.id],
        )

    async def test_rejects_release_group_that_is_not_an_album(self):
        release_group = self.musicbrainz.release_group
        assert release_group is not None
        release_group["primary-type"] = "Single"

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_release_group_mbid(
                self.release_group_mbid,
            )

        self.assertEqual(
            self.musicbrainz.browse_release_calls,
            [],
        )

    async def test_rejects_release_group_with_mismatched_id(self):
        release_group = self.musicbrainz.release_group
        assert release_group is not None
        release_group["id"] = str(uuid4())

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_release_group_mbid(
                self.release_group_mbid,
            )

        self.assertEqual(
            self.musicbrainz.browse_release_calls,
            [],
        )

    async def test_raises_when_no_official_release_is_available(self):
        self.musicbrainz.releases = [
            {
                "id": self.promotion_release_mbid,
                "status": "Promotion",
                "date": "2000-10-24",
                "media": [
                    {
                        "track-count": 15,
                    }
                ],
            }
        ]

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_release_group_mbid(
                self.release_group_mbid,
            )

        self.assertEqual(self.musicbrainz.release_calls, [])

    async def test_raises_when_release_group_does_not_exist(self):
        self.musicbrainz.release_group = None

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_release_group_mbid(
                self.release_group_mbid,
            )

        self.assertEqual(
            self.musicbrainz.browse_release_calls,
            [],
        )

    async def test_retries_metadata_when_local_album_has_no_tracks(self):
        local_album = Album(
            mbid=self.release_group_mbid,
            release_mbid=self.selected_release_mbid,
            artist_id=self.artist.id,
            title="Hybrid Theory",
            release_date="2000-10-24",
            total_tracks=0,
        )

        self.album_repository.album = local_album

        result = await self.service.get_album_by_mbid(
            self.selected_release_mbid,
        )

        self.assertEqual(result["mbid"], self.release_group_mbid)
        self.assertEqual(
            result["release_mbid"],
            self.selected_release_mbid,
        )
        self.assertEqual(result["total_tracks"], 1)

        self.assertEqual(
            self.musicbrainz.release_calls,
            [
                {
                    "mbid": self.selected_release_mbid,
                    "inc": "artist-credits media recordings release-groups",
                }
            ],
        )

        self.assertEqual(self.album_repository.saved, [])
        self.assertEqual(len(self.album_repository.metadata_updates), 1)

        self.assertEqual(
            self.album_repository.metadata_updates[0]["album_id"],
            local_album.id,
        )

        self.assertEqual(
            self.album_repository.metadata_updates[0]["total_tracks"],
            1,
        )

        self.assertEqual(
            self.album_repository.metadata_updates[0]["release_mbid"],
            self.selected_release_mbid,
        )

        self.assertEqual(len(self.track_repository.save_many_calls), 1)
        self.assertEqual(
            len(self.album_track_repository.replace_calls),
            1,
        )


if __name__ == "__main__":
    unittest.main()
