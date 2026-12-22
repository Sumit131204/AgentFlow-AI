"""Approved scope, retrieval ledger and authoritative evidence."""

import sqlalchemy as sa

from alembic import op

revision = "0004_research"
down_revision = "0003_rates"


def upgrade() -> None:
    for key in ("sources", "tool_log"):
        op.add_column("runs", sa.Column(key, sa.JSON(), nullable=False, server_default="[]"))
    op.add_column(
        "runs", sa.Column("workspace", sa.String(64), nullable=False, server_default="local")
    )
    op.create_table(
        "research_sources",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), nullable=False, index=True),
        sa.Column("workspace", sa.String(64), nullable=False),
        sa.Column("original_url", sa.Text(), nullable=False),
        sa.Column("final_url", sa.Text(), nullable=False),
        sa.Column("retrieved_at", sa.Float(), nullable=False),
        sa.Column("content_type", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("redirects", sa.Integer(), nullable=False),
    )
    op.create_table(
        "research_evidence",
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("id", sa.String(8), primary_key=True),
        sa.Column("source_id", sa.String(64), sa.ForeignKey("research_sources.id"), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("research_evidence")
    op.drop_table("research_sources")
    for key in ("workspace", "tool_log", "sources"):
        op.drop_column("runs", key)
