"""add shared search_result_cache and stream_events on pagination sessions

Revision ID: a1c7e4b29f10
Revises: f4b1a9e3c702
Create Date: 2026-11-27 15:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "a1c7e4b29f10"
down_revision: Union[str, Sequence[str], None] = "f4b1a9e3c702"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

flexible_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "search_pagination_sessions",
        sa.Column(
            "stream_events",
            flexible_json,
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.create_table(
        "search_result_cache",
        sa.Column("cache_key", sa.String(length=96), nullable=False),
        sa.Column("namespace", sa.String(length=32), nullable=False),
        sa.Column("payload", flexible_json, nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("cache_key"),
    )
    op.create_index(
        "ix_search_result_cache_expires",
        "search_result_cache",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_search_result_cache_ns_expires",
        "search_result_cache",
        ["namespace", "expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_search_result_cache_ns_expires", table_name="search_result_cache")
    op.drop_index("ix_search_result_cache_expires", table_name="search_result_cache")
    op.drop_table("search_result_cache")
    op.drop_column("search_pagination_sessions", "stream_events")
