from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.infrastructure.database.album.model import AlbumModel
from src.infrastructure.database.base import Base


class TrackModel(Base):
    __tablename__ = "tracks"

    __table_args__ = (
        Index(
            "ix_tracks_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)

    mbid: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    position: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    duration_ms: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    average_score: Mapped[Decimal | None] = mapped_column(
        Numeric(2, 1),
        nullable=True,
    )

    review_count: Mapped[int] = mapped_column(
        server_default="0",
        nullable=False,
    )

    album_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("albums.id"),
        index=True,
        nullable=True,
    )

    metadata_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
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

    album: Mapped[AlbumModel | None] = relationship()
