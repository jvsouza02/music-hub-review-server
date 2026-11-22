from src.domain.album.repository import IAlbumRepository
from src.domain.album.entity import Album
from src.infrastructure.database.album.mapper import AlbumMapper
from src.infrastructure.database.album.model import AlbumModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import DBAPIError
from sqlalchemy import select, update, delete
from uuid import UUID
from datetime import datetime
from decimal import Decimal

class AlbumRepository(IAlbumRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    async def save(self, album: Album) -> Album:
        album_model = AlbumMapper.to_model(album)

        try:
            self._session.add(album_model)
            await self._session.commit()
        except DBAPIError as error:
            await self._session.rollback()
            raise error

        return AlbumMapper.to_entity(album_model)


    async def get_by_id(self, album_id: UUID) -> Album | None:
        statement = select(AlbumModel).where(AlbumModel.id == album_id)

        result = await self._session.execute(statement)
        album_model = result.scalar_one_or_none()

        if not album_model:
            return None

        return AlbumMapper.to_entity(album_model)


    async def get_by_mbid(self, mbid: str) -> Album | None:
        statement = select(AlbumModel).where(AlbumModel.mbid == mbid)

        result = await self._session.execute(statement)
        album_model = result.scalar_one_or_none()

        if not album_model:
            return None

        return AlbumMapper.to_entity(album_model)


    async def get_by_mbids(self, albums_mbids: list[str]) -> list[Album]:
        if not albums_mbids:
            return []

        statement = (
            select(AlbumModel)
            .where(AlbumModel.mbid.in_(albums_mbids))
        )

        result = await self._session.execute(statement)

        return [
            AlbumMapper.to_entity(album)
            for album in result.scalars().all()
        ]


    async def get_by_artist(self, artist_id: UUID) -> list[Album]:
        statement = (
            select(AlbumModel)
            .where(AlbumModel.artist_id == artist_id)
            .order_by(AlbumModel.release_date.desc())
        )

        result = await self._session.execute(statement)

        return [AlbumMapper.to_entity(album) for album in result.scalars().all()]


    async def get_all(self, limit: int = 20, offset: int = 0) -> list[Album]:
        statement = (
            select(AlbumModel)
            .order_by(AlbumModel.average_score.desc())
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [AlbumMapper.to_entity(album) for album in result.scalars().all()]


    async def update_metadata(
        self,
        album_id: UUID,
        *,
        artist_id: UUID,
        title: str,
        release_date: str | None,
        total_tracks: int,
        metadata_updated_at: datetime,
    ) -> Album | None:
        statement = (
            update(AlbumModel)
            .where(AlbumModel.id == album_id)
            .values(
                artist_id=artist_id,
                title=title,
                release_date=release_date,
                total_tracks=total_tracks,
                metadata_updated_at=metadata_updated_at,
            )
            .returning(AlbumModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_data = result.scalar_one_or_none()

        if updated_data is None:
            return None

        return AlbumMapper.to_entity(updated_data)
    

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
                review_count=review_count
            )
            .returning(AlbumModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_data = result.scalar_one_or_none()

        if updated_data is None:
            return None

        return AlbumMapper.to_entity(updated_data)
    

    async def delete(self, album_id: UUID) -> bool:
        statement = (
            delete(AlbumModel)
            .where(AlbumModel.id == album_id)
            .returning(AlbumModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        return result.rowcount > 0