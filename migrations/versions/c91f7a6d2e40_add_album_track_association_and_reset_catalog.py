"""Add album-track association and reset catalog data.

Revision ID: c91f7a6d2e40
Revises: d4b8c2e91f60

This migration intentionally resets the musical catalog and reviews.
Users and artists are preserved.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c91f7a6d2e40"
down_revision: Union[str, Sequence[str], None] = "d4b8c2e91f60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Intentionally reset reviews and the existing musical catalog.
    op.execute(sa.text("DELETE FROM reviews"))
    op.execute(sa.text("DELETE FROM tracks"))
    op.execute(sa.text("DELETE FROM albums"))

    # Preserve artists but clear their previous aggregates.
    op.execute(
        sa.text(
            """
            UPDATE artists
            SET average_score = NULL,
                review_count = 0
            """
        )
    )

    # Store the selected official Release MBID on each Album.
    op.add_column(
        "albums",
        sa.Column(
            "release_mbid",
            sa.String(length=36),
            nullable=True,
        ),
    )

    op.create_unique_constraint(
        "uq_albums_release_mbid",
        "albums",
        ["release_mbid"],
    )

    # Store the relationship between logical albums and recordings.
    op.create_table(
        "album_tracks",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
        ),
        sa.Column(
            "album_id",
            sa.Uuid(),
            nullable=False,
        ),
        sa.Column(
            "track_id",
            sa.Uuid(),
            nullable=False,
        ),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "medium_position",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        sa.Column(
            "track_number",
            sa.String(length=20),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "position >= 1",
            name="ck_album_track_position_positive",
        ),
        sa.CheckConstraint(
            "medium_position >= 1",
            name="ck_album_track_medium_position_positive",
        ),
        sa.ForeignKeyConstraint(
            ["album_id"],
            ["albums.id"],
            name="fk_album_tracks_album_id_albums",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["track_id"],
            ["tracks.id"],
            name="fk_album_tracks_track_id_tracks",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "album_id",
            "position",
            name="uq_album_track_album_position",
        ),
    )

    op.create_index(
        "ix_album_tracks_album_id",
        "album_tracks",
        ["album_id"],
        unique=False,
    )

    op.create_index(
        "ix_album_tracks_track_id",
        "album_tracks",
        ["track_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_album_tracks_track_id",
        table_name="album_tracks",
    )

    op.drop_index(
        "ix_album_tracks_album_id",
        table_name="album_tracks",
    )

    op.drop_table("album_tracks")

    op.drop_constraint(
        "uq_albums_release_mbid",
        "albums",
        type_="unique",
    )

    op.drop_column(
        "albums",
        "release_mbid",
    )