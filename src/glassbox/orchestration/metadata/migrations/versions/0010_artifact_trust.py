"""Persist append-only evidence for training artifact trust."""

import sqlalchemy as sa
from alembic import op

revision = "0010_artifact_trust"
down_revision = "0009_leakage_decisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artifact_trust_events",
        sa.Column("event_id", sa.String(64), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("training_job_id", sa.String(32), nullable=False),
        sa.Column("project_id", sa.String(32)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason_code", sa.String(100), nullable=False),
        sa.Column("dataset_fingerprint", sa.String(64), nullable=False),
        sa.Column("plan_identity", sa.String(64), nullable=False),
        sa.Column("package_manifest_sha256", sa.String(64), nullable=False),
        sa.Column("evidence_json", sa.Text(), nullable=False),
        sa.Column("evidence_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("schema_version = 1", name="ck_artifact_trust_version"),
        sa.CheckConstraint(
            "status IN ('Verified', 'Superseded', 'Invalidated')",
            name="ck_artifact_trust_status",
        ),
    )
    op.create_index(
        "ix_artifact_trust_training_created",
        "artifact_trust_events",
        ["training_job_id", "created_at"],
    )
    op.create_index(
        "ix_artifact_trust_project_created",
        "artifact_trust_events",
        ["project_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_artifact_trust_project_created", table_name="artifact_trust_events"
    )
    op.drop_index(
        "ix_artifact_trust_training_created", table_name="artifact_trust_events"
    )
    op.drop_table("artifact_trust_events")
