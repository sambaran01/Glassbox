"""PostgreSQL adapter for the shared metadata domain implementation."""

from __future__ import annotations

from sqlalchemy import create_engine

from glassbox.orchestration.metadata.sqlalchemy_store import SQLAlchemyMetadataStore
from glassbox.orchestration.postgres_jobs import (
    migrate_postgresql,
    normalize_postgresql_url,
)


class PostgreSQLMetadataStore(SQLAlchemyMetadataStore):
    """Use the shared metadata tables on the configured PostgreSQL database."""

    @classmethod
    def connect(
        cls, database_url: str, *, migrate: bool = True
    ) -> PostgreSQLMetadataStore:
        normalized = normalize_postgresql_url(database_url)
        engine = create_engine(
            normalized,
            pool_pre_ping=True,
            pool_size=5,
            connect_args={"connect_timeout": 5},
        )
        try:
            if migrate:
                migrate_postgresql(engine)
            return cls(engine)
        except Exception:
            engine.dispose()
            raise
