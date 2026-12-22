"""Persist lifecycle controls, dispatch generations, approvals and events."""

import sqlalchemy as sa

from alembic import op

revision = "0002_lifecycle"
down_revision = "0001_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "runs", sa.Column("background", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("runs", sa.Column("control", sa.String(12)))
    op.add_column("runs", sa.Column("active_started_at", sa.Float()))
    op.add_column(
        "runs", sa.Column("active_seconds", sa.Float(), nullable=False, server_default="0")
    )
    op.add_column(
        "runs", sa.Column("owner_version", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "runs", sa.Column("event_sequence", sa.Integer(), nullable=False, server_default="0")
    )
    op.execute("UPDATE runs SET active_started_at = started_at WHERE status = 'running'")
    op.create_table(
        "run_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), nullable=False, unique=True),
        sa.Column("plan_ordinal", sa.Integer(), nullable=False),
        sa.Column("requested_at", sa.Float(), nullable=False),
        sa.Column("decision", sa.String(12)),
        sa.Column("decided_at", sa.Float()),
    )
    op.create_table(
        "run_dispatches",
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.Float(), nullable=False),
        sa.Column("publish_after", sa.Float(), nullable=False),
    )
    op.create_table(
        "run_events",
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("sequence", sa.Integer(), primary_key=True),
        sa.Column("timestamp", sa.Float(), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
    )
    op.create_index("ix_run_dispatches_publish_after", "run_dispatches", ["publish_after"])


def downgrade() -> None:
    op.drop_table("run_events")
    op.drop_table("run_dispatches")
    op.drop_table("run_approvals")
    for name in (
        "event_sequence",
        "owner_version",
        "active_seconds",
        "active_started_at",
        "control",
        "background",
    ):
        op.drop_column("runs", name)
