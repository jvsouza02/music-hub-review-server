"""Make legacy track album fields nullable.

Revision ID: e4a1b7c9d203
Revises: c91f7a6d2e40
"""

import sqlalchemy as sa

from alembic import op

revision = "e4a1b7c9d203"
down_revision = "c91f7a6d2e40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_album_track_position",
        "tracks",
        type_="unique",
    )

    op.alter_column(
        "tracks",
        "album_id",
        existing_type=sa.UUID(),
        nullable=True,
    )

    op.alter_column(
        "tracks",
        "position",
        existing_type=sa.Integer(),
        nullable=True,
    )


def downgrade() -> None:
    # The old schema required every recording to belong to exactly
    # one album. Reconstruct that legacy association when possible.
    op.execute(
        """
        WITH first_association AS (
            SELECT DISTINCT ON (track_id)
                track_id,
                album_id,
                position
            FROM album_tracks
            ORDER BY track_id, album_id, position
        )
        UPDATE tracks AS track
        SET
            album_id = first_association.album_id,
            position = first_association.position
        FROM first_association
        WHERE
            track.id = first_association.track_id
            AND (
                track.album_id IS NULL
                OR track.position IS NULL
            );
        """
    )

    # Downgrade cannot represent recordings without an album.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM tracks
                WHERE album_id IS NULL OR position IS NULL
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade: tracks without album associations exist.';
            END IF;
        END
        $$;
        """
    )

    op.alter_column(
        "tracks",
        "album_id",
        existing_type=sa.UUID(),
        nullable=False,
    )

    op.alter_column(
        "tracks",
        "position",
        existing_type=sa.Integer(),
        nullable=False,
    )

    op.create_unique_constraint(
        "uq_album_track_position",
        "tracks",
        ["album_id", "position"],
    )
