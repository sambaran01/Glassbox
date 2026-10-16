"""Add local dataset-anchored project workspaces."""

import sqlalchemy as sa
from alembic import op

revision = "0008_projects"
down_revision = "0007_postgresql_service_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("dataset_version_id", sa.String(), nullable=False),
        sa.Column("target", sa.String(length=256), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_version_id"],
            ["dataset_versions.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_projects_dataset_version_id", "projects", ["dataset_version_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_projects_dataset_version_id", table_name="projects")
    op.drop_table("projects")
