from src.domain.track.repository import ITrackRepository
from sqlalchemy.ext.asyncio import AsyncSession
from src.domain.track.entity import Track
from src.infrastructure.database.track.mapper import TrackMapper
from src.infrastructure.database.track.model import TrackModel
from src.infrastructure.database.album.model import AlbumModel
from sqlalchemy.exc import DBAPIError
from decimal import Decimal
from datetime import datetime
from uuid import UUID
from sqlalchemy import select, update, delete


class TrackRepository(ITrackRepository):
    def __init__(self, session: AsyncSession):
        self._session = session


    async def save(self, track: Track) -> Track:
        track_model = TrackMapper.to_model(track)

        try: 
            self._session.add(track_model)
            await self._session.commit()
        except DBAPIError as error:
            await self._session.rollback()
            raise error

        return TrackMapper.to_entity(track_model)


    async def get_by_id(self, track_id: UUID) -> Track | None:
        statement = select(TrackModel).where(TrackModel.id == track_id)

        result = await self._session.execute(statement)
        track_model = result.scalar_one_or_none()

        if not track_model:
            return None

        return TrackMapper.to_entity(track_model)


    async def get_by_id_with_album_mbid(self, track_id: UUID) -> tuple[Track, str] | None:
        statement = (
            select(TrackModel, AlbumModel.mbid)
            .join(
                AlbumModel,
                TrackModel.album_id == AlbumModel.id
            )
            .where(TrackModel.id == track_id)
        )

        result = await self._session.execute(statement)
        result = result.one_or_none()

        if result is None:
            return None

        track_model, album_mbid = result
        
        return TrackMapper.to_entity(track_model), album_mbid

    async def get_by_mbid(self, mbid: str) -> Track | None:
        statement = select(TrackModel).where(TrackModel.mbid == mbid)

        result = await self._session.execute(statement)
        track_model = result.scalar_one_or_none()

        if not track_model:
            return None

        return TrackMapper.to_entity(track_model)


    async def get_by_mbids(self, mbids: list[str]) -> list[Track]:
        if not mbids:
            return []

        statement = select(TrackModel).where(TrackModel.mbid.in_(mbids))
        result = await self._session.execute(statement)
        
        return [TrackMapper.to_entity(track) for track in result.scalars().all()]


    async def get_by_mbids_with_album_mbids(self, mbids: list[str]) -> list[tuple[Track, str]]:
        if not mbids:
            return []

        statement = (
            select(TrackModel, AlbumModel.mbid)
            .join(
                AlbumModel,
                TrackModel.album_id == AlbumModel.id
            )
            .where(
                TrackModel.mbid.in_(mbids)
            )
        )

        result = await self._session.execute(statement)

        return [
            (TrackMapper.to_entity(track_model), album_mbid)
            for track_model, album_mbid in result.all()
        ]

    async def get_by_album(self, album_id: UUID) -> list[Track]:
        statement = select(TrackModel).where(TrackModel.album_id == album_id)

        result = await self._session.execute(statement)
        
        return [TrackMapper.to_entity(track) for track in result.scalars().all()]


    async def get_all(self, limit: int = 20, offset: int = 0) -> list[Track]:
        statement = (
            select(TrackModel)
            .order_by(TrackModel.average_score.desc())
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [TrackMapper.to_entity(track) for track in result.scalars().all()]


    async def get_all_with_album_mbids(
            self, limit: int = 20, offset: int = 0
    ) -> list[tuple[Track, str]]:
        statement = (
            select(TrackModel, AlbumModel.mbid)
            .join(
                AlbumModel,
                TrackModel.album_id == AlbumModel.id
            )
            .order_by(TrackModel.average_score.desc())
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            (TrackMapper.to_entity(track_model), album_mbid)
            for track_model, album_mbid in result.all()
        ]
    

    async def update_metadata(
        self,
        track_id: UUID,
        *,
        title: str,
        position: int,
        duration_ms: int | None,
        metadata_updated_at: datetime,
    ) -> Track | None:
        statement = (
            update(TrackModel)
            .where(TrackModel.id == track_id)
            .values(
                title=title,
                position=position,
                duration_ms=duration_ms,
                metadata_updated_at=metadata_updated_at,
            )
            .returning(TrackModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_data = result.scalar_one_or_none()

        if updated_data is None:
            return None

        return TrackMapper.to_entity(updated_data)
    

    async def update_aggregation(
        self,
        track_id: UUID,
        *,
        average_score: Decimal | None,
        review_count: int,
    ) -> Track | None:
        statement = (
            update(TrackModel)
            .where(TrackModel.id == track_id)
            .values(
                average_score=average_score,
                review_count=review_count
            )
            .returning(TrackModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_data = result.scalar_one_or_none()

        if updated_data is None:
            return None

        return TrackMapper.to_entity(updated_data)


    async def delete(self, track_id: UUID) -> bool:
        statement = (
            delete(TrackModel)
            .where(TrackModel.id == track_id)
            .returning(TrackModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        return result.rowcount > 0