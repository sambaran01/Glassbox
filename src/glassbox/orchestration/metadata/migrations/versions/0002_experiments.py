"""Add experiment tracking tables."""

import sqlalchemy as sa
from alembic import op

revision = "0002_experiments"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "experiments",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("run_id", sa.String(), sa.ForeignKey("runs.id"), nullable=False),
        sa.Column(
            "dataset_version_id",
            sa.String(),
            sa.ForeignKey("dataset_versions.id"),
            nullable=False,
        ),
        sa.Column("task", sa.String(), nullable=False),
        sa.Column("config_json", sa.Text(), nullable=False),
        sa.Column("config_hash", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("code_version", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_experiments_run_id", "experiments", ["run_id"])
    op.create_index(
        "ix_experiments_dataset_version_id", "experiments", ["dataset_version_id"]
    )
    op.create_table(
        "experiment_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "experiment_id",
            sa.String(),
            sa.ForeignKey("experiments.id"),
            nullable=False,
        ),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("rung", sa.Integer()),
        sa.Column("params_json", sa.Text(), nullable=False),
        sa.Column("metrics_json", sa.Text(), nullable=False),
        sa.Column("train_seconds", sa.Float()),
        sa.Column("peak_rss_mb", sa.Float()),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("failure_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_experiment_runs_experiment_id", "experiment_runs", ["experiment_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_experiment_runs_experiment_id", table_name="experiment_runs")
    op.drop_table("experiment_runs")
    op.drop_index("ix_experiments_dataset_version_id", table_name="experiments")
    op.drop_index("ix_experiments_run_id", table_name="experiments")
    op.drop_table("experiments")
