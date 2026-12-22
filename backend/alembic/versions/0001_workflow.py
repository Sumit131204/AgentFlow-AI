"""Create durable workflow state and execution ledger."""

import sqlalchemy as sa

from alembic import op

revision = "0001_workflow"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("objective", sa.Text, nullable=False),
        sa.Column("context", sa.Text, nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("graph_version", sa.Integer, nullable=False),
        sa.Column("limits", sa.JSON, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("started_at", sa.Float),
        sa.Column("finished_at", sa.Float),
        sa.Column("attempted_steps", sa.Integer, nullable=False),
        sa.Column("model_calls", sa.Integer, nullable=False),
        sa.Column("charged_tokens", sa.Integer, nullable=False),
        sa.Column("failure_code", sa.String(80)),
        sa.Column("report", sa.Text),
    )
    op.create_table(
        "workflow_steps",
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("ordinal", sa.Integer, primary_key=True),
        sa.Column("agent", sa.String(20), nullable=False),
        sa.Column("output", sa.JSON),
    )
    op.create_table(
        "workflow_attempts",
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column("ordinal", sa.Integer, primary_key=True),
        sa.Column("number", sa.Integer, primary_key=True),
        sa.Column("model", sa.String(80)),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error_code", sa.String(80)),
        sa.Column("reserved_tokens", sa.Integer, nullable=False),
        sa.Column("input_tokens", sa.Integer),
        sa.Column("output_tokens", sa.Integer),
        sa.Column("started_at", sa.Float, nullable=False),
        sa.Column("finished_at", sa.Float),
        sa.ForeignKeyConstraint(
            ["run_id", "ordinal"],
            ["workflow_steps.run_id", "workflow_steps.ordinal"],
        ),
    )


def downgrade() -> None:
    op.drop_table("workflow_attempts")
    op.drop_table("workflow_steps")
    op.drop_table("runs")
