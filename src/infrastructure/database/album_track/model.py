from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database.base import Base


class AlbumTrackModel(Base):
    __tablename__ = "album_tracks"

    __table_args__ = (
        UniqueConstraint(
            "album_id",
            "position",
            name="uq_album_track_album_position",
        ),
        CheckConstraint(
            "position >= 1",
            name="ck_album_track_position_positive",
        ),
        CheckConstraint(
            "medium_position >= 1",
            name="ck_album_track_medium_position_positive",
        ),
        Index(
            "ix_album_tracks_album_id",
            "album_id",
        ),
        Index(
            "ix_album_tracks_track_id",
            "track_id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
    )

    album_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "albums.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    track_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "tracks.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    medium_position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="1",
    )

    track_number: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
