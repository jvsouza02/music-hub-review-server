from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository
from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.album_track.model import AlbumTrackModel
from src.infrastructure.database.track.mapper import TrackMapper
from src.infrastructure.database.track.model import TrackModel


class TrackRepository(ITrackRepository):
    def __init__(self, session: AsyncSession):
        self._session = session

    @staticmethod
    def _contextualize(
        track_model: TrackModel,
        album_id: UUID,
        position: int,
    ) -> Track:
        track = TrackMapper.to_entity(track_model)

        return track.model_copy(
            update={
                "album_id": album_id,
                "position": position,
            }
        )

    async def save(self, track: Track) -> Track:
        values = {
            "id": track.id,
            "mbid": track.mbid,
            "title": track.title,
            "duration_ms": track.duration_ms,
            "average_score": track.average_score,
            "review_count": track.review_count,
            "metadata_updated_at": track.metadata_updated_at,
        }

        insert_statement = pg_insert(TrackModel).values(**values)

        statement = insert_statement.on_conflict_do_update(
            index_elements=[TrackModel.mbid],
            set_={
                "title": insert_statement.excluded.title,
                "duration_ms": insert_statement.excluded.duration_ms,
                "metadata_updated_at": (
                    insert_statement.excluded.metadata_updated_at
                ),
            },
        ).returning(TrackModel)

        try:
            result = await self._session.execute(statement)
            track_model = result.scalar_one()

            # Transitional compatibility for callers still using
            # Track as an album-specific object.
            if track.album_id is not None and track.position is not None:
                association_statement = (
                    pg_insert(AlbumTrackModel)
                    .values(
                        id=uuid4(),
                        album_id=track.album_id,
                        track_id=track_model.id,
                        position=track.position,
                        medium_position=1,
                        track_number=str(track.position),
                    )
                    .on_conflict_do_nothing(
                        index_elements=[
                            AlbumTrackModel.album_id,
                            AlbumTrackModel.position,
                        ]
                    )
                )

                await self._session.execute(association_statement)

            await self._session.commit()

        except Exception:
            await self._session.rollback()
            raise

        saved_track = TrackMapper.to_entity(track_model)

        if track.album_id is not None and track.position is not None:
            return saved_track.model_copy(
                update={
                    "album_id": track.album_id,
                    "position": track.position,
                }
            )

        return saved_track

    async def save_many(self, tracks: list[Track]) -> list[Track]:
        unique_tracks_by_mbid: dict[str, Track] = {}

        for track in tracks:
            unique_tracks_by_mbid.setdefault(track.mbid, track)

        if not unique_tracks_by_mbid:
            return []

        saved_tracks_by_mbid: dict[str, Track] = {}

        try:
            for mbid, track in unique_tracks_by_mbid.items():
                values = {
                    "id": track.id,
                    "mbid": track.mbid,
                    "title": track.title,
                    "duration_ms": track.duration_ms,
                    "average_score": track.average_score,
                    "review_count": track.review_count,
                    "metadata_updated_at": track.metadata_updated_at,
                }

                insert_statement = pg_insert(TrackModel).values(**values)

                statement = (
                    insert_statement
                    .on_conflict_do_update(
                        index_elements=[TrackModel.mbid],
                        set_={
                            "title": insert_statement.excluded.title,
                            "duration_ms": (
                                insert_statement.excluded.duration_ms
                            ),
                            "metadata_updated_at": (
                                insert_statement.excluded.metadata_updated_at
                            ),
                        },
                    )
                    .returning(TrackModel)
                )

                result = await self._session.execute(statement)
                saved_model = result.scalar_one()

                saved_tracks_by_mbid[mbid] = TrackMapper.to_entity(
                    saved_model
                )

            await self._session.commit()

        except Exception:
            await self._session.rollback()
            raise

        return list(saved_tracks_by_mbid.values())

    async def get_by_id(self, track_id: UUID) -> Track | None:
        statement = select(TrackModel).where(
            TrackModel.id == track_id
        )

        result = await self._session.execute(statement)
        track_model = result.scalar_one_or_none()

        if track_model is None:
            return None

        return TrackMapper.to_entity(track_model)

    async def get_by_id_with_album_mbid(
        self,
        track_id: UUID,
    ) -> tuple[Track, str] | None:
        statement = (
            select(
                TrackModel,
                AlbumTrackModel.album_id,
                AlbumTrackModel.position,
                AlbumModel.mbid,
            )
            .join(
                AlbumTrackModel,
                AlbumTrackModel.track_id == TrackModel.id,
            )
            .join(
                AlbumModel,
                AlbumModel.id == AlbumTrackModel.album_id,
            )
            .where(TrackModel.id == track_id)
            .order_by(
                AlbumModel.release_date.asc().nulls_last(),
                AlbumModel.mbid.asc(),
                AlbumTrackModel.position.asc(),
            )
            .limit(1)
        )

        result = await self._session.execute(statement)
        row = result.first()

        if row is None:
            return None

        track_model, album_id, position, album_mbid = row

        return (
            self._contextualize(
                track_model,
                album_id,
                position,
            ),
            album_mbid,
        )

    async def get_by_mbid(self, mbid: str) -> Track | None:
        statement = select(TrackModel).where(
            TrackModel.mbid == mbid
        )

        result = await self._session.execute(statement)
        track_model = result.scalar_one_or_none()

        if track_model is None:
            return None

        return TrackMapper.to_entity(track_model)

    async def get_by_mbids(self, mbids: list[str]) -> list[Track]:
        if not mbids:
            return []

        statement = select(TrackModel).where(
            TrackModel.mbid.in_(mbids)
        )

        result = await self._session.execute(statement)

        return [
            TrackMapper.to_entity(track_model)
            for track_model in result.scalars().all()
        ]

    async def get_by_mbids_with_album_mbids(
        self,
        mbids: list[str],
    ) -> list[tuple[Track, str]]:
        if not mbids:
            return []

        statement = (
            select(
                TrackModel,
                AlbumTrackModel.album_id,
                AlbumTrackModel.position,
                AlbumModel.mbid,
            )
            .join(
                AlbumTrackModel,
                AlbumTrackModel.track_id == TrackModel.id,
            )
            .join(
                AlbumModel,
                AlbumModel.id == AlbumTrackModel.album_id,
            )
            .where(TrackModel.mbid.in_(mbids))
            .order_by(
                AlbumModel.release_date.asc().nulls_last(),
                AlbumModel.mbid.asc(),
                AlbumTrackModel.position.asc(),
            )
        )

        result = await self._session.execute(statement)

        first_association_by_mbid = {}

        for track_model, album_id, position, album_mbid in result.all():
            if track_model.mbid in first_association_by_mbid:
                continue

            first_association_by_mbid[track_model.mbid] = (
                self._contextualize(
                    track_model,
                    album_id,
                    position,
                ),
                album_mbid,
            )

        return [
            first_association_by_mbid[mbid]
            for mbid in mbids
            if mbid in first_association_by_mbid
        ]

    async def get_by_album(self, album_id: UUID) -> list[Track]:
        statement = (
            select(
                TrackModel,
                AlbumTrackModel.album_id,
                AlbumTrackModel.position,
            )
            .join(
                AlbumTrackModel,
                AlbumTrackModel.track_id == TrackModel.id,
            )
            .where(AlbumTrackModel.album_id == album_id)
            .order_by(AlbumTrackModel.position.asc())
        )

        result = await self._session.execute(statement)

        return [
            self._contextualize(
                track_model,
                associated_album_id,
                position,
            )
            for track_model, associated_album_id, position in result.all()
        ]

    async def get_by_album_with_album_mbid(
        self,
        album_id: UUID,
    ) -> list[tuple[Track, str]]:
        statement = (
            select(
                TrackModel,
                AlbumTrackModel.album_id,
                AlbumTrackModel.position,
                AlbumModel.mbid,
            )
            .join(
                AlbumTrackModel,
                AlbumTrackModel.track_id == TrackModel.id,
            )
            .join(
                AlbumModel,
                AlbumModel.id == AlbumTrackModel.album_id,
            )
            .where(AlbumTrackModel.album_id == album_id)
            .order_by(AlbumTrackModel.position.asc())
        )

        result = await self._session.execute(statement)

        return [
            (
                self._contextualize(
                    track_model,
                    associated_album_id,
                    position,
                ),
                album_mbid,
            )
            for (
                track_model,
                associated_album_id,
                position,
                album_mbid,
            ) in result.all()
        ]

    async def sync_album_tracks(
        self,
        album_id: UUID,
        tracks: list[Track],
    ) -> None:
        positions = [track.position for track in tracks]

        if any(
            position is None or position < 1
            for position in positions
        ):
            raise ValueError(
                "Every album track must have a positive position."
            )

        if len(positions) != len(set(positions)):
            raise ValueError(
                "Album track positions must be unique."
            )

        if any(
            track.album_id is not None and track.album_id != album_id
            for track in tracks
        ):
            raise ValueError(
                "All tracks must belong to the album being synchronized."
            )

        try:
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

            unique_tracks = {
                track.mbid: track
                for track in tracks
            }

            track_ids_by_mbid = {}

            for track in unique_tracks.values():
                insert_statement = pg_insert(TrackModel).values(
                    id=track.id,
                    mbid=track.mbid,
                    title=track.title,
                    duration_ms=track.duration_ms,
                    metadata_updated_at=track.metadata_updated_at,
                )

                statement = insert_statement.on_conflict_do_update(
                    index_elements=[TrackModel.mbid],
                    set_={
                        "title": insert_statement.excluded.title,
                        "duration_ms": insert_statement.excluded.duration_ms,
                        "metadata_updated_at": (
                            insert_statement.excluded.metadata_updated_at
                        ),
                    },
                ).returning(
                    TrackModel.id,
                    TrackModel.mbid,
                )

                result = await self._session.execute(statement)
                track_id, mbid = result.one()

                track_ids_by_mbid[mbid] = track_id

            delete_statement = (
                delete(AlbumTrackModel)
                .where(AlbumTrackModel.album_id == album_id)
            )

            await self._session.execute(delete_statement)

            association_models = [
                AlbumTrackModel(
                    id=uuid4(),
                    album_id=album_id,
                    track_id=track_ids_by_mbid[track.mbid],
                    position=track.position,
                    medium_position=1,
                    track_number=str(track.position),
                )
                for track in tracks
            ]

            if association_models:
                self._session.add_all(association_models)

            await self._session.commit()

        except Exception:
            await self._session.rollback()
            raise

    async def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[Track]:
        statement = (
            select(TrackModel)
            .order_by(
                TrackModel.average_score.desc().nulls_last(),
                TrackModel.review_count.desc(),
                TrackModel.title.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            TrackMapper.to_entity(track_model)
            for track_model in result.scalars().all()
        ]

    async def get_all_with_album_mbids(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> list[tuple[Track, str]]:
        statement = (
            select(
                TrackModel,
                AlbumTrackModel.album_id,
                AlbumTrackModel.position,
                AlbumModel.mbid,
            )
            .join(
                AlbumTrackModel,
                AlbumTrackModel.track_id == TrackModel.id,
            )
            .join(
                AlbumModel,
                AlbumModel.id == AlbumTrackModel.album_id,
            )
            .order_by(
                TrackModel.average_score.desc().nulls_last(),
                TrackModel.review_count.desc(),
                AlbumModel.release_date.asc().nulls_last(),
                AlbumModel.mbid.asc(),
                AlbumTrackModel.position.asc(),
            )
        )

        result = await self._session.execute(statement)

        first_association_by_track_id = {}

        for track_model, album_id, position, album_mbid in result.all():
            if track_model.id in first_association_by_track_id:
                continue

            first_association_by_track_id[track_model.id] = (
                self._contextualize(
                    track_model,
                    album_id,
                    position,
                ),
                album_mbid,
            )

        unique_tracks = list(first_association_by_track_id.values())

        return unique_tracks[offset:offset + limit]

    async def update_metadata(
        self,
        track_id: UUID,
        *,
        title: str,
        duration_ms: int | None,
        metadata_updated_at: datetime,
    ) -> Track | None:
        statement = (
            update(TrackModel)
            .where(TrackModel.id == track_id)
            .values(
                title=title,
                duration_ms=duration_ms,
                metadata_updated_at=metadata_updated_at,
            )
            .returning(TrackModel)
        )

        result = await self._session.execute(statement)
        await self._session.commit()

        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return TrackMapper.to_entity(updated_model)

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
                review_count=review_count,
            )
            .returning(TrackModel)
        )

        # The caller owns the transaction. Do not commit or roll back here.
        result = await self._session.execute(statement)
        updated_model = result.scalar_one_or_none()

        if updated_model is None:
            return None

        return TrackMapper.to_entity(updated_model)

    async def delete(self, track_id: UUID) -> bool:
        statement = (
            delete(TrackModel)
            .where(TrackModel.id == track_id)
            .returning(TrackModel.id)
        )

        try:
            result = await self._session.execute(statement)
            deleted_id = result.scalar_one_or_none()
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            raise

        return deleted_id is not None