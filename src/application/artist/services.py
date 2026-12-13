import logging
import time
from uuid import UUID

from src.application.interfaces.musicbrainz_client import IMusicBrainzClient
from src.application.musicbrainz_search import build_fielded_phrase_query
from src.domain.artist.entity import Artist
from src.domain.artist.exceptions import ArtistNotFoundException
from src.domain.artist.repository import IArtistRepository

logger = logging.getLogger(__name__)


class ArtistService:
    def __init__(
        self,
        artist_repository: IArtistRepository,
        musicbrainz_client: IMusicBrainzClient
    ):
        self._artist_repository = artist_repository
        self._musicbrainz_client = musicbrainz_client


    async def get_artist_by_id(self, artist_id: UUID) -> Artist:
        artist = await self._artist_repository.get_by_id(artist_id)

        if artist is None:
            raise ArtistNotFoundException()

        return artist


    async def get_artist_by_mbid(self, artist_mbid: str) -> Artist:
        artist = await self._artist_repository.get_by_mbid(artist_mbid)

        if artist is None:
            artist_data = await self._musicbrainz_client.get_artist(
                artist_mbid
            )

            if (
                not artist_data
                or not isinstance(artist_data.get("id"), str)
                or not isinstance(artist_data.get("name"), str)
                or not artist_data["name"].strip()
                or artist_data["id"].casefold() != artist_mbid.casefold()
            ):
                raise ArtistNotFoundException()

            new_artist = Artist(
                mbid=artist_data["id"],
                name=artist_data["name"],
                disambiguation=artist_data.get("disambiguation"),
                country=artist_data.get("country"),
            )

            return await self._artist_repository.save(new_artist)

        if not artist.is_stale():
            return artist

        artist_data = await self._musicbrainz_client.get_artist(
            artist_mbid
        )

        if (
            not artist_data
            or not isinstance(artist_data.get("id"), str)
            or not isinstance(artist_data.get("name"), str)
            or not artist_data["name"].strip()
            or artist_data["id"].casefold() != artist_mbid.casefold()
        ):
            return artist

        refreshed_artist = artist.refresh_metadata(
            name=artist_data["name"],
            disambiguation=artist_data.get("disambiguation"),
            country=artist_data.get("country"),
        )

        updated_artist = await self._artist_repository.update_metadata(
            artist.id,
            name=refreshed_artist.name,
            disambiguation=refreshed_artist.disambiguation,
            country=refreshed_artist.country,
            metadata_updated_at=refreshed_artist.metadata_updated_at,
        )

        return updated_artist or refreshed_artist


    async def search_local_artists(self, query: str) -> list[dict]:
        started_at = time.perf_counter()
        normalized_query = " ".join(query.split())
        if not normalized_query:
            return []

        artists = await self._artist_repository.search_local(
            normalized_query,
            limit=25,
        )

        logger.info(
            "Catalog local search completed entity=artist result_count=%d total_ms=%.1f",
            len(artists),
            (time.perf_counter() - started_at) * 1_000,
        )

        return [
            {
                "mbid": artist.mbid,
                "name": artist.name,
                "disambiguation": artist.disambiguation,
                "country": artist.country,
                "average_score": (
                    float(artist.average_score)
                    if artist.average_score is not None
                    else None
                ),
                "review_count": artist.review_count,
            }
            for artist in artists
        ]


    async def search_artists(self, query: str) -> list[dict]:
        normalized_query = " ".join(query.split())

        if not normalized_query:
            return []

        search_query = build_fielded_phrase_query(
            normalized_query,
            fields=("artist", "alias", "sortname"),
        )

        started_at = time.perf_counter()
        mbz_results = await self._musicbrainz_client.search(
            query=search_query,
            entity_type="artist",
            limit=25
        )

        if not mbz_results:
            logger.info(
                "Catalog search completed entity=artist result_count=0 total_ms=%.1f",
                (time.perf_counter() - started_at) * 1_000,
            )
            return []

        mbids = [
            item["id"]
            for item in mbz_results
            if item.get("id")
        ]

        if not mbids:
            logger.info(
                "Catalog search completed entity=artist result_count=0 total_ms=%.1f",
                (time.perf_counter() - started_at) * 1_000,
            )
            return []

        local_artists = await self._artist_repository.get_by_mbids(mbids)

        local_artists_map = {
            artist.mbid.lower(): artist
            for artist in local_artists
        }

        results = []

        for item in mbz_results:
            mbid = item.get("id")
            name = item.get("name")

            if not mbid or not name:
                continue

            local_artist = local_artists_map.get(mbid.lower())

            results.append({
                "mbid": mbid,
                "name": name,
                "disambiguation": item.get("disambiguation"),
                "country": item.get("country"),
                "average_score": (
                    float(local_artist.average_score)
                    if local_artist and local_artist.average_score is not None
                    else None
                ),
                "review_count": (
                    local_artist.review_count
                    if local_artist
                    else 0
                ),
            })

        exact_matches = [
            result
            for result in results
            if normalized_query.casefold() in result["name"].casefold()
        ]
        if exact_matches:
            results = exact_matches

        logger.info(
            "Catalog search completed entity=artist result_count=%d "
            "total_ms=%.1f exact_match_filter=%s",
            len(results),
            (time.perf_counter() - started_at) * 1_000,
            bool(exact_matches),
        )

        return results


    async def get_all_artist(self, limit: int, offset = 0) -> list[Artist]:
        return await self._artist_repository.get_all(limit, offset)

