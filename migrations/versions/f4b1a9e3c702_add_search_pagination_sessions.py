"""add persistent search_pagination_sessions table

Revision ID: f4b1a9e3c702
Revises: d9a4c1e8b203
Create Date: 2026-11-27 15:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "f4b1a9e3c702"
down_revision: Union[str, Sequence[str], None] = "d9a4c1e8b203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

flexible_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "search_pagination_sessions",
        sa.Column("execution_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("flights", flexible_json, nullable=False),
        sa.Column("hotels", flexible_json, nullable=False),
        sa.Column("hotel_query", flexible_json, nullable=True),
        sa.Column("hotel_next_page_token", sa.Text(), nullable=True),
        sa.Column("hotel_provider_search_url", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("execution_id"),
    )
    op.create_index(
        "ix_search_pagination_sessions_expires",
        "search_pagination_sessions",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        "ix_search_pagination_sessions_user_expires",
        "search_pagination_sessions",
        ["user_id", "expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_search_pagination_sessions_user_expires",
        table_name="search_pagination_sessions",
    )
    op.drop_index(
        "ix_search_pagination_sessions_expires",
        table_name="search_pagination_sessions",
    )
    op.drop_table("search_pagination_sessions")
