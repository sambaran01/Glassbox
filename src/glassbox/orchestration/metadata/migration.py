"""Explicit, retry-safe copying of SQLite metadata into PostgreSQL."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Boolean, Connection, DateTime, and_, func, select, text
from sqlalchemy.exc import IntegrityError

from glassbox.orchestration.metadata.models import Base
from glassbox.orchestration.metadata.postgres_store import PostgreSQLMetadataStore

_TABLE_ORDER = (
    "datasets",
    "dataset_versions",
    "runs",
    "ledger_entries",
    "experiments",
    "experiment_runs",
    "ingest_sources",
    "projects",
    "project_plan_heads",
    "leakage_decisions",
    "artifact_trust_events",
)
_EXPECTED_SQLITE_REVISION = "0010_artifact_trust"
_FETCH_BATCH_SIZE = 500


class MetadataMigrationConflict(ValueError):
    """Source metadata cannot be merged without changing existing identities."""


@dataclass(frozen=True)
class TableMigrationSummary:
    table: str
    source_rows: int
    already_present: int
    rows_to_copy: int
    destination_rows_after: int
    identity_sha256: str


@dataclass(frozen=True)
class MetadataMigrationSummary:
    source_path: str
    applied: bool
    tables: tuple[TableMigrationSummary, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "source_path": self.source_path,
            "applied": self.applied,
            "tables": [
                {
                    "table": table.table,
                    "source_rows": table.source_rows,
                    "already_present": table.already_present,
                    "rows_to_copy": table.rows_to_copy,
                    "destination_rows_after": table.destination_rows_after,
                    "identity_sha256": table.identity_sha256,
                }
                for table in self.tables
            ],
        }


def _canonical_value(value: Any, *, column_type: Any) -> object:
    if isinstance(column_type, DateTime) and value is not None:
        parsed = (
            value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        )
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        else:
            parsed = parsed.astimezone(UTC)
        return parsed.isoformat(timespec="microseconds")
    if isinstance(column_type, Boolean) and value is not None:
        return bool(value)
    if isinstance(value, memoryview):
        return bytes(value).hex()
    if isinstance(value, bytes):
        return value.hex()
    return value


def _canonical_row(table: Any, row: dict[str, Any]) -> bytes:
    normalized = {
        column.name: _canonical_value(
            row[column.name],
            column_type=column.type,
        )
        for column in table.columns
    }
    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _source_connection(path: Path) -> sqlite3.Connection:
    if not path.is_file() or path.is_symlink():
        raise ValueError("SQLite metadata source must be an existing regular file")
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _read_source_revision(connection: sqlite3.Connection) -> str:
    tables = {
        str(row[0])
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    required = {*_TABLE_ORDER, "alembic_version", "jobs"}
    missing = sorted(required - tables)
    if missing:
        raise ValueError(
            "SQLite metadata schema is incomplete; open it with the current "
            "Glassbox release before migration (missing: " + ", ".join(missing) + ")"
        )
    revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    value = str(revision[0]) if revision is not None else ""
    if value != _EXPECTED_SQLITE_REVISION:
        raise ValueError(
            f"SQLite metadata schema must be {_EXPECTED_SQLITE_REVISION}; found "
            f"{value or 'none'}"
        )
    return value


def _primary_key_filter(table: Any, row: dict[str, Any]) -> Any:
    return and_(*(column == row[column.name] for column in table.primary_key.columns))


def _row_mapping(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def _migrate_table(
    source: sqlite3.Connection,
    connection: Connection,
    table_name: str,
) -> TableMigrationSummary:
    table = Base.metadata.tables[table_name]
    primary_key_names = [column.name for column in table.primary_key.columns]
    quoted_keys = ", ".join(f'"{name}"' for name in primary_key_names)
    source_cursor = source.execute(
        f'SELECT * FROM "{table_name}" ORDER BY {quoted_keys}'
    )
    digest = hashlib.sha256()
    source_count = 0
    existing_count = 0
    copied_count = 0

    while batch := source_cursor.fetchmany(_FETCH_BATCH_SIZE):
        for raw in batch:
            row = _row_mapping(raw)
            source_count += 1
            canonical = _canonical_row(table, row)
            digest.update(canonical)
            digest.update(b"\n")
            existing = (
                connection.execute(select(table).where(_primary_key_filter(table, row)))
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if _canonical_row(table, dict(existing)) != canonical:
                    raise MetadataMigrationConflict(
                        f"conflicting existing row in {table_name}"
                    )
                existing_count += 1
                continue
            try:
                connection.execute(table.insert().values(**row))
            except IntegrityError as exc:
                raise MetadataMigrationConflict(
                    f"unique or foreign-key conflict while copying {table_name}"
                ) from exc
            copied_count += 1

    for raw in source.execute(f'SELECT * FROM "{table_name}" ORDER BY {quoted_keys}'):
        row = _row_mapping(raw)
        actual = (
            connection.execute(select(table).where(_primary_key_filter(table, row)))
            .mappings()
            .one_or_none()
        )
        if actual is None or _canonical_row(table, dict(actual)) != _canonical_row(
            table, row
        ):
            raise MetadataMigrationConflict(
                f"post-copy identity verification failed for {table_name}"
            )

    destination_count = int(
        connection.scalar(select(func.count()).select_from(table)) or 0
    )
    return TableMigrationSummary(
        table=table_name,
        source_rows=source_count,
        already_present=existing_count,
        rows_to_copy=copied_count,
        destination_rows_after=destination_count,
        identity_sha256=digest.hexdigest(),
    )


def _synchronize_postgresql_sequences(connection: Connection) -> None:
    """Advance serial sequences after importing explicit SQLite primary keys."""
    for table_name in ("ledger_entries", "experiment_runs"):
        table = Base.metadata.tables[table_name]
        column = next(iter(table.primary_key.columns))
        sequence_name = connection.scalar(
            text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
            {"table_name": table_name, "column_name": column.name},
        )
        maximum = connection.scalar(select(func.max(column)).select_from(table))
        if not isinstance(sequence_name, str) or maximum is None:
            continue
        last_value = connection.scalar(
            text("SELECT pg_sequence_last_value(CAST(:sequence_name AS regclass))"),
            {"sequence_name": sequence_name},
        )
        next_floor = max(int(maximum), int(last_value or 0))
        if next_floor:
            connection.execute(
                text(
                    "SELECT setval(CAST(:sequence_name AS regclass), :next_floor, true)"
                ),
                {"sequence_name": sequence_name, "next_floor": next_floor},
            )


def migrate_sqlite_metadata_to_postgresql(
    *, sqlite_path: Path, database_url: str, apply: bool = False
) -> MetadataMigrationSummary:
    """Validate or explicitly copy SQLite metadata, leaving the source intact.

    The dry-run executes the inserts in one transaction and rolls it back.
    Applying commits all copied metadata together. Existing byte-equivalent
    records are idempotently accepted; conflicting identities abort the whole
    operation. Local SQLite queue rows are deliberately rejected because queue
    migration has separate job-state semantics.
    """
    source_path = sqlite_path.expanduser().resolve()
    source = _source_connection(source_path)
    metadata_store: PostgreSQLMetadataStore | None = None
    try:
        _read_source_revision(source)
        queued_jobs = int(source.execute('SELECT COUNT(*) FROM "jobs"').fetchone()[0])
        if queued_jobs:
            raise MetadataMigrationConflict(
                f"SQLite job queue contains {queued_jobs} rows; drain it before "
                "switching to PostgreSQL so job-state migration can be handled "
                "separately"
            )
        metadata_store = PostgreSQLMetadataStore.connect(database_url)
        with metadata_store.engine.connect() as connection:
            transaction = connection.begin()
            try:
                summaries = tuple(
                    _migrate_table(source, connection, table_name)
                    for table_name in _TABLE_ORDER
                )
                if apply:
                    _synchronize_postgresql_sequences(connection)
                    transaction.commit()
                else:
                    transaction.rollback()
            except Exception:
                transaction.rollback()
                raise
        return MetadataMigrationSummary(
            source_path=str(source_path), applied=apply, tables=summaries
        )
    finally:
        source.close()
        if metadata_store is not None:
            metadata_store.close()
