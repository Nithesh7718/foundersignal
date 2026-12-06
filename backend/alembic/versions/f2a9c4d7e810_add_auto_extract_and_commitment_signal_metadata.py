"""add_auto_extract_and_commitment_signal_metadata

Revision ID: f2a9c4d7e810
Revises: e1f49b8a2c10
Create Date: 2026-12-06 11:12:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2a9c4d7e810"
down_revision: str | None = "e1f49b8a2c10"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column(
            "auto_extract_commitments",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
    )
    op.add_column(
        "commitments",
        sa.Column(
            "signal_category",
            sa.String(length=50),
            server_default="commitment",
            nullable=False,
        ),
    )
    op.add_column(
        "commitments",
        sa.Column(
            "certainty",
            sa.String(length=50),
            server_default="inferred",
            nullable=False,
        ),
    )
    op.add_column(
        "commitments",
        sa.Column(
            "extracted_deadline_text",
            sa.String(length=120),
            nullable=True,
        ),
    )
    op.create_index(
        op.f("ix_commitments_signal_category"),
        "commitments",
        ["signal_category"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_commitments_signal_category"), table_name="commitments")
    op.drop_column("commitments", "extracted_deadline_text")
    op.drop_column("commitments", "certainty")
    op.drop_column("commitments", "signal_category")
    op.drop_column("workspaces", "auto_extract_commitments")
