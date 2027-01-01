"""Initial schema."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

MOMENT = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "repositories",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("full_name", sa.String(200), nullable=False, unique=True),
        sa.Column("installation_id", sa.BigInteger),
        sa.Column("created_at", MOMENT, nullable=False),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("repository_id", sa.Integer, sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commit_sha", sa.String(40)),
        sa.Column("ref", sa.String(255), nullable=False),
        sa.Column("pull_request", sa.Integer),
        sa.Column("trigger", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("verdict", sa.String(20)),
        sa.Column("score", sa.Integer),
        sa.Column("report", sa.JSON),
        sa.Column("error", sa.Text),
        sa.Column("check_run_id", sa.BigInteger),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("started_at", MOMENT),
        sa.Column("finished_at", MOMENT),
    )
    op.create_index("ix_runs_created", "runs", [sa.text("created_at DESC"), sa.text("id DESC")])
    op.create_index("ix_runs_repository_created", "runs", ["repository_id", sa.text("created_at DESC")])
    op.create_index("ix_runs_active", "runs", ["status"], postgresql_where=sa.text("status IN ('queued', 'running')"))
    op.create_index("ix_runs_pull_request", "runs", ["repository_id", "pull_request"])
    op.create_table(
        "access_tokens",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("last_used_at", MOMENT),
        sa.Column("revoked_at", MOMENT),
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("received_at", MOMENT, nullable=False),
    )


def downgrade() -> None:
    for table in ("webhook_deliveries", "access_tokens", "runs", "repositories"):
        op.drop_table(table)
