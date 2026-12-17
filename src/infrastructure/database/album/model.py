from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.infrastructure.database.artist.model import ArtistModel
from src.infrastructure.database.base import Base


class AlbumModel(Base):
    __tablename__ = "albums"

    __table_args__ = (
        UniqueConstraint(
            "release_mbid",
            name="uq_albums_release_mbid",
        ),
        Index(
            "ix_albums_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
    )

    mbid: Mapped[str] = mapped_column(
        String(36),
        unique=True,
        nullable=False,
    )

    release_mbid: Mapped[str | None] = mapped_column(
        String(36),
        nullable=True,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    release_date: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
    )

    total_tracks: Mapped[int] = mapped_column(
        nullable=False,
    )

    average_score: Mapped[Decimal | None] = mapped_column(
        Numeric(2, 1),
        nullable=True,
    )

    review_count: Mapped[int] = mapped_column(
        server_default="0",
        nullable=False,
    )

    artist_id: Mapped[UUID] = mapped_column(
        ForeignKey("artists.id"),
        index=True,
        nullable=False,
    )

    metadata_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    artist: Mapped["ArtistModel"] = relationship()
