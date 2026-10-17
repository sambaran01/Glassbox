"""Index project plan revisions and append-only leakage decisions."""

import sqlalchemy as sa
from alembic import op

revision = "0009_leakage_decisions"
down_revision = "0008_projects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_plan_heads",
        sa.Column("project_id", sa.String(32), primary_key=True),
        sa.Column("source_plan_id", sa.String(32), nullable=False),
        sa.Column("plan_identity", sa.String(64), nullable=False),
        sa.Column("revision_id", sa.String(64)),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
    )
    op.create_table(
        "leakage_decisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.String(32), nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("scan_id", sa.String(32), nullable=False),
        sa.Column("finding_id", sa.String(64), nullable=False),
        sa.Column("decision_type", sa.String(32), nullable=False),
        sa.Column("dataset_fingerprint", sa.String(64), nullable=False),
        sa.Column("artifact_manifest_sha256", sa.String(64), nullable=False),
        sa.Column("base_plan_identity", sa.String(64), nullable=False),
        sa.Column("proposed_plan_identity", sa.String(64)),
        sa.Column("proposed_plan_path", sa.Text()),
        sa.Column("plan_diff_json", sa.Text()),
        sa.Column("selected_columns_json", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("ledger_run_id", sa.String(), nullable=False),
        sa.Column("ledger_sequence", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["ledger_run_id"], ["runs.id"]),
        sa.UniqueConstraint(
            "project_id", "idempotency_key", name="uq_leakage_decision_key"
        ),
        sa.CheckConstraint("schema_version = 1", name="ck_leakage_decision_version"),
        sa.CheckConstraint(
            "decision_type IN "
            "('exclude_features', 'dismiss', 'acknowledge', 'expected')",
            name="ck_leakage_decision_type",
        ),
        sa.CheckConstraint(
            "(decision_type = 'exclude_features' AND "
            "proposed_plan_identity IS NOT NULL "
            "AND proposed_plan_path IS NOT NULL) OR "
            "(decision_type <> 'exclude_features' AND proposed_plan_identity IS NULL "
            "AND proposed_plan_path IS NULL)",
            name="ck_leakage_decision_revision",
        ),
    )
    op.create_index(
        "ix_leakage_decision_scan", "leakage_decisions", ["scan_id", "finding_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_leakage_decision_scan", table_name="leakage_decisions")
    op.drop_table("leakage_decisions")
    op.drop_table("project_plan_heads")
