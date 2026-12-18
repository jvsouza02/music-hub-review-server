import unittest
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.presentation.api.v1.album.deps import get_album_service
from src.presentation.api.v1.album.router import album_router
from src.presentation.api.v1.artist.deps import get_artist_service
from src.presentation.api.v1.artist.router import artist_router
from src.presentation.api.v1.track.deps import get_track_service
from src.presentation.api.v1.track.router import track_router


class CatalogRouterCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = FastAPI()
        self.app.include_router(album_router, prefix="/api/v1")
        self.app.include_router(artist_router, prefix="/api/v1")
        self.app.include_router(track_router, prefix="/api/v1")

        self.album_id = uuid4()
        self.artist_id = uuid4()
        self.track_id = uuid4()
        self.album_mbid = uuid4()
        self.release_mbid = uuid4()
        self.artist_mbid = uuid4()
        self.track_mbid = uuid4()

        self.album_service = Mock()
        self.artist_service = Mock()
        self.track_service = Mock()

        self.album_service.search_local_albums = AsyncMock(
            return_value=[self.album_search_result()]
        )
        self.album_service.search_albums = AsyncMock(
            return_value=[self.album_search_result()]
        )
        self.album_service.get_album_by_id = AsyncMock(
            return_value=self.album_response()
        )
        self.album_service.get_album_by_mbid = AsyncMock(
            return_value=self.album_details_response()
        )
        self.album_service.get_all_albums = AsyncMock(
            return_value=[self.album_response()]
        )
        self.album_service.get_albums_by_artist = AsyncMock(
            return_value=[self.album_response()]
        )

        self.artist_service.search_local_artists = AsyncMock(
            return_value=[self.artist_search_result()]
        )
        self.artist_service.search_artists = AsyncMock(
            return_value=[self.artist_search_result()]
        )
        self.artist_service.get_artist_by_id = AsyncMock(
            return_value=self.artist_response()
        )
        self.artist_service.get_artist_by_mbid = AsyncMock(
            return_value=self.artist_response()
        )
        self.artist_service.get_all_artist = AsyncMock(
            return_value=[self.artist_response()]
        )

        self.track_service.search_local_tracks = AsyncMock(
            return_value=[self.track_search_result()]
        )
        self.track_service.search_tracks = AsyncMock(
            return_value=[self.track_search_result()]
        )
        self.track_service.get_track_by_id = AsyncMock(
            return_value=self.track_response()
        )
        self.track_service.get_track_by_mbid = AsyncMock(
            return_value=self.track_details_response()
        )
        self.track_service.get_all_tracks = AsyncMock(
            return_value=[self.track_response()]
        )
        self.track_service.get_track_by_album = AsyncMock(
            return_value=[self.track_response()]
        )

        self.app.dependency_overrides[get_album_service] = lambda: self.album_service
        self.app.dependency_overrides[get_artist_service] = lambda: self.artist_service
        self.app.dependency_overrides[get_track_service] = lambda: self.track_service

        self.client = AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.app.dependency_overrides.clear()

    def album_response(self):
        return {
            "id": self.album_id,
            "mbid": str(self.album_mbid),
            "release_mbid": str(self.release_mbid),
            "artist_id": self.artist_id,
            "title": "Hybrid Theory",
            "release_date": "2000-10-24",
            "total_tracks": 12,
            "average_score": 4.5,
            "review_count": 7,
        }

    def album_details_response(self):
        return {
            **self.album_response(),
            "artist_mbid": self.artist_mbid,
            "artist_name": "Linkin Park",
        }

    def album_search_result(self):
        return {
            "mbid": self.album_mbid,
            "title": "Hybrid Theory",
            "artist_name": "Linkin Park",
            "artist_mbid": self.artist_mbid,
            "release_date": "2000-10-24",
            "total_tracks": 12,
            "average_score": 4.5,
            "review_count": 7,
        }

    def artist_response(self):
        return {
            "id": self.artist_id,
            "mbid": str(self.artist_mbid),
            "name": "Linkin Park",
            "disambiguation": None,
            "country": "US",
            "average_score": 4.5,
            "review_count": 7,
        }

    def artist_search_result(self):
        return {
            "mbid": self.artist_mbid,
            "name": "Linkin Park",
            "disambiguation": None,
            "country": "US",
            "average_score": 4.5,
            "review_count": 7,
        }

    def track_response(self):
        return {
            "id": self.track_id,
            "mbid": str(self.track_mbid),
            "album_id": self.album_id,
            "album_mbid": self.album_mbid,
            "title": "Papercut",
            "position": 1,
            "duration_ms": 184000,
            "average_score": 4.5,
            "review_count": 7,
        }

    def track_search_result(self):
        return {
            "mbid": self.track_mbid,
            "title": "Papercut",
            "artist_name": "Linkin Park",
            "album_title": "Hybrid Theory",
            "album_mbid": self.album_mbid,
            "average_score": 4.5,
            "review_count": 7,
        }

    def track_details_response(self):
        return {
            "id": self.track_id,
            "mbid": self.track_mbid,
            "album_id": self.album_id,
            "title": "Papercut",
            "artist_name": "Linkin Park",
            "album_title": "Hybrid Theory",
            "album_mbid": self.album_mbid,
            "position": 1,
            "duration_ms": 184000,
            "average_score": 4.5,
            "review_count": 7,
        }

    async def test_album_local_search_delegates_query(self):
        response = await self.client.get(
            "/api/v1/albums/search/local", params={"query": "Hybrid Theory"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["title"], "Hybrid Theory")
        self.album_service.search_local_albums.assert_awaited_once_with("Hybrid Theory")

    async def test_album_external_search_delegates_query(self):
        response = await self.client.get(
            "/api/v1/albums/search", params={"query": "Hybrid Theory"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["title"], "Hybrid Theory")
        self.album_service.search_albums.assert_awaited_once_with("Hybrid Theory")

    async def test_album_lookup_by_id_delegates_uuid(self):
        response = await self.client.get(f"/api/v1/albums/id/{self.album_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], str(self.album_id))
        self.album_service.get_album_by_id.assert_awaited_once_with(self.album_id)

    async def test_album_lookup_by_mbid_converts_uuid_to_string(self):
        response = await self.client.get(f"/api/v1/albums/mbid/{self.album_mbid}")
        self.assertEqual(response.status_code, 200)
        self.album_service.get_album_by_mbid.assert_awaited_once_with(
            str(self.album_mbid)
        )

    async def test_album_listing_forwards_pagination(self):
        response = await self.client.get(
            "/api/v1/albums/", params={"limit": 25, "offset": 10}
        )
        self.assertEqual(response.status_code, 200)
        self.album_service.get_all_albums.assert_awaited_once_with(25, 10)

    async def test_album_tracks_use_track_service(self):
        response = await self.client.get(f"/api/v1/albums/{self.album_id}/tracks")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["title"], "Papercut")
        self.track_service.get_track_by_album.assert_awaited_once_with(self.album_id)

    async def test_artist_local_search_delegates_query(self):
        response = await self.client.get(
            "/api/v1/artists/search/local", params={"query": "Linkin Park"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["name"], "Linkin Park")
        self.artist_service.search_local_artists.assert_awaited_once_with("Linkin Park")

    async def test_artist_external_search_delegates_query(self):
        response = await self.client.get(
            "/api/v1/artists/search", params={"query": "Linkin Park"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["name"], "Linkin Park")
        self.artist_service.search_artists.assert_awaited_once_with("Linkin Park")

    async def test_artist_lookup_by_id_delegates_uuid(self):
        response = await self.client.get(f"/api/v1/artists/id/{self.artist_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], str(self.artist_id))
        self.artist_service.get_artist_by_id.assert_awaited_once_with(self.artist_id)

    async def test_artist_lookup_by_mbid_delegates_identifier(self):
        response = await self.client.get(f"/api/v1/artists/mbid/{self.artist_mbid}")
        self.assertEqual(response.status_code, 200)
        self.artist_service.get_artist_by_mbid.assert_awaited_once_with(
            str(self.artist_mbid)
        )

    async def test_artist_album_listing_delegates_artist_id(self):
        response = await self.client.get(f"/api/v1/artists/{self.artist_id}/albums")
        self.assertEqual(response.status_code, 200)
        self.album_service.get_albums_by_artist.assert_awaited_once_with(self.artist_id)

    async def test_artist_listing_forwards_pagination(self):
        response = await self.client.get(
            "/api/v1/artists/", params={"limit": 30, "offset": 5}
        )
        self.assertEqual(response.status_code, 200)
        self.artist_service.get_all_artist.assert_awaited_once_with(30, 5)

    async def test_track_local_search_delegates_query(self):
        response = await self.client.get(
            "/api/v1/tracks/search/local", params={"query": "Papercut"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["title"], "Papercut")
        self.track_service.search_local_tracks.assert_awaited_once_with("Papercut")

    async def test_track_external_search_delegates_query(self):
        response = await self.client.get(
            "/api/v1/tracks/search", params={"query": "Papercut"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["title"], "Papercut")
        self.track_service.search_tracks.assert_awaited_once_with("Papercut")

    async def test_track_lookup_by_id_delegates_uuid(self):
        response = await self.client.get(f"/api/v1/tracks/id/{self.track_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], str(self.track_id))
        self.track_service.get_track_by_id.assert_awaited_once_with(self.track_id)

    async def test_track_lookup_by_mbid_converts_uuid_to_string(self):
        response = await self.client.get(f"/api/v1/tracks/mbid/{self.track_mbid}")
        self.assertEqual(response.status_code, 200)
        self.track_service.get_track_by_mbid.assert_awaited_once_with(
            str(self.track_mbid)
        )

    async def test_track_listing_forwards_pagination(self):
        response = await self.client.get(
            "/api/v1/tracks/", params={"limit": 40, "offset": 3}
        )
        self.assertEqual(response.status_code, 200)
        self.track_service.get_all_tracks.assert_awaited_once_with(40, 3)


if __name__ == "__main__":
    unittest.main()
