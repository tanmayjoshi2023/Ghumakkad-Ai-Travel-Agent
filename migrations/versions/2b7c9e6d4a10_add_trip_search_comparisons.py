"""persist trip search selections and budget snapshots

Revision ID: 2b7c9e6d4a10
Revises: 78f4c20e1b9a
Create Date: 2026-11-26 19:45:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "2b7c9e6d4a10"
down_revision: Union[str, Sequence[str], None] = "78f4c20e1b9a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

flexible_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column(
        "trip_search_agent_runs",
        sa.Column(
            "provider_request_data",
            flexible_json,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.create_table(
        "trip_search_comparisons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("selected_flight_result_index", sa.Integer(), nullable=True),
        sa.Column("selected_hotel_result_index", sa.Integer(), nullable=True),
        sa.Column("target_currency", sa.String(length=3), nullable=False),
        sa.Column(
            "budget_assumptions",
            flexible_json,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "budget_snapshot",
            flexible_json,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "selected_flight_result_index IS NULL OR selected_flight_result_index >= 0",
            name="selected_flight_index_nonnegative",
        ),
        sa.CheckConstraint(
            "selected_hotel_result_index IS NULL OR selected_hotel_result_index >= 0",
            name="selected_hotel_index_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["trip_search_executions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "execution_id",
            name="uq_trip_search_comparisons_execution",
        ),
    )
    op.create_index(
        "ix_trip_search_comparisons_updated",
        "trip_search_comparisons",
        ["updated_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_trip_search_comparisons_updated",
        table_name="trip_search_comparisons",
    )
    op.drop_table("trip_search_comparisons")
    op.drop_column("trip_search_agent_runs", "provider_request_data")
