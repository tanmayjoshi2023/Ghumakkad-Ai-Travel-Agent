"""add persisted trip search executions and events

Revision ID: 78f4c20e1b9a
Revises: 9207196d5264
Create Date: 2026-11-26 19:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "78f4c20e1b9a"
down_revision: Union[str, Sequence[str], None] = "9207196d5264"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

flexible_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "trip_search_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key_hash", sa.String(length=64), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("request_data", flexible_json, nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("lease_owner", sa.String(length=64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=48), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "idempotency_key_hash",
            name="uq_trip_search_execution_user_idempotency",
        ),
    )
    op.create_index(
        "ix_trip_search_executions_status_lease",
        "trip_search_executions",
        ["status", "lease_expires_at"],
    )
    op.create_index(
        "ix_trip_search_executions_user_created",
        "trip_search_executions",
        ["user_id", "created_at"],
    )
    op.create_table(
        "trip_search_agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=48), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "results",
            flexible_json,
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=48), nullable=True),
        sa.Column("error_message", sa.String(length=240), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["trip_search_executions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "execution_id",
            "category",
            name="uq_trip_search_agent_runs_execution_category",
        ),
    )
    op.create_index(
        "ix_trip_search_agent_runs_execution_status",
        "trip_search_agent_runs",
        ["execution_id", "status"],
    )
    op.create_table(
        "trip_search_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("payload", flexible_json, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"],
            ["trip_search_executions.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_trip_search_events_execution_id",
        "trip_search_events",
        ["execution_id", "id"],
    )


def downgrade() -> None:
    op.drop_index("ix_trip_search_events_execution_id", table_name="trip_search_events")
    op.drop_table("trip_search_events")
    op.drop_index(
        "ix_trip_search_agent_runs_execution_status",
        table_name="trip_search_agent_runs",
    )
    op.drop_table("trip_search_agent_runs")
    op.drop_index(
        "ix_trip_search_executions_user_created",
        table_name="trip_search_executions",
    )
    op.drop_index(
        "ix_trip_search_executions_status_lease",
        table_name="trip_search_executions",
    )
    op.drop_table("trip_search_executions")
