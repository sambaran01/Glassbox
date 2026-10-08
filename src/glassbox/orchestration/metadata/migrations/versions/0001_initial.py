"""Initial SQLite metadata schema."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "datasets",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "dataset_id", sa.String(), sa.ForeignKey("datasets.id"), nullable=False
        ),
        sa.Column("dataset_hash", sa.String(), nullable=False, unique=True),
        sa.Column("schema_hash", sa.String(), nullable=False),
        sa.Column("source_sha256", sa.String(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("columns", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_uri", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_dataset_versions_dataset_hash", "dataset_versions", ["dataset_hash"]
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column(
            "dataset_version_id", sa.String(), sa.ForeignKey("dataset_versions.id")
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("code_version", sa.String(), nullable=False),
    )
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("reasons_json", sa.Text(), nullable=False),
        sa.Column("evidence_json", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("alternatives_json", sa.Text(), nullable=False),
        sa.Column("overridable", sa.Boolean(), nullable=False),
        sa.Column("overrides_seq", sa.Integer()),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("reason_for_override", sa.Text()),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "seq", name="uq_ledger_run_seq"),
    )
    op.create_index(
        "ix_ledger_entries_run_stage_subject",
        "ledger_entries",
        ["run_id", "stage", "subject"],
    )


def downgrade() -> None:
    op.drop_index("ix_ledger_entries_run_stage_subject", table_name="ledger_entries")
    op.drop_table("ledger_entries")
    op.drop_table("runs")
    op.drop_index("ix_dataset_versions_dataset_hash", table_name="dataset_versions")
    op.drop_table("dataset_versions")
    op.drop_table("datasets")
