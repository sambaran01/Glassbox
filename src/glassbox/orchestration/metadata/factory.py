"""Select the metadata adapter from explicit Glassbox settings."""

from __future__ import annotations

from pathlib import Path

from glassbox.core.settings import Settings
from glassbox.orchestration.metadata.sqlalchemy_store import SQLAlchemyMetadataStore
from glassbox.orchestration.metadata.sqlite_store import SQLiteMetadataStore


def open_metadata_store(settings: Settings) -> SQLAlchemyMetadataStore:
    """Open the selected metadata backend; never fall back after a PG error."""
    if settings.job_backend == "sqlite":
        if settings.database_url is not None:
            raise ValueError(
                "GLASSBOX_DATABASE_URL is set; select GLASSBOX_JOB_BACKEND=postgresql"
            )
        return SQLiteMetadataStore(settings.home / "glassbox.db")
    if settings.database_url is None:
        raise ValueError(
            "GLASSBOX_DATABASE_URL is required when GLASSBOX_JOB_BACKEND=postgresql"
        )
    from glassbox.orchestration.metadata.postgres_store import PostgreSQLMetadataStore

    return PostgreSQLMetadataStore.connect(settings.database_url.get_secret_value())


def open_metadata_store_for_home(home: Path) -> SQLAlchemyMetadataStore:
    """Resolve the configured backend for an explicit Glassbox home directory."""
    settings = Settings(home=home.expanduser().resolve())
    return open_metadata_store(settings)
