from src.domain.artist.repository import IArtistRepository
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete
from src.infrastructure.database.artist.mapper import ArtistMapper
from src.infrastructure.database.artist.model import ArtistModel
from src.domain.artist.entity import Artist
from sqlalchemy.exc import DBAPIError
from uuid import UUID
from datetime import datetime
from decimal import Decimal


class ArtistRepository(IArtistRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    async def save(self, artist: Artist) -> Artist:
        artist_model = ArtistMapper.to_model(artist)

        try:
            self._session.add(artist_model)
            await self._session.commit()
        except DBAPIError as error:
            await self._session.rollback()
            raise error

        return ArtistMapper.to_entity(artist_model)


    async def get_by_id(self, artist_id: UUID) -> Artist | None:
        statement = select(ArtistModel).where(ArtistModel.id == artist_id)

        result = await self._session.execute(statement)
        artist_model = result.scalar_one_or_none()

        if artist_model is None:
            return None

        return ArtistMapper.to_entity(artist_model)


    async def get_by_mbid(self, artist_mbid: str) -> Artist | None:
        statement = select(ArtistModel).where(ArtistModel.mbid == artist_mbid)

        result = await self._session.execute(statement)
        artist_model = result.scalar_one_or_none()

        if artist_model is None:
            return None

        return ArtistMapper.to_entity(artist_model)


    async def get_by_mbids(self, artist_mbids: list[str]) -> list[Artist]:
        if not artist_mbids:
            return []

        statement = (
            select(ArtistModel)
            .where(ArtistModel.mbid.in_(artist_mbids))
        )

        result = await self._session.execute(statement)

        return [
            ArtistMapper.to_entity(artist)
            for artist in result.scalars().all()
        ]
    

    async def get_all(self, limit: int = 20, offset: int = 0) -> list[Artist]:
        statement = (
            select(ArtistModel)
            .order_by(ArtistModel.average_score.desc())
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [ArtistMapper.to_entity(artist) for artist in result.scalars().all()]
    

    async def update_metadata(
        self,
        artist_id: UUID,
        *,
        name: str,
        disambiguation: str | None,
        country: str | None,
        metadata_updated_at: datetime,
    ) -> Artist | None:
        statement = (
            update(ArtistModel)
            .where(ArtistModel.id == artist_id)
            .values(
                name=name,
                disambiguation=disambiguation,
                country=country,
                metadata_updated_at=metadata_updated_at
            )
            .returning(ArtistModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_data = result.scalar_one_or_none()

        if updated_data is None:
            return None

        return ArtistMapper.to_entity(updated_data)
    

    async def update_aggregation(
        self,
        artist_id: UUID,
        *,
        average_score: Decimal | None,
        review_count: int,
    ) -> Artist | None:
        statement = (
            update(ArtistModel)
            .where(ArtistModel.id == artist_id)
            .values(
                average_score=average_score,
                review_count=review_count
            )
            .returning(ArtistModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_data = result.scalar_one_or_none()

        if updated_data is None:
            return None

        return ArtistMapper.to_entity(updated_data)


    async def delete(self, artist_id: UUID) -> bool:
        statement = (
            delete(ArtistModel)
            .where(ArtistModel.id == artist_id)
            .returning(ArtistModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        return result.rowcount > 0