from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.album.entity import Album
from src.domain.album.repository import IAlbumRepository
from src.infrastructure.database.album.mapper import AlbumMapper
from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.artist.model import ArtistModel
from src.infrastructure.database.search_utils import escape_like_query

class AlbumRepository(IAlbumRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    async def save(self, album: Album) -> Album:
        album_model = AlbumMapper.to_model(album)

        self._session.add(album_model)
        await self._session.flush()
        await self._session.refresh(album_model)

        return AlbumMapper.to_entity(album_model)

    async def get_by_id(self, album_id: UUID) -> Album | None:
        statement = select(AlbumModel).where(
            AlbumModel.id == album_id
        )

        result = await self._session.execute(statement)
        album_model = result.scalar_one_or_none()

        if album_model is None:
            return None

        return AlbumMapper.to_entity(album_model)

    async def get_by_ids(self, album_ids: list[UUID]) -> list[Album]:
        if not album_ids:
            return []

        statement = (
            select(AlbumModel)
            .where(AlbumModel.id.in_(album_ids))
            .order_by(AlbumModel.id.asc())
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def get_by_artist_ids(
        self,
        artist_ids: list[UUID],
    ) -> list[Album]:
        if not artist_ids:
            return []

        statement = (
            select(AlbumModel)
            .where(AlbumModel.artist_id.in_(artist_ids))
            .order_by(
                AlbumModel.artist_id.asc(),
                AlbumModel.release_date.desc().nulls_last(),
                AlbumModel.id.asc(),
            )
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def lock_by_ids(self, album_ids: list[UUID]) -> None:
        if not album_ids:
            return

        statement = (
            select(AlbumModel.id)
            .where(AlbumModel.id.in_(album_ids))
            .order_by(AlbumModel.id.asc())
            .with_for_update()
        )

        await self._session.execute(statement)

    async def get_by_mbid(self, mbid: str) -> Album | None:
        statement = select(AlbumModel).where(
            AlbumModel.mbid == mbid
        )

        result = await self._session.execute(statement)
        album_model = result.scalar_one_or_none()

        if album_model is None:
            return None

        return AlbumMapper.to_entity(album_model)

    async def get_by_mbids(
        self,
        albums_mbids: list[str],
    ) -> list[Album]:
        if not albums_mbids:
            return []

        statement = select(AlbumModel).where(
            AlbumModel.mbid.in_(albums_mbids)
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(album_model)
            for album_model in result.scalars().all()
        ]

    async def get_by_release_mbid(
        self,
        release_mbid: str,
    ) -> Album | None:
        statement = select(AlbumModel).where(
            AlbumModel.release_mbid == release_mbid
        )

        result = await self._session.execute(statement)
        album_model = result.scalar_one_or_none()

        if album_model is None:
            return None

        return AlbumMapper.to_entity(album_model)

    async def get_by_release_mbids(
        self,
        release_mbids: list[str],
    ) -> list[Album]:
        if not release_mbids:
            return []

        statement = select(AlbumModel).where(
            AlbumModel.release_mbid.in_(release_mbids)
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(album_model)
            for album_model in result.scalars().all()
        ]

    async def get_by_artist(
        self,
        artist_id: UUID,
    ) -> list[Album]:
        statement = (
            select(AlbumModel)
            .where(AlbumModel.artist_id == artist_id)
            .order_by(AlbumModel.release_date.desc())
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(album_model)
            for album_model in result.scalars().all()
        ]

    async def search_local(
        self,
        query: str,
        limit: int = 25,
    ) -> list[tuple[Album, str, str]]:
        normalized_query = " ".join(query.split())
        if not normalized_query:
            return []

        escaped_query = escape_like_query(normalized_query)
        pattern = f"%{escaped_query}%"
        prefix_pattern = f"{escape_like_query(normalized_query.casefold())}%"
        normalized_casefold = normalized_query.lower()

        statement = (
            select(AlbumModel, ArtistModel.name, ArtistModel.mbid)
            .join(ArtistModel, ArtistModel.id == AlbumModel.artist_id)
            .where(
                or_(
                    AlbumModel.title.ilike(pattern, escape="\\"),
                    ArtistModel.name.ilike(pattern, escape="\\"),
                )
            )
            .order_by(
                case(
                    (func.lower(AlbumModel.title) == normalized_casefold, 0),
                    else_=1,
                ),
                case(
                    (func.lower(AlbumModel.title).like(prefix_pattern, escape="\\"), 0),
                    else_=1,
                ),
                AlbumModel.title.asc(),
                AlbumModel.mbid.asc(),
            )
            .limit(limit)
        )

        result = await self._session.execute(statement)
        return [
            (AlbumMapper.to_entity(album_model), artist_name, artist_mbid)
            for album_model, artist_name, artist_mbid in result.all()
        ]

    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Album]:
        statement = (
            select(AlbumModel)
            .order_by(
                AlbumModel.average_score.desc().nulls_last(),
                AlbumModel.review_count.desc(),
                AlbumModel.title.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(album_model)
            for album_model in result.scalars().all()
        ]

    async def update_metadata(
        self,
        album_id: UUID,
        *,
        artist_id: UUID,
        title: str,
        release_date: str | None,
        total_tracks: int,
        metadata_updated_at: datetime,
        release_mbid: str | None = None,
    ) -> Album | None:
        update_values = {
            "artist_id": artist_id,
            "title": title,
            "release_date": release_date,
            "total_tracks": total_tracks,
            "metadata_updated_at": metadata_updated_at,
        }

        if release_mbid is not None:
            update_values["release_mbid"] = release_mbid

        statement = (
            update(AlbumModel)
            .where(AlbumModel.id == album_id)
            .values(**update_values)
            .returning(AlbumModel)
        )

        result = await self._session.execute(statement)
        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return AlbumMapper.to_entity(updated_model)

    async def update_aggregation(
        self,
        album_id: UUID,
        *,
        average_score: Decimal | None,
        review_count: int,
    ) -> Album | None:
        statement = (
            update(AlbumModel)
            .where(AlbumModel.id == album_id)
            .values(
                average_score=average_score,
                review_count=review_count,
            )
            .returning(AlbumModel)
        )

        result = await self._session.execute(statement)
        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return AlbumMapper.to_entity(updated_model)

    async def delete(self, album_id: UUID) -> bool:
        statement = (
            delete(AlbumModel)
            .where(AlbumModel.id == album_id)
            .returning(AlbumModel.id)
        )

        result = await self._session.execute(statement)
        deleted_id = result.scalar_one_or_none()

        return deleted_id is not None