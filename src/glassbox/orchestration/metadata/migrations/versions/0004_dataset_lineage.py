"""Add parent and derivation data to dataset versions."""

import sqlalchemy as sa
from alembic import op

revision = "0004_dataset_lineage"
down_revision = "0003_ingest_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("dataset_versions") as batch:
        batch.add_column(sa.Column("parent_version_id", sa.String()))
        batch.add_column(sa.Column("derivation_json", sa.Text()))
        batch.create_foreign_key(
            "fk_dataset_versions_parent_version_id",
            "dataset_versions",
            ["parent_version_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("dataset_versions") as batch:
        batch.drop_constraint(
            "fk_dataset_versions_parent_version_id", type_="foreignkey"
        )
        batch.drop_column("derivation_json")
        batch.drop_column("parent_version_id")
