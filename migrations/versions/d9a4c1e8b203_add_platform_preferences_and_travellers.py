"""add platform preferences and traveller profiles

Revision ID: d9a4c1e8b203
Revises: c6e8f2a15d90
Create Date: 2026-11-27 14:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d9a4c1e8b203"
down_revision: Union[str, Sequence[str], None] = "c6e8f2a15d90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

flexible_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("user_profiles") as batch:
        batch.add_column(sa.Column("preferred_departure_airport", sa.String(length=3), nullable=True))
        batch.add_column(sa.Column("country_code", sa.String(length=2), nullable=True))
        batch.add_column(
            sa.Column("theme_preference", sa.String(length=16), server_default="light", nullable=False)
        )

    with op.batch_alter_table("travel_preferences") as batch:
        batch.add_column(
            sa.Column(
                "travel_interests",
                flexible_json,
                server_default=sa.text("'[]'"),
                nullable=False,
            )
        )
        batch.add_column(
            sa.Column(
                "inferred_interests",
                flexible_json,
                server_default=sa.text("'[]'"),
                nullable=False,
            )
        )
        batch.add_column(
            sa.Column(
                "saved_filters",
                flexible_json,
                server_default=sa.text("'{}'"),
                nullable=False,
            )
        )
        batch.add_column(
            sa.Column(
                "filter_prompt_enabled",
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )

    op.create_table(
        "traveller_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("age", sa.Integer(), nullable=True),
        sa.Column("gender", sa.String(length=32), nullable=True),
        sa.Column("relationship_label", sa.String(length=48), nullable=True),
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
        sa.CheckConstraint("age IS NULL OR (age >= 0 AND age <= 120)", name="age_range"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_traveller_profiles_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_traveller_profiles"),
    )
    op.create_index(
        "ix_traveller_profiles_user_created",
        "traveller_profiles",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_traveller_profiles_user_created", table_name="traveller_profiles")
    op.drop_table("traveller_profiles")
    with op.batch_alter_table("travel_preferences") as batch:
        batch.drop_column("filter_prompt_enabled")
        batch.drop_column("saved_filters")
        batch.drop_column("inferred_interests")
        batch.drop_column("travel_interests")
    with op.batch_alter_table("user_profiles") as batch:
        batch.drop_column("theme_preference")
        batch.drop_column("country_code")
        batch.drop_column("preferred_departure_airport")
