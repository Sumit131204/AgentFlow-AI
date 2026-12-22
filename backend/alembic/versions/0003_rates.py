"""Snapshot dated token prices before dispatching each model attempt."""

import sqlalchemy as sa

from alembic import op

revision = "0003_rates"
down_revision = "0002_lifecycle"


def upgrade() -> None:
    op.add_column("workflow_attempts", sa.Column("rate", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("workflow_attempts", "rate")
