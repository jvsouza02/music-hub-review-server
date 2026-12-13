"""Add trigram indexes for local catalog search.

Revision ID: f5b8d1e2c4a6
Revises: e4a1b7c9d203
"""

from alembic import op

revision = "f5b8d1e2c4a6"
down_revision = "e4a1b7c9d203"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_index(
        "ix_artists_name_trgm",
        "artists",
        ["name"],
        postgresql_using="gin",
        postgresql_ops={"name": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_albums_title_trgm",
        "albums",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_tracks_title_trgm",
        "tracks",
        ["title"],
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_tracks_title_trgm", table_name="tracks")
    op.drop_index("ix_albums_title_trgm", table_name="albums")
    op.drop_index("ix_artists_name_trgm", table_name="artists")
    # Keep pg_trgm installed because other database objects may depend on it.
