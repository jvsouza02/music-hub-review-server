from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.artist.entity import Artist
from src.domain.artist.repository import IArtistRepository
from src.infrastructure.database.artist.mapper import ArtistMapper
from src.infrastructure.database.artist.model import ArtistModel
from src.infrastructure.database.search_utils import escape_like_query

class ArtistRepository(IArtistRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    async def save(self, artist: Artist) -> Artist:
        artist_model = ArtistMapper.to_model(artist)

        self._session.add(artist_model)
        await self._session.flush()
        await self._session.refresh(artist_model)

        return ArtistMapper.to_entity(artist_model)

    async def get_by_id(self, artist_id: UUID) -> Artist | None:
        statement = select(ArtistModel).where(
            ArtistModel.id == artist_id
        )

        result = await self._session.execute(statement)
        artist_model = result.scalar_one_or_none()

        if artist_model is None:
            return None

        return ArtistMapper.to_entity(artist_model)

    async def get_by_ids(self, artist_ids: list[UUID]) -> list[Artist]:
        if not artist_ids:
            return []

        statement = (
            select(ArtistModel)
            .where(ArtistModel.id.in_(artist_ids))
            .order_by(ArtistModel.id.asc())
        )

        result = await self._session.execute(statement)

        return [
            ArtistMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def lock_by_ids(self, artist_ids: list[UUID]) -> None:
        if not artist_ids:
            return

        statement = (
            select(ArtistModel.id)
            .where(ArtistModel.id.in_(artist_ids))
            .order_by(ArtistModel.id.asc())
            .with_for_update()
        )

        await self._session.execute(statement)

    async def get_by_mbid(self, artist_mbid: str) -> Artist | None:
        statement = select(ArtistModel).where(
            ArtistModel.mbid == artist_mbid
        )

        result = await self._session.execute(statement)
        artist_model = result.scalar_one_or_none()

        if artist_model is None:
            return None

        return ArtistMapper.to_entity(artist_model)

    async def get_by_mbids(
        self,
        artist_mbids: list[str],
    ) -> list[Artist]:
        if not artist_mbids:
            return []

        statement = select(ArtistModel).where(
            ArtistModel.mbid.in_(artist_mbids)
        )

        result = await self._session.execute(statement)

        return [
            ArtistMapper.to_entity(artist_model)
            for artist_model in result.scalars().all()
        ]

    async def search_local(
        self,
        query: str,
        limit: int = 25,
    ) -> list[Artist]:
        normalized_query = " ".join(query.split())
        if not normalized_query:
            return []

        escaped_query = escape_like_query(normalized_query)
        pattern = f"%{escaped_query}%"
        prefix_pattern = f"{escape_like_query(normalized_query.casefold())}%"
        normalized_casefold = normalized_query.lower()

        statement = (
            select(ArtistModel)
            .where(ArtistModel.name.ilike(pattern, escape="\\"))
            .order_by(
                case(
                    (func.lower(ArtistModel.name) == normalized_casefold, 0),
                    else_=1,
                ),
                case(
                    (func.lower(ArtistModel.name).like(prefix_pattern, escape="\\"), 0),
                    else_=1,
                ),
                ArtistModel.name.asc(),
            )
            .limit(limit)
        )

        result = await self._session.execute(statement)
        return [
            ArtistMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Artist]:
        statement = (
            select(ArtistModel)
            .order_by(
                ArtistModel.average_score.desc().nulls_last(),
                ArtistModel.review_count.desc(),
                ArtistModel.name.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            ArtistMapper.to_entity(artist_model)
            for artist_model in result.scalars().all()
        ]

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
                metadata_updated_at=metadata_updated_at,
            )
            .returning(ArtistModel)
        )

        result = await self._session.execute(statement)
        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return ArtistMapper.to_entity(updated_model)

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
                review_count=review_count,
            )
            .returning(ArtistModel)
        )

        result = await self._session.execute(statement)
        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return ArtistMapper.to_entity(updated_model)

    async def delete(self, artist_id: UUID) -> bool:
        statement = (
            delete(ArtistModel)
            .where(ArtistModel.id == artist_id)
            .returning(ArtistModel.id)
        )

        result = await self._session.execute(statement)
        deleted_id = result.scalar_one_or_none()

        return deleted_id is not None