import unittest
from typing import cast
from uuid import uuid4

from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.application.track.services import TrackService
from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository


class FakeTrackRepository:
    def __init__(self):
        self.track_by_id = None
        self.tracks_by_mbid = {}
        self.all_tracks = []
        self.tracks_by_album = {}

    async def get_by_album_with_album_mbid(self, album_id):
        return self.tracks_by_album.get(album_id, [])

    async def get_by_id_with_album_mbid(self, track_id):
        if self.track_by_id is None:
            return None

        track, album_mbid = self.track_by_id

        if track.id != track_id:
            return None

        return track, album_mbid

    async def get_by_mbids_with_album_mbids(self, mbids):
        return [
            self.tracks_by_mbid[mbid] for mbid in mbids if mbid in self.tracks_by_mbid
        ]

    async def get_all_with_album_mbids(self, limit, offset):
        return self.all_tracks[offset : offset + limit]


class FakeMusicBrainzClient:
    def __init__(self):
        self.search_results = []
        self.recordings = {}
        self.search_calls = []

    async def search(self, **kwargs):
        self.search_calls.append(kwargs)
        return self.search_results

    async def get_recording(self, mbid, inc=None):
        return self.recordings.get(mbid)


def make_track():
    return Track(
        mbid=str(uuid4()),
        album_id=uuid4(),
        title="Test Track",
        position=1,
        duration_ms=180000,
    )


class TrackServiceAlbumMbidTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.repository = FakeTrackRepository()
        self.musicbrainz = FakeMusicBrainzClient()

        self.service = TrackService(
            cast(ITrackRepository, self.repository),
            cast(IMusicBrainzClient, self.musicbrainz),
        )

    async def test_get_track_by_id_includes_album_mbid(self):
        track = make_track()
        album_mbid = uuid4()

        self.repository.track_by_id = (track, str(album_mbid))

        result = await self.service.get_track_by_id(track.id)

        self.assertEqual(result["album_mbid"], str(album_mbid))
        self.assertEqual(result["mbid"], track.mbid)

    async def test_get_all_tracks_includes_album_mbid(self):
        track = make_track()
        album_mbid = str(uuid4())

        self.repository.all_tracks = [(track, album_mbid)]

        result = await self.service.get_all_tracks(
            limit=20,
            offset=0,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["album_mbid"], album_mbid)

    async def test_search_prefers_album_associated_in_database(self):
        track = make_track()

        local_album_mbid = str(uuid4())
        musicbrainz_album_mbid = str(uuid4())

        self.repository.tracks_by_mbid[track.mbid] = (
            track,
            local_album_mbid,
        )

        self.musicbrainz.search_results = [
            {
                "id": track.mbid,
                "title": "Test Track",
                "artist-credit": [{"name": "Test Artist"}],
                "releases": [
                    {
                        "id": musicbrainz_album_mbid,
                        "title": "MusicBrainz Album",
                        "release-group": {"id": str(uuid4())},
                    }
                ],
            }
        ]

        result = await self.service.search_tracks("Test Track")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["album_mbid"], local_album_mbid)

    async def test_search_uses_musicbrainz_album_when_track_is_not_local(self):
        track_mbid = str(uuid4())
        release_mbid = str(uuid4())
        release_group_mbid = str(uuid4())

        self.musicbrainz.search_results = [
            {
                "id": track_mbid,
                "title": "External Track",
                "artist-credit": [{"name": "External Artist"}],
                "releases": [
                    {
                        "id": release_mbid,
                        "title": "External Album",
                        "release-group": {"id": release_group_mbid},
                    }
                ],
            }
        ]

        result = await self.service.search_tracks("External Track")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["album_mbid"], release_group_mbid)
        self.assertNotEqual(result[0]["album_mbid"], release_mbid)

    async def test_track_details_prefers_local_album(self):
        track = make_track()

        local_album_mbid = str(uuid4())
        musicbrainz_album_mbid = str(uuid4())

        self.repository.tracks_by_mbid[track.mbid] = (
            track,
            local_album_mbid,
        )

        self.musicbrainz.recordings[track.mbid] = {
            "id": track.mbid,
            "title": track.title,
            "artist-credit": [],
            "releases": [
                {
                    "id": musicbrainz_album_mbid,
                    "title": "MusicBrainz Album",
                }
            ],
        }

        result = await self.service.get_track_by_mbid(track.mbid)

        self.assertEqual(result["album_mbid"], local_album_mbid)

    async def test_track_details_uses_release_group_mbid_for_external_track(self):
        track_mbid = str(uuid4())
        release_mbid = str(uuid4())
        release_group_mbid = str(uuid4())

        self.musicbrainz.recordings[track_mbid] = {
            "id": track_mbid,
            "title": "External Track",
            "artist-credit": [],
            "releases": [
                {
                    "id": release_mbid,
                    "title": "External Album",
                    "release-group": {"id": release_group_mbid},
                }
            ],
        }

        result = await self.service.get_track_by_mbid(track_mbid)

        self.assertEqual(result["album_mbid"], release_group_mbid)
        self.assertNotEqual(result["album_mbid"], release_mbid)

    async def test_blank_search_does_not_call_musicbrainz(self):
        result = await self.service.search_tracks("   !!!   ")

        self.assertEqual(result, [])
        self.assertEqual(self.musicbrainz.search_calls, [])

    async def test_track_search_normalizes_repeated_whitespace(self):
        single_space_query = self.service._build_smart_query("In the End")
        repeated_space_query = self.service._build_smart_query("  In   the    End  ")

        self.assertEqual(single_space_query, repeated_space_query)
        self.assertIn('recording:"In the End"', single_space_query)
        self.assertIn('artistname:"In the End"', single_space_query)

    async def test_track_search_prefers_exact_artist_matches(self):
        matching_mbid = str(uuid4())
        unrelated_mbid = str(uuid4())
        self.musicbrainz.search_results = [
            {
                "id": unrelated_mbid,
                "title": "The Summoning (Cover)",
                "artist-credit": [{"name": "Anthony Vincent"}],
                "releases": [{"title": "Pompeii"}],
            },
            {
                "id": matching_mbid,
                "title": "The Summoning",
                "artist-credit": [{"name": "Sleep Token"}],
                "releases": [{"title": "Take Me Back to Eden"}],
            },
        ]

        results = await self.service.search_tracks("Sleep Token")

        self.assertEqual([item["mbid"] for item in results], [matching_mbid])

    async def test_track_search_does_not_mislabel_release_mbid_as_release_group(self):
        track_mbid = str(uuid4())
        release_mbid = str(uuid4())

        self.musicbrainz.search_results = [
            {
                "id": track_mbid,
                "title": "External Track",
                "artist-credit": [{"name": "External Artist"}],
                "releases": [{"id": release_mbid, "title": "External Album"}],
            }
        ]

        result = await self.service.search_tracks("External Track")

        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0]["album_mbid"])

    async def test_get_tracks_by_album_includes_album_mbid(self):
        track = make_track()
        album_mbid = str(uuid4())

        self.repository.tracks_by_album[track.album_id] = [(track, album_mbid)]

        result = await self.service.get_track_by_album(track.album_id)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["mbid"], track.mbid)
        self.assertEqual(result[0]["album_mbid"], album_mbid)
        self.assertEqual(result[0]["title"], track.title)
