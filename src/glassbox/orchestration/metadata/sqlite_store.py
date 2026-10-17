"""Compatibility import for the SQLite metadata adapter."""

from glassbox.orchestration.metadata.sqlalchemy_store import (
    SQLAlchemyMetadataStore,
    SQLiteMetadataStore,
)

__all__ = ["SQLAlchemyMetadataStore", "SQLiteMetadataStore"]
