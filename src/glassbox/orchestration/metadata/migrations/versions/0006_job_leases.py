"""Add idempotency, retry, and lease state to SQLite-compatible jobs."""

import sqlalchemy as sa
from alembic import op

revision = "0006_job_leases"
down_revision = "0005_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("idempotency_key", sa.String()))
        batch.add_column(sa.Column("lease_seconds", sa.Integer()))
        batch.add_column(sa.Column("lease_expires_at", sa.DateTime(timezone=True)))
        batch.add_column(
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="1")
        )
        batch.add_column(
            sa.Column(
                "retry_safe", sa.Boolean(), nullable=False, server_default=sa.false()
            )
        )
        batch.add_column(
            sa.Column(
                "schema_version", sa.Integer(), nullable=False, server_default="1"
            )
        )
    op.create_index(
        "uq_jobs_kind_idempotency_key",
        "jobs",
        ["kind", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_jobs_kind_idempotency_key", table_name="jobs")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("schema_version")
        batch.drop_column("retry_safe")
        batch.drop_column("max_attempts")
        batch.drop_column("lease_expires_at")
        batch.drop_column("lease_seconds")
        batch.drop_column("idempotency_key")
