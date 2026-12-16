from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.track.entity import Track
from src.domain.track.repository import ITrackRepository
from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.album_track.model import AlbumTrackModel
from src.infrastructure.database.track.mapper import TrackMapper
from src.infrastructure.database.track.model import TrackModel
from src.infrastructure.database.artist.model import ArtistModel
from src.infrastructure.database.search_utils import escape_like_query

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

        result = await self._session.execute(statement)
        track_model = result.scalar_one()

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

        values = [
            {
                "id": track.id,
                "mbid": track.mbid,
                "title": track.title,
                "duration_ms": track.duration_ms,
                "average_score": track.average_score,
                "review_count": track.review_count,
                "metadata_updated_at": track.metadata_updated_at,
            }
            for track in unique_tracks_by_mbid.values()
        ]

        insert_statement = pg_insert(TrackModel).values(values)

        statement = (
            insert_statement
            .on_conflict_do_update(
                index_elements=[TrackModel.mbid],
                set_={
                    "title": insert_statement.excluded.title,
                    "duration_ms": insert_statement.excluded.duration_ms,
                    "metadata_updated_at": (
                        insert_statement.excluded.metadata_updated_at
                    ),
                },
            )
            .returning(TrackModel)
        )

        result = await self._session.execute(statement)
        saved_models = result.scalars().all()
        saved_tracks_by_mbid = {
            model.mbid: TrackMapper.to_entity(model)
            for model in saved_models
        }

        missing_mbids = (
            unique_tracks_by_mbid.keys() - saved_tracks_by_mbid.keys()
        )
        if missing_mbids:
            raise RuntimeError(
                "Track upsert did not return all requested recordings."
            )

        return [
            saved_tracks_by_mbid[mbid]
            for mbid in unique_tracks_by_mbid
        ]

    async def lock_by_id_for_update(self, track_id: UUID) -> bool:
        statement = (
            select(TrackModel.id)
            .where(TrackModel.id == track_id)
            .with_for_update()
        )

        result = await self._session.execute(statement)
        return result.scalar_one_or_none() is not None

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

        unique_tracks: dict[str, Track] = {}
        for track in tracks:
            unique_tracks.setdefault(track.mbid, track)

        track_ids_by_mbid: dict[str, UUID] = {}

        if unique_tracks:
            track_values = [
                {
                    "id": track.id,
                    "mbid": track.mbid,
                    "title": track.title,
                    "duration_ms": track.duration_ms,
                    "metadata_updated_at": track.metadata_updated_at,
                }
                for track in unique_tracks.values()
            ]

            insert_statement = pg_insert(TrackModel).values(track_values)
            upsert_statement = (
                insert_statement
                .on_conflict_do_update(
                    index_elements=[TrackModel.mbid],
                    set_={
                        "title": insert_statement.excluded.title,
                        "duration_ms": insert_statement.excluded.duration_ms,
                        "metadata_updated_at": (
                            insert_statement.excluded.metadata_updated_at
                        ),
                    },
                )
                .returning(TrackModel.id, TrackModel.mbid)
            )

            result = await self._session.execute(upsert_statement)
            track_ids_by_mbid = {
                mbid: track_id
                for track_id, mbid in result.all()
            }

            missing_mbids = unique_tracks.keys() - track_ids_by_mbid.keys()
            if missing_mbids:
                raise RuntimeError(
                    "Track synchronization did not return all recordings."
                )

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
            await self._session.flush()

    async def search_local(
        self,
        query: str,
        limit: int = 25,
    ) -> list[tuple[Track, str | None, str | None, str]]:
        normalized_query = " ".join(query.split())
        if not normalized_query:
            return []

        escaped_query = escape_like_query(normalized_query)
        pattern = f"%{escaped_query}%"
        prefix_pattern = f"{escape_like_query(normalized_query.casefold())}%"
        normalized_casefold = normalized_query.lower()

        ranked_associations = (
            select(
                AlbumTrackModel.track_id.label("track_id"),
                AlbumTrackModel.album_id.label("album_id"),
                AlbumTrackModel.position.label("position"),
                AlbumModel.mbid.label("album_mbid"),
                AlbumModel.title.label("album_title"),
                ArtistModel.name.label("artist_name"),
                func.row_number()
                .over(
                    partition_by=AlbumTrackModel.track_id,
                    order_by=(
                        AlbumModel.release_date.asc().nulls_last(),
                        AlbumModel.mbid.asc(),
                        AlbumTrackModel.position.asc(),
                    ),
                )
                .label("association_rank"),
            )
            .join(TrackModel, TrackModel.id == AlbumTrackModel.track_id)
            .join(AlbumModel, AlbumModel.id == AlbumTrackModel.album_id)
            .join(ArtistModel, ArtistModel.id == AlbumModel.artist_id)
            .where(
                or_(
                    TrackModel.title.ilike(pattern, escape="\\"),
                    ArtistModel.name.ilike(pattern, escape="\\"),
                )
            )
            .subquery()
        )

        statement = (
            select(
                TrackModel,
                ranked_associations.c.album_mbid,
                ranked_associations.c.album_title,
                ranked_associations.c.artist_name,
                ranked_associations.c.album_id,
                ranked_associations.c.position,
            )
            .outerjoin(
                ranked_associations,
                (ranked_associations.c.track_id == TrackModel.id)
                & (ranked_associations.c.association_rank == 1),
            )
            .where(
                or_(
                    TrackModel.title.ilike(pattern, escape="\\"),
                    ranked_associations.c.artist_name.ilike(pattern, escape="\\"),
                )
            )
            .order_by(
                case(
                    (func.lower(TrackModel.title) == normalized_casefold, 0),
                    (func.lower(ranked_associations.c.artist_name) == normalized_casefold, 1),
                    else_=2,
                ),
                case(
                    (func.lower(TrackModel.title).like(prefix_pattern, escape="\\"), 0),
                    else_=1,
                ),
                TrackModel.title.asc(),
                TrackModel.mbid.asc(),
            )
            .limit(limit)
        )

        result = await self._session.execute(statement)
        records = []

        for (
            track_model,
            album_mbid,
            album_title,
            artist_name,
            album_id,
            position,
        ) in result.all():
            track = (
                self._contextualize(track_model, album_id, position)
                if album_id is not None and position is not None
                else TrackMapper.to_entity(track_model)
            )
            records.append(
                (
                    track,
                    album_mbid,
                    album_title,
                    artist_name or "Unknown Artist",
                )
            )

        return records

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
        ranked_associations = (
            select(
                AlbumTrackModel.track_id.label("track_id"),
                AlbumTrackModel.album_id.label("album_id"),
                AlbumTrackModel.position.label("position"),
                AlbumModel.mbid.label("album_mbid"),
                AlbumModel.release_date.label("release_date"),
                func.row_number()
                .over(
                    partition_by=AlbumTrackModel.track_id,
                    order_by=(
                        AlbumModel.release_date.asc().nulls_last(),
                        AlbumModel.mbid.asc(),
                        AlbumTrackModel.position.asc(),
                    ),
                )
                .label("association_rank"),
            )
            .join(
                AlbumModel,
                AlbumModel.id == AlbumTrackModel.album_id,
            )
            .subquery()
        )

        statement = (
            select(
                TrackModel,
                ranked_associations.c.album_id,
                ranked_associations.c.position,
                ranked_associations.c.album_mbid,
            )
            .join(
                ranked_associations,
                (ranked_associations.c.track_id == TrackModel.id)
                & (ranked_associations.c.association_rank == 1),
            )
            .order_by(
                TrackModel.average_score.desc().nulls_last(),
                TrackModel.review_count.desc(),
                ranked_associations.c.release_date.asc().nulls_last(),
                ranked_associations.c.album_mbid.asc(),
                ranked_associations.c.position.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        result = await self._session.execute(statement)

        return [
            (
                self._contextualize(track_model, album_id, position),
                album_mbid,
            )
            for track_model, album_id, position, album_mbid in result.all()
        ]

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

        result = await self._session.execute(statement)
        deleted_id = result.scalar_one_or_none()

        return deleted_id is not None