"""allow recreating reviews after soft delete

Revision ID: d4b8c2e91f60
Revises: aeba67c715ff
Create Date: 2026-12-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4b8c2e91f60"
down_revision: Union[str, Sequence[str], None] = "aeba67c715ff"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Allow multiple historical reviews with only one active review."""

    op.drop_constraint(
        "uq_review_user_track",
        "reviews",
        type_="unique",
    )

    op.create_index(
        "uq_review_user_track_active",
        "reviews",
        ["user_id", "track_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE"),
    )


def downgrade() -> None:
    """Restore the original review uniqueness constraint."""

    connection = op.get_bind()

    duplicate = connection.execute(
        sa.text(
            """
            SELECT user_id, track_id
            FROM reviews
            GROUP BY user_id, track_id
            HAVING COUNT(*) > 1
            LIMIT 1
            """
        )
    ).first()

    if duplicate is not None:
        raise RuntimeError(
            "Cannot downgrade review soft-delete migration: "
            "multiple historical reviews exist for the same user and track. "
            "Remove or archive the duplicate records before downgrading."
        )

    op.drop_index(
        "uq_review_user_track_active",
        table_name="reviews",
    )

    op.create_unique_constraint(
        "uq_review_user_track",
        "reviews",
        ["user_id", "track_id"],
    )