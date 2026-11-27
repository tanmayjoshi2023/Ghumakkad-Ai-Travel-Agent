"""persist trip comparison snapshots and shared exchange rates

Revision ID: c6e8f2a15d90
Revises: 2b7c9e6d4a10
Create Date: 2026-11-27 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "c6e8f2a15d90"
down_revision: Union[str, Sequence[str], None] = "2b7c9e6d4a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

flexible_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("saved_trips") as batch:
        batch.add_column(
            sa.Column("destination_latitude", sa.Numeric(precision=9, scale=6), nullable=True)
        )
        batch.add_column(
            sa.Column("destination_longitude", sa.Numeric(precision=9, scale=6), nullable=True)
        )
        batch.create_check_constraint(
            "ck_saved_trips_destination_coordinates_valid",
            "(destination_latitude IS NULL AND destination_longitude IS NULL) OR "
            "(destination_latitude >= -90 AND destination_latitude <= 90 AND "
            "destination_longitude >= -180 AND destination_longitude <= 180)",
        )
    with op.batch_alter_table("saved_itineraries") as batch:
        batch.add_column(sa.Column("source_search_execution_id", sa.Uuid(), nullable=True))
        batch.add_column(
            sa.Column("version", sa.Integer(), server_default="1", nullable=False)
        )
        batch.create_foreign_key(
            "fk_saved_itineraries_source_search",
            "trip_search_executions",
            ["source_search_execution_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_check_constraint(
            "ck_saved_itineraries_version_positive",
            "version >= 1",
        )

    op.create_table(
        "saved_trip_comparisons",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("saved_trip_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source_execution_id", sa.Uuid(), nullable=True),
        sa.Column("selected_flight_result_index", sa.Integer(), nullable=True),
        sa.Column("selected_hotel_result_index", sa.Integer(), nullable=True),
        sa.Column("flight_result", flexible_json, nullable=True),
        sa.Column(
            "hotel_result",
            flexible_json,
            nullable=True,
        ),
        sa.Column(
            "flight_context",
            flexible_json,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "hotel_context",
            flexible_json,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column(
            "request_data",
            flexible_json,
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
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
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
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
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.CheckConstraint("length(target_currency) = 3", name="currency_length"),
        sa.ForeignKeyConstraint(
            ["saved_trip_id", "user_id"],
            ["saved_trips.id", "saved_trips.user_id"],
            name="fk_saved_trip_comparisons_trip_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_saved_trip_comparisons_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_execution_id"],
            ["trip_search_executions.id"],
            name="fk_saved_trip_comparisons_source_execution",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_saved_trip_comparisons"),
        sa.UniqueConstraint("saved_trip_id", name="uq_saved_trip_comparisons_trip"),
    )
    op.create_index(
        "ix_saved_trip_comparisons_user_updated",
        "saved_trip_comparisons",
        ["user_id", "updated_at"],
    )

    op.create_table(
        "exchange_rate_cache",
        sa.Column("base_currency", sa.String(length=3), nullable=False),
        sa.Column("quote_currency", sa.String(length=3), nullable=False),
        sa.Column("rate", sa.Numeric(precision=20, scale=10), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("rate_date", sa.Date(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("length(base_currency) = 3", name="base_currency_length"),
        sa.CheckConstraint("length(quote_currency) = 3", name="quote_currency_length"),
        sa.CheckConstraint("rate > 0", name="rate_positive"),
        sa.PrimaryKeyConstraint(
            "base_currency",
            "quote_currency",
            name="pk_exchange_rate_cache",
        ),
    )
    op.create_index(
        "ix_exchange_rate_cache_expires",
        "exchange_rate_cache",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_exchange_rate_cache_expires", table_name="exchange_rate_cache")
    op.drop_table("exchange_rate_cache")
    op.drop_index(
        "ix_saved_trip_comparisons_user_updated",
        table_name="saved_trip_comparisons",
    )
    op.drop_table("saved_trip_comparisons")
    with op.batch_alter_table("saved_itineraries") as batch:
        batch.drop_constraint(
            "ck_saved_itineraries_version_positive",
            type_="check",
        )
        batch.drop_constraint(
            "fk_saved_itineraries_source_search",
            type_="foreignkey",
        )
        batch.drop_column("version")
        batch.drop_column("source_search_execution_id")
    with op.batch_alter_table("saved_trips") as batch:
        batch.drop_constraint(
            "ck_saved_trips_destination_coordinates_valid",
            type_="check",
        )
        batch.drop_column("destination_longitude")
        batch.drop_column("destination_latitude")
