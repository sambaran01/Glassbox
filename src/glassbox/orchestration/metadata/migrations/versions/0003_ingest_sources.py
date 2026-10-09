"""Add source/options ingest cache keys."""

import sqlalchemy as sa
from alembic import op

revision = "0003_ingest_sources"
down_revision = "0002_experiments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ingest_sources",
        sa.Column("source_sha256", sa.String(), primary_key=True),
        sa.Column("options_hash", sa.String(), primary_key=True),
        sa.Column("dataset_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("ingest_sources")
