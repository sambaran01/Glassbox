"""Create the PostgreSQL-native JSONB and leased worker queue table."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_postgresql_service_jobs"
down_revision = "0006_job_leases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.create_table(
        "service_jobs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_id", sa.String(128)),
        sa.Column("lease_seconds", sa.Integer()),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("progress", postgresql.JSONB),
        sa.Column("result", postgresql.JSONB),
        sa.Column("failure_reason", sa.String(80)),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("idempotency_key", sa.String(160)),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "retry_safe", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint(
            "attempts >= 0", name="ck_service_jobs_attempts_nonnegative"
        ),
        sa.CheckConstraint(
            "max_attempts >= 1", name="ck_service_jobs_max_attempts_positive"
        ),
        sa.CheckConstraint(
            "lease_seconds IS NULL OR lease_seconds BETWEEN 5 AND 3600",
            name="ck_service_jobs_lease_seconds_bounded",
        ),
    )
    op.create_index(
        "ix_service_jobs_status_created_at",
        "service_jobs",
        ["status", "created_at", "id"],
    )
    op.create_index(
        "uq_service_jobs_kind_idempotency_key",
        "service_jobs",
        ["kind", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.drop_index("uq_service_jobs_kind_idempotency_key", table_name="service_jobs")
    op.drop_index("ix_service_jobs_status_created_at", table_name="service_jobs")
    op.drop_table("service_jobs")
