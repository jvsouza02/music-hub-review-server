import unittest

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from src.application.album.services import AlbumService
from src.domain.album.entity import Album
from src.domain.album.exceptions import (
    AlbumMetadataUnavailableException,
    AlbumNotFoundException,
)
from src.domain.artist.entity import Artist
from src.domain.artist.exceptions import ArtistNotFoundException
from src.domain.track.entity import Track


class FakeAlbumRepository:

    def __init__(self, album=None):
        self.album = album
        self.saved = []
        self.metadata_updates = []

    async def get_by_mbid(self, album_mbid):
        if (
            self.album is not None
            and self.album.mbid.casefold() == album_mbid.casefold()
        ):
            return self.album

        return None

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
    ):
        self.metadata_updates.append({
            "album_id": album_id,
            "artist_id": artist_id,
            "title": title,
            "release_date": release_date,
            "total_tracks": total_tracks,
            "metadata_updated_at": metadata_updated_at,
        })

        if self.album is None or self.album.id != album_id:
            return None

        self.album = self.album.model_copy(
            update={
                "artist_id": artist_id,
                "title": title,
                "release_date": release_date,
                "total_tracks": total_tracks,
                "metadata_updated_at": metadata_updated_at,
            }
        )

        return self.album


class FakeMusicBrainzClient:

    def __init__(self, release_data=None):
        self.release_data = release_data
        self.calls = []

    async def get_release(self, mbid, inc=None):
        self.calls.append({
            "mbid": mbid,
            "inc": inc,
        })

        return self.release_data


class FakeTrackRepository:

    def __init__(self):
        self.tracks_by_album = {}
        self.sync_calls = []

    async def get_by_album(self, album_id):
        return self.tracks_by_album.get(album_id, [])

    async def sync_album_tracks(self, album_id, tracks):
        self.sync_calls.append((album_id, list(tracks)))

        current_tracks = {
            track.mbid: track
            for track in self.tracks_by_album.get(album_id, [])
        }

        for track in tracks:
            existing = current_tracks.get(track.mbid)

            if existing is None:
                current_tracks[track.mbid] = track
                continue

            current_tracks[track.mbid] = existing.model_copy(
                update={
                    "title": track.title,
                    "position": track.position,
                    "duration_ms": track.duration_ms,
                    "metadata_updated_at": track.metadata_updated_at,
                }
            )

        self.tracks_by_album[album_id] = sorted(
            current_tracks.values(),
            key=lambda track: track.position,
        )


class FakeArtistService:

    def __init__(self, artist=None):
        self.artist = artist
        self.by_mbid_calls = []
        self.by_id_calls = []

    async def get_artist_by_mbid(self, artist_mbid):
        self.by_mbid_calls.append(artist_mbid)

        if (
            self.artist is None
            or self.artist.mbid.casefold() != artist_mbid.casefold()
        ):
            raise ArtistNotFoundException()

        return self.artist

    async def get_artist_by_id(self, artist_id):
        self.by_id_calls.append(artist_id)

        if self.artist is None or self.artist.id != artist_id:
            raise ArtistNotFoundException()

        return self.artist


class AlbumDetailsTests(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.album_mbid = str(uuid4())
        self.artist_mbid = str(uuid4())

        self.track_mbids = [
            str(uuid4()),
            str(uuid4()),
            str(uuid4()),
        ]

        self.artist = Artist(
            mbid=self.artist_mbid,
            name="Linkin Park",
            country="US",
        )

        self.release_data = {
            "id": self.album_mbid,
            "title": "Meteora",
            "date": "2003-03-25",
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
                    "track-count": 10,
                    "tracks": [
                        {
                            "title": "Foreword",
                            "length": 13000,
                            "recording": {
                                "id": self.track_mbids[0],
                                "title": "Foreword",
                                "length": 13000,
                            },
                        },
                        {
                            "title": "Don't Stay",
                            "length": 187000,
                            "recording": {
                                "id": self.track_mbids[1],
                                "title": "Don't Stay",
                                "length": 187000,
                            },
                        },
                    ],
                },
                {
                    "track-count": 3,
                    "tracks": [
                        {
                            "title": "Somewhere I Belong",
                            "recording": {
                                "id": self.track_mbids[2],
                                "title": "Somewhere I Belong",
                                "length": 213000,
                            },
                        },
                    ],
                },
            ],
        }

        self.album_repository = FakeAlbumRepository()
        self.musicbrainz = FakeMusicBrainzClient(self.release_data)
        self.artist_service = FakeArtistService(self.artist)
        self.track_repository = FakeTrackRepository()

        self.service = AlbumService(
            self.album_repository,
            self.musicbrainz,
            self.artist_service,
            self.track_repository,
        )

    async def test_fetches_and_persists_album_not_in_database(self):
        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["mbid"], self.album_mbid)
        self.assertEqual(result["title"], "Meteora")
        self.assertEqual(result["artist_id"], self.artist.id)
        self.assertEqual(result["artist_mbid"], self.artist_mbid)
        self.assertEqual(result["artist_name"], "Linkin Park")
        self.assertEqual(result["total_tracks"], 13)

        self.assertEqual(result["release_date"], "2003-03-25")
        self.assertIsNone(result["average_score"])
        self.assertEqual(result["review_count"], 0)

        self.assertEqual(len(self.album_repository.saved), 1)

        self.assertEqual(len(self.track_repository.sync_calls), 1)

        synced_album_id, synced_tracks = (
            self.track_repository.sync_calls[0]
        )

        self.assertEqual(
            synced_album_id,
            self.album_repository.album.id,
        )

        self.assertEqual(len(synced_tracks), 3)

        self.assertEqual(
            [track.mbid for track in synced_tracks],
            self.track_mbids,
        )

        self.assertEqual(
            [track.position for track in synced_tracks],
            [1, 2, 3],
        )

        self.assertEqual(
            [track.title for track in synced_tracks],
            [
                "Foreword",
                "Don't Stay",
                "Somewhere I Belong",
            ],
        )

        self.assertEqual(
            [track.duration_ms for track in synced_tracks],
            [13000, 187000, 213000],
        )

        self.assertEqual(
            self.musicbrainz.calls[0]["inc"],
            "artist-credits media recordings",
        )

    async def test_returns_fresh_local_album_without_release_request(self):
        local_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Meteora",
            release_date="2003-03-25",
            total_tracks=13,
            average_score=Decimal("4.8"),
            review_count=20,
            metadata_updated_at=datetime.now(timezone.utc),
        )

        self.album_repository.album = local_album

        self.track_repository.tracks_by_album[local_album.id] = [
            Track(
                mbid=self.track_mbids[0],
                album_id=local_album.id,
                title="Foreword",
                position=1,
                duration_ms=13000,
            )
        ]

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Meteora")
        self.assertEqual(result["artist_name"], "Linkin Park")
        self.assertEqual(result["average_score"], Decimal("4.8"))
        self.assertEqual(result["review_count"], 20)

        self.assertEqual(self.musicbrainz.calls, [])
        self.assertEqual(self.artist_service.by_id_calls, [self.artist.id])

        self.assertEqual(self.track_repository.sync_calls, [])

    async def test_refreshes_stale_album_preserving_aggregation(self):
        old_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Old Title",
            release_date="2000",
            total_tracks=10,
            average_score=Decimal("4.6"),
            review_count=12,
            metadata_updated_at=(
                datetime.now(timezone.utc) - timedelta(days=31)
            ),
        )

        self.album_repository.album = old_album

        self.release_data["title"] = "Updated Title"
        self.release_data["date"] = "2003-03-25"

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Updated Title")
        self.assertEqual(result["total_tracks"], 13)

        self.assertEqual(result["average_score"], Decimal("4.6"))
        self.assertEqual(result["review_count"], 12)

        self.assertEqual(
            len(self.album_repository.metadata_updates),
            1,
        )

        update_data = self.album_repository.metadata_updates[0]

        self.assertEqual(update_data["artist_id"], self.artist.id)

        self.assertEqual(len(self.track_repository.sync_calls), 1)

    async def test_raises_not_found_when_release_does_not_exist(self):
        self.musicbrainz.release_data = None

        with self.assertRaises(AlbumNotFoundException):
            await self.service.get_album_by_mbid(
                self.album_mbid
            )

        self.assertEqual(self.album_repository.saved, [])

    async def test_rejects_release_without_artist_credit(self):
        self.release_data["artist-credit"] = []

        with self.assertRaises(AlbumMetadataUnavailableException):
            await self.service.get_album_by_mbid(
                self.album_mbid
            )

        self.assertEqual(self.album_repository.saved, [])

    async def test_preserves_stale_album_when_release_has_no_data(self):
        old_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Meteora",
            release_date="2003-03-25",
            total_tracks=13,
            average_score=Decimal("4.6"),
            review_count=12,
            metadata_updated_at=(
                datetime.now(timezone.utc) - timedelta(days=31)
            ),
        )

        self.album_repository.album = old_album
        self.musicbrainz.release_data = None

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Meteora")
        self.assertEqual(result["average_score"], Decimal("4.6"))
        self.assertEqual(result["review_count"], 12)

        self.assertEqual(
            self.album_repository.metadata_updates,
            [],
        )


    async def test_syncs_tracks_for_fresh_album_without_local_tracks(self):
        local_album = Album(
            mbid=self.album_mbid,
            artist_id=self.artist.id,
            title="Meteora",
            release_date="2003-03-25",
            total_tracks=13,
            metadata_updated_at=datetime.now(timezone.utc),
        )

        self.album_repository.album = local_album

        result = await self.service.get_album_by_mbid(
            self.album_mbid
        )

        self.assertEqual(result["title"], "Meteora")

        self.assertEqual(
            len(self.musicbrainz.calls),
            1,
        )

        self.assertEqual(
            len(self.track_repository.sync_calls),
            1,
        )

        synced_tracks = self.track_repository.sync_calls[0][1]

        self.assertEqual(len(synced_tracks), 3)


if __name__ == "__main__":
    unittest.main()