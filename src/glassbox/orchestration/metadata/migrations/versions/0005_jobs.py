"""Add durable service job records."""

import sqlalchemy as sa
from alembic import op

revision = "0005_jobs"
down_revision = "0004_dataset_lineage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_id", sa.String()),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("progress_json", sa.Text()),
        sa.Column("result_json", sa.Text()),
        sa.Column("failure_reason", sa.String()),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.create_index("ix_jobs_status_created_at", "jobs", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_jobs_status_created_at", table_name="jobs")
    op.drop_table("jobs")
