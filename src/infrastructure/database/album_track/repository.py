from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.album_track.entity import AlbumTrack
from src.domain.album_track.repository import IAlbumTrackRepository
from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.album_track.mapper import AlbumTrackMapper
from src.infrastructure.database.album_track.model import AlbumTrackModel

class AlbumTrackRepository(IAlbumTrackRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    async def get_by_album(
        self,
        album_id: UUID,
    ) -> list[AlbumTrack]:
        statement = (
            select(AlbumTrackModel)
            .where(AlbumTrackModel.album_id == album_id)
            .order_by(AlbumTrackModel.position.asc())
        )

        result = await self._session.execute(statement)

        return [
            AlbumTrackMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def get_by_track(
        self,
        track_id: UUID,
    ) -> list[AlbumTrack]:
        statement = (
            select(AlbumTrackModel)
            .where(AlbumTrackModel.track_id == track_id)
            .order_by(
                AlbumTrackModel.album_id.asc(),
                AlbumTrackModel.position.asc(),
            )
        )

        result = await self._session.execute(statement)

        return [
            AlbumTrackMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def get_by_albums(
        self,
        album_ids: list[UUID],
    ) -> list[AlbumTrack]:
        if not album_ids:
            return []

        statement = (
            select(AlbumTrackModel)
            .where(AlbumTrackModel.album_id.in_(album_ids))
            .order_by(
                AlbumTrackModel.album_id.asc(),
                AlbumTrackModel.position.asc(),
            )
        )

        result = await self._session.execute(statement)

        return [
            AlbumTrackMapper.to_entity(model)
            for model in result.scalars().all()
        ]

    async def replace_for_album(
        self,
        album_id: UUID,
        associations: list[AlbumTrack],
    ) -> None:
        if any(
            association.album_id != album_id
            for association in associations
        ):
            raise ValueError(
                "All associations must belong to the specified album."
            )

        positions = [
            association.position
            for association in associations
        ]

        if any(position < 1 for position in positions):
            raise ValueError(
                "Album track positions must be positive."
            )

        if len(positions) != len(set(positions)):
            raise ValueError(
                "Album track positions must be unique."
            )

        if any(
            association.medium_position < 1
            for association in associations
        ):
            raise ValueError(
                "Medium positions must be positive."
            )

        lock_statement = (
            select(AlbumModel.id)
            .where(AlbumModel.id == album_id)
            .with_for_update()
        )

        lock_result = await self._session.execute(lock_statement)

        if lock_result.scalar_one_or_none() is None:
            raise ValueError(
                f"Album {album_id} does not exist."
            )

        delete_statement = (
            delete(AlbumTrackModel)
            .where(AlbumTrackModel.album_id == album_id)
        )

        await self._session.execute(delete_statement)

        if associations:
            models = [
                AlbumTrackMapper.to_model(association)
                for association in associations
            ]

            self._session.add_all(models)
            await self._session.flush()